help:
	@echo "targets:"
	@echo "  test: run unit tests"
	@echo "  validate: validate json definitions files"

test:
	python3 -m pytest -v tests

validate:
	./scripts/cp3-validate.py definitions --save saves/example_save.json


