.PHONY: install test demo

install:
	pip install -r requirements.txt pytest

test:
	python -m pytest tests/ -q

demo:
	python -m prompt_studio migrate examples/support-bot.yml --from before --to after --out-dir prompt-report --fail-on never
