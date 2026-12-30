.PHONY: install snapshot fetch-live warehouse models export-pbi build-docs app test test-offline all clean

PYTHON ?= python3

install:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt

snapshot:
	$(PYTHON) -m src.ingest.generate_demo_snapshots

fetch-live:
	$(PYTHON) -m src.ingest.fetch_all --mode live

warehouse:
	$(PYTHON) -m src.warehouse.build_db

models:
	$(PYTHON) -m src.models.run_models

export-pbi:
	$(PYTHON) -m src.warehouse.build_db --export-only

build-docs:
	$(PYTHON) -m src.exports.build_static_html

app:
	streamlit run app/streamlit_app.py

test-offline:
	$(PYTHON) -m unittest discover -s tests -p "test_offline_core.py" -v

test:
	$(PYTHON) -m pytest tests/ -v

all: warehouse models build-docs

clean:
	rm -rf data/warehouse/*.duckdb data/warehouse/*.duckdb.wal data/warehouse/*.sqlite .pytest_cache
