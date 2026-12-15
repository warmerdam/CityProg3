SHELL :=	/bin/bash

help:
	@echo "targets:"
	@echo "  test: run unit tests"
	@echo "  validate: validate json definitions files"
	@echo "  pass: pass a turn for Dec2026 save file."

test:
	python3 -m pytest -v tests

validate:
	./scripts/cp3-validate.py definitions --save saves/example_save.json
	./scripts/cp3-validate.py definitions --save saves/Dec2026.2.json

pass:
	@clear
	./scripts/cp3-pass.py Dec2026


