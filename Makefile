codespell:
	codespell -w $(shell git ls-files)

codespell-check:
	codespell $(shell git ls-files)

coverage.xml: testcov
	coverage xml

coverage-report: testcov
	coverage report

format:
	ruff check --fix simplicitee streamflow
	black --target-version py311 simplicitee streamflow

format-check:
	ruff check simplicitee streamflow
	black --target-version py311 --diff --check simplicitee streamflow

pyupgrade:
	pyupgrade --py3-only --py311-plus $(shell git ls-files '*.py')

test:
	python -m pytest -rs ${PYTEST_EXTRA}

testcov:
	python -m pytest -rs --cov --junitxml=junit.xml -o junit_family=legacy --cov-report= ${PYTEST_EXTRA}

typing:
	mypy streamflow tests docs/source/conf.py docs/tests
