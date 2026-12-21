# AdInsight Copilot — developer commands
PY ?= python
NPM ?= npm

.PHONY: install install-backend install-frontend backend frontend dev test test-backend test-frontend build eval-detection eval-retrieval eval-benchmark ui-fixtures demo-data reset clean

install: install-backend install-frontend

install-backend:
	cd backend && $(PY) -m pip install -r requirements.txt

install-frontend:
	cd frontend && $(NPM) install

backend:
	cd backend && $(PY) -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

frontend:
	cd frontend && $(NPM) run dev

dev:
	@echo "Starting backend (:8000) and frontend (:5173). Ctrl+C stops both."
	@trap 'kill 0' INT TERM; $(MAKE) backend & $(MAKE) frontend & wait

test: test-backend test-frontend

test-backend:
	cd backend && $(PY) -m pytest --cov=app --cov-report=term-missing

test-frontend:
	cd frontend && $(NPM) test

build:
	cd frontend && $(NPM) run build

# Offline evaluations (write JSON into docs/eval/)
eval-detection:
	cd backend && $(PY) -m scripts.evaluate_detection --seeds 20 --json ../docs/eval/anomaly_detection_eval.json

eval-retrieval:
	cd backend && $(PY) -m scripts.evaluate_retrieval --embedding local --json ../docs/eval/retrieval_eval_local.json

# V2 benchmark on synthetic data, about one minute (writes docs/eval/benchmark_v2.json)
eval-benchmark:
	cd backend && $(PY) scripts/run_benchmark.py --workers 6 --seeds 8

# Refresh the API responses used by the V2 frontend tests
ui-fixtures:
	cd backend && $(PY) scripts/export_ui_fixtures.py

# Regenerate the synthetic demo CSV (deterministic)
demo-data:
	cd backend && $(PY) -m scripts.generate_demo_data

# Delete the local database and vector index (demo data, reviews, reports, eval runs). Source files are untouched.
reset:
	rm -rf backend/storage

clean: reset
	rm -rf frontend/dist backend/.pytest_cache backend/.coverage
