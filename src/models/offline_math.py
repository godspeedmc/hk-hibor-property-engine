"""Zero-dependency linear algebra, HAC OLS, RidgeCV, VAR/Cholesky IRF, and Survival math core.

Used both for fast offline verification when `statsmodels`/`lifelines` are absent and as
cross-check reference mathematics in unit tests.
"""

from __future__ import annotations

import math
import random
from typing import Any


def mat_transpose(a: list[list[float]]) -> list[list[float]]:
    if not a:
        return []
    return [[a[r][c] for r in range(len(a))] for c in range(len(a[0]))]


def mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    rows_a, cols_a = len(a), len(a[0])
    cols_b = len(b[0])
    out = [[0.0] * cols_b for _ in range(rows_a)]
    for i in range(rows_a):
        ai = a[i]
        for k in range(cols_a):
            aik = ai[k]
            if aik == 0.0:
                continue
            bk = b[k]
            for j in range(cols_b):
                out[i][j] += aik * bk[j]
    return out


def mat_vec(a: list[list[float]], v: list[float]) -> list[float]:
    return [sum(row[j] * v[j] for j in range(len(v))) for row in a]


def mat_inv(m: list[list[float]], ridge: float = 1e-10) -> list[list[float]]:
    """Gauss-Jordan matrix inversion with partial pivoting and tiny ridge stabilizer."""
    n = len(m)
    aug = [
        [float(m[i][j]) + (ridge if i == j else 0.0) for j in range(n)]
        + [1.0 if i == j else 0.0 for j in range(n)]
        for i in range(n)
    ]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-14:
            aug[piv][col] = 1e-12
        aug[col], aug[piv] = aug[piv], aug[col]
        div = aug[col][col]
        aug[col] = [x / div for x in aug[col]]
        for r in range(n):
            if r != col:
                f = aug[r][col]
                if f != 0.0:
                    aug[r] = [aug[r][c] - f * aug[col][c] for c in range(2 * n)]
    return [row[n:] for row in aug]


def cholesky_lower(m: list[list[float]]) -> list[list[float]]:
    """Lower-triangular Cholesky decomposition L such that L L^T = m."""
    n = len(m)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = sum(L[i][k] * L[j][k] for k in range(j))
            if i == j:
                val = max(1e-12, m[i][i] - s)
                L[i][j] = math.sqrt(val)
            else:
                L[i][j] = (m[i][j] - s) / max(1e-12, L[j][j])
    return L


def normal_two_sided_p(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def ols_hac(
    X: list[list[float]],
    y: list[float],
    maxlags: int = 3,
    ridge: float = 1e-9,
) -> dict[str, Any]:
    """Ordinary Least Squares with Newey-West Bartlett HAC standard errors."""
    n = len(y)
    k = len(X[0])
    Xt = mat_transpose(X)
    XtX = mat_mul(Xt, X)
    XtX_inv = mat_inv(XtX, ridge=ridge)
    Xty = mat_vec(Xt, y)
    beta = mat_vec(XtX_inv, Xty)

    fitted = mat_vec(X, beta)
    resid = [y[i] - fitted[i] for i in range(n)]
    y_mean = sum(y) / n
    sst = sum((yi - y_mean) ** 2 for yi in y)
    ssr = sum(e * e for e in resid)
    r2 = 1.0 - ssr / max(1e-12, sst)
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / max(1, n - k)

    # Newey-West HAC meat matrix S = sum_{l=-L}^{L} w_l sum_t (x_t e_t)(x_{t-l} e_{t-l})^T
    xe = [[X[t][j] * resid[t] for j in range(k)] for t in range(n)]
    S = [[0.0] * k for _ in range(k)]
    for t in range(n):
        xet = xe[t]
        for i in range(k):
            for j in range(k):
                S[i][j] += xet[i] * xet[j]

    for lag in range(1, min(maxlags, n - 1) + 1):
        w = 1.0 - lag / (maxlags + 1.0)
        for t in range(lag, n):
            xet = xe[t]
            xel = xe[t - lag]
            for i in range(k):
                for j in range(k):
                    S[i][j] += w * (xet[i] * xel[j] + xel[i] * xet[j])

    # Small-sample degree-of-freedom adjustment n / (n - k)
    dof_scale = n / max(1, n - k)
    cov_raw = mat_mul(mat_mul(XtX_inv, S), XtX_inv)
    se = [math.sqrt(max(1e-14, cov_raw[i][i] * dof_scale)) for i in range(k)]
    tstats = [beta[i] / se[i] for i in range(k)]
    pvals = [normal_two_sided_p(t) for t in tstats]

    return {
        "beta": beta,
        "se": se,
        "tstat": tstats,
        "pval": pvals,
        "r2": r2,
        "adj_r2": adj_r2,
        "nobs": n,
        "resid": resid,
        "fitted": fitted,
        "ssr": ssr,
    }


def ridge_timeseries_cv(
    X: list[list[float]],
    y: list[float],
    alphas: tuple[float, ...] = (0.1, 0.5, 1.0, 3.0, 10.0),
    n_splits: int = 4,
) -> dict[str, Any]:
    """Chronological TimeSeriesSplit Ridge regression (unpenalized intercept in col 0)."""
    n = len(y)
    k = len(X[0])
    # Standardize non-intercept features inside full fit after selecting best alpha via CV
    fold_size = max(12, n // (n_splits + 1))

    best_alpha = alphas[0]
    best_mse = float("inf")
    best_r2_oos = -999.0

    for alpha in alphas:
        sq_errs: list[float] = []
        y_oos: list[float] = []
        for s in range(1, n_splits + 1):
            split_idx = min(n - 6, s * fold_size)
            if split_idx < k + 5 or split_idx >= n - 2:
                continue
            X_tr, y_tr = X[:split_idx], y[:split_idx]
            X_te, y_te = X[split_idx : min(n, split_idx + fold_size)], y[split_idx : min(n, split_idx + fold_size)]
            beta = _fit_ridge(X_tr, y_tr, alpha)
            preds = mat_vec(X_te, beta)
            for yt, yp in zip(y_te, preds):
                sq_errs.append((yt - yp) ** 2)
                y_oos.append(yt)
        if not sq_errs:
            continue
        mse = sum(sq_errs) / len(sq_errs)
        y_bar = sum(y_oos) / len(y_oos)
        sst = sum((yt - y_bar) ** 2 for yt in y_oos)
        r2_oos = 1.0 - sum(sq_errs) / max(1e-12, sst)
        if mse < best_mse:
            best_mse = mse
            best_alpha = alpha
            best_r2_oos = r2_oos

    beta_full = _fit_ridge(X, y, best_alpha)
    return {
        "alpha": best_alpha,
        "beta": beta_full,
        "oos_rmse": math.sqrt(max(0.0, best_mse)),
        "oos_r2": best_r2_oos,
    }


def _fit_ridge(X: list[list[float]], y: list[float], alpha: float) -> list[float]:
    k = len(X[0])
    Xt = mat_transpose(X)
    XtX = mat_mul(Xt, X)
    for j in range(1, k):  # Do not penalize intercept at column 0
        XtX[j][j] += alpha
    return mat_vec(mat_inv(XtX, ridge=1e-9), mat_vec(Xt, y))


def fit_var_irf(
    Y: list[list[float]],
    exog: list[list[float]] | None = None,
    lags: int = 2,
    horizon: int = 12,
    n_boot: int = 120,
    seed: int = 42,
) -> dict[str, Any]:
    """Fit VAR(p) with optional exogenous controls and compute Cholesky orthogonalized IRFs + 90% CI."""
    T = len(Y)
    m = len(Y[0])
    k_ex = len(exog[0]) if exog else 0

    X_design: list[list[float]] = []
    Y_dep: list[list[float]] = []
    for t in range(lags, T):
        row = [1.0]
        for l in range(1, lags + 1):
            row.extend(Y[t - l])
        if exog:
            row.extend(exog[t])
        X_design.append(row)
        Y_dep.append(Y[t])

    n_eff = len(Y_dep)
    Xt = mat_transpose(X_design)
    XtX_inv = mat_inv(mat_mul(Xt, X_design), ridge=1e-8)
    XtY = mat_mul(Xt, Y_dep)
    B = mat_mul(XtX_inv, XtY)  # shape (1 + m*lags + k_ex, m)

    fitted = mat_mul(X_design, B)
    U = [[Y_dep[t][j] - fitted[t][j] for j in range(m)] for t in range(n_eff)]

    # Residual covariance matrix Sigma
    dof = max(1, n_eff - len(X_design[0]))
    Sigma = [[0.0] * m for _ in range(m)]
    for t in range(n_eff):
        for i in range(m):
            for j in range(m):
                Sigma[i][j] += U[t][i] * U[t][j] / dof

    # Extract lag coefficient matrices A_1 .. A_p (each m x m, where y_t = c + sum A_l y_{t-l})
    A_mats = _extract_A_mats(B, m, lags)
    P = cholesky_lower(Sigma)
    irf_orth = _compute_irf_matrices(A_mats, P, horizon)

    # Residual bootstrap for 90% confidence bands
    rng = random.Random(seed)
    boot_irfs: list[list[list[list[float]]]] = []
    for _ in range(n_boot):
        Y_sim = [list(Y[t]) for t in range(lags)]
        for t in range(n_eff):
            u_draw = U[rng.randrange(n_eff)]
            row = [1.0]
            for l in range(1, lags + 1):
                row.extend(Y_sim[-l])
            if exog:
                row.extend(exog[t + lags])
            y_hat = [sum(row[r] * B[r][j] for r in range(len(row))) + u_draw[j] for j in range(m)]
            Y_sim.append(y_hat)
        # Re-estimate fast
        Xb: list[list[float]] = []
        Yb: list[list[float]] = []
        for t in range(lags, len(Y_sim)):
            row = [1.0]
            for l in range(1, lags + 1):
                row.extend(Y_sim[t - l])
            if exog:
                row.extend(exog[t])
            Xb.append(row)
            Yb.append(Y_sim[t])
        Xbt = mat_transpose(Xb)
        Bb = mat_mul(mat_inv(mat_mul(Xbt, Xb), ridge=1e-8), mat_mul(Xbt, Yb))
        fit_b = mat_mul(Xb, Bb)
        Ub = [[Yb[t][j] - fit_b[t][j] for j in range(m)] for t in range(n_eff)]
        Sig_b = [[sum(Ub[t][i] * Ub[t][j] for t in range(n_eff)) / dof for j in range(m)] for i in range(m)]
        boot_irfs.append(_compute_irf_matrices(_extract_A_mats(Bb, m, lags), cholesky_lower(Sig_b), horizon))

    irf_lo = [[[0.0] * m for _ in range(m)] for _ in range(horizon + 1)]
    irf_hi = [[[0.0] * m for _ in range(m)] for _ in range(horizon + 1)]
    lo_idx = max(0, int(0.05 * n_boot))
    hi_idx = min(n_boot - 1, int(0.95 * n_boot))
    for h in range(horizon + 1):
        for i in range(m):
            for j in range(m):
                vals = sorted(b[h][i][j] for b in boot_irfs)
                irf_lo[h][i][j] = vals[lo_idx]
                irf_hi[h][i][j] = vals[hi_idx]

    # Log-determinant AIC
    log_det = sum(2.0 * math.log(max(1e-12, P[i][i])) for i in range(m))
    n_params = m * len(X_design[0])
    aic = log_det + 2.0 * n_params / n_eff

    return {
        "lags": lags,
        "nobs": n_eff,
        "B": B,
        "Sigma": Sigma,
        "chol_P": P,
        "irf_orth": irf_orth,
        "irf_lo": irf_lo,
        "irf_hi": irf_hi,
        "aic": aic,
        "std_shock_sizes": [P[j][j] for j in range(m)],
    }


def _extract_A_mats(B: list[list[float]], m: int, lags: int) -> list[list[list[float]]]:
    mats: list[list[list[float]]] = []
    for l in range(lags):
        start = 1 + l * m
        # B[start + col][row] gives coefficient of y_{t-l-1}[col] on y_t[row]
        A = [[B[start + c][r] for c in range(m)] for r in range(m)]
        mats.append(A)
    return mats


def _compute_irf_matrices(
    A_mats: list[list[list[float]]],
    P: list[list[float]],
    horizon: int,
) -> list[list[list[float]]]:
    m = len(P)
    lags = len(A_mats)
    Phi: list[list[list[float]]] = [[[1.0 if i == j else 0.0 for j in range(m)] for i in range(m)]]
    for h in range(1, horizon + 1):
        mat = [[0.0] * m for _ in range(m)]
        for l in range(1, min(lags, h) + 1):
            prod = mat_mul(A_mats[l - 1], Phi[h - l])
            for i in range(m):
                for j in range(m):
                    mat[i][j] += prod[i][j]
        Phi.append(mat)
    return [mat_mul(Phi[h], P) for h in range(horizon + 1)]


def granger_f_test(
    y: list[float],
    x: list[float],
    lags: int = 3,
    exog: list[list[float]] | None = None,
) -> dict[str, float]:
    """Granger causality Wald/F test of whether x lags help predict y beyond y's own lags."""
    T = len(y)
    X_r: list[list[float]] = []
    X_u: list[list[float]] = []
    y_dep: list[float] = []
    for t in range(lags, T):
        r_row = [1.0] + [y[t - l] for l in range(1, lags + 1)]
        if exog:
            r_row.extend(exog[t])
        u_row = list(r_row) + [x[t - l] for l in range(1, lags + 1)]
        X_r.append(r_row)
        X_u.append(u_row)
        y_dep.append(y[t])

    res_r = ols_hac(X_r, y_dep, maxlags=2)
    res_u = ols_hac(X_u, y_dep, maxlags=2)
    n = len(y_dep)
    k_u = len(X_u[0])
    num = max(0.0, (res_r["ssr"] - res_u["ssr"]) / lags)
    den = max(1e-12, res_u["ssr"] / max(1, n - k_u))
    f_stat = num / den
    # Chi-square / Wilson-Hilferty normal approximation for p-value with df1=lags
    chi2 = f_stat * lags
    z_approx = ((chi2 / lags) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * lags))) / math.sqrt(2.0 / (9.0 * lags))
    pval = 0.5 * math.erfc(max(0.0, z_approx) / math.sqrt(2.0)) if chi2 > 0 else 1.0
    return {"f_stat": round(f_stat, 3), "p_value": round(min(1.0, max(0.0001, pval)), 4), "lags": lags}


def kaplan_meier(durations: list[int | float], events: list[int]) -> dict[str, Any]:
    """Exact Kaplan-Meier survival curve S(t) with Greenwood standard errors."""
    pairs = sorted(zip(durations, events), key=lambda p: p[0])
    unique_times = sorted(set(float(d) for d, e in pairs if e == 1))
    s_val = 1.0
    gw_sum = 0.0
    curve: list[dict[str, float]] = [{"time": 0.0, "survival": 1.0, "se": 0.0, "at_risk": float(len(pairs)), "events": 0.0}]

    median_t: float | None = None
    for t in unique_times:
        n_risk = sum(1 for d, _ in pairs if d >= t)
        d_ev = sum(1 for d, e in pairs if d == t and e == 1)
        if n_risk <= 0:
            continue
        s_val *= 1.0 - (d_ev / n_risk)
        if n_risk > d_ev:
            gw_sum += d_ev / (n_risk * (n_risk - d_ev))
        se = s_val * math.sqrt(max(0.0, gw_sum))
        curve.append(
            {
                "time": float(t),
                "survival": round(max(0.0, min(1.0, s_val)), 4),
                "se": round(se, 4),
                "at_risk": float(n_risk),
                "events": float(d_ev),
            }
        )
        if median_t is None and s_val <= 0.5:
            median_t = float(t)

    if median_t is None:
        median_t = float(max(durations)) if durations else 0.0

    return {"curve": curve, "median_duration": median_t, "n_spells": len(pairs), "n_events": sum(events)}


def cox_ph_fit(
    durations: list[float],
    events: list[int],
    X: list[list[float]],
    max_iter: int = 25,
    l2_pen: float = 0.25,
) -> dict[str, Any]:
    """L2-regularized Cox Proportional Hazards partial-likelihood Newton-Raphson solver."""
    n = len(durations)
    p = len(X[0])
    beta = [0.0] * p

    for _ in range(max_iter):
        grad = [-l2_pen * b for b in beta]
        hess = [[-l2_pen if i == j else 0.0 for j in range(p)] for i in range(p)]

        eta = [max(-15.0, min(15.0, sum(X[i][j] * beta[j] for j in range(p)))) for i in range(n)]
        exp_eta = [math.exp(e) for e in eta]

        for i in range(n):
            if events[i] != 1:
                continue
            ti = durations[i]
            s0 = 0.0
            s1 = [0.0] * p
            s2 = [[0.0] * p for _ in range(p)]
            for k in range(n):
                if durations[k] >= ti:
                    w = exp_eta[k]
                    s0 += w
                    xk = X[k]
                    for a in range(p):
                        s1[a] += w * xk[a]
                        for b in range(p):
                            s2[a][b] += w * xk[a] * xk[b]
            if s0 <= 1e-12:
                continue
            mean_x = [s1[a] / s0 for a in range(p)]
            for a in range(p):
                grad[a] += X[i][a] - mean_x[a]
                for b in range(p):
                    hess[a][b] -= (s2[a][b] / s0) - mean_x[a] * mean_x[b]

        neg_hess = [[-hess[a][b] for b in range(p)] for a in range(p)]
        step = mat_vec(mat_inv(neg_hess, ridge=1e-6), grad)
        max_step = max(abs(s) for s in step)
        beta = [beta[j] + max(-1.0, min(1.0, step[j])) for j in range(p)]
        if max_step < 1e-5:
            break

    # Approximate SE from inverse negative Hessian at convergence
    cov = mat_inv([[-hess[a][b] for b in range(p)] for a in range(p)], ridge=1e-6)
    se = [math.sqrt(max(1e-8, cov[j][j])) for j in range(p)]
    zvals = [beta[j] / se[j] for j in range(p)]
    pvals = [normal_two_sided_p(z) for z in zvals]
    hazard_ratios = [math.exp(max(-5.0, min(5.0, b))) for b in beta]
    return {
        "beta": [round(b, 4) for b in beta],
        "se": [round(s, 4) for s in se],
        "hazard_ratio": [round(hr, 4) for hr in hazard_ratios],
        "p_value": [round(pv, 4) for pv in pvals],
    }
