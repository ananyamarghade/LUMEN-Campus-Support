.PHONY: dev seed reset test verify

dev:
	python scripts/dev_all.py

seed:
	python scripts/seed_lumen.py

reset:
	python scripts/reset_demo.py

test:
	python -m pytest -v
	python eval/run_eval.py

verify:
	python scripts/check_no_comments.py
	python scripts/check_ui_strings.py
	python scripts/check_helplines.py
	python scripts/check_readability.py
	python scripts/check_hardcoding.py
	python -m pytest -v
	python eval/run_eval.py
	npm --prefix frontend run build
