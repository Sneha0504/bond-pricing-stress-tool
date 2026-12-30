# Simple commands for the project. Uses the local virtualenv.
PY = ./.venv/bin/python
PIP = ./.venv/bin/pip

setup:
	python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

data:
	$(PY) scripts/download_data.py
	$(PY) scripts/make_portfolio.py

validate:
	$(PY) scripts/validate_pricing.py

stress:
	$(PY) scripts/run_stress.py

checker:
	$(PY) scripts/check_checker.py

test:
	$(PY) -m pytest -q

run:
	./.venv/bin/streamlit run app.py

eval:
	$(PY) scripts/run_eval.py --prompt v1
	$(PY) scripts/run_eval.py --prompt v2
	$(PY) scripts/run_eval.py --prompt v3

.PHONY: setup data validate stress checker test run eval
