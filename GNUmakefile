SHELL :=	/bin/bash

help:
	@echo "targets:"
	@echo "  test: run unit tests"
	@echo "  validate: validate json definitions files"
	@echo "  pass: pass a turn for post-market.json save file."

test:
	python3 -m pytest -v tests

validate:
	./scripts/cp3-validate.py definitions --save saves/example_save.json
	./scripts/cp3-validate.py definitions --save post-market.json

pass:
	@clear
	./scripts/cp3-production.py post-market.json pre-market.json |& tee pre-market.log
	./scripts/cp3-market.py pre-market.json post-market.json |& tee post-market.log


