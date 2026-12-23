TEST_FILES=tests runtests.py
OTHER_FILES=count.py
MODULES=vermin tests
TOP_LEVEL_FILES=${MODULES} runtests.py ${OTHER_FILES}
SEMGREP_CMD=semgrep ci --metrics off --timeout 60 --verbose
MANPAGES=docs/man/vermin.1 docs/man/vermin.ini.5
RSTMAN ?= rst2man

test-self:
	python -m vermin --violations -q -t=3 vermin

test-self-direct:
	python -c "import vermin; vermin.main()" --violations -q -t=3 vermin

test-tests:
	python -m vermin --violations -q -t=3.2- ${TEST_FILES}

test-tests-direct:
	python -c "import vermin; vermin.main()" --violations -q -t=3.2- ${TEST_FILES}

test: test-self test-tests
	./runtests.py

count:
	./count.py
	@echo "Tests: `grep -ri 'def test_' tests | wc -l | xargs`"
	@echo "Vermin SLOC: `sloccount vermin/ 2>/dev/null | grep 'python:' | xargs`"
	@echo "Tests  SLOC: `sloccount tests/ runtests.py 2>/dev/null | grep 'python:' | xargs`"

setup-venv: clean-venv
	virtualenv -p python3 .venv

setup-coverage: clean
	pip install -r misc/.coverage-requirements.txt

setup-analysis: clean
	pip install -r misc/.analysis-requirements.txt

setup-docs: clean
	pip install -r misc/.docs-requirements.txt

setup: setup-venv setup-analysis setup-docs

install-deps:
	python -m pip install --upgrade pip virtualenv

install-deps-user:
	python -m pip install --user --upgrade pip virtualenv

clean:
	find . -iname __pycache__ | xargs rm -fr
	find . -iname '*.pyc' | xargs rm -f

clean-venv:
	rm -fr .venv

clean-pypi:
	rm -fr build dist *.egg-info vermin/*.egg-info

dist-clean: clean clean-venv clean-pypi

pypi-dist: clean-pypi
	python -m pip install --upgrade build wheel twine
	python -m build

update-coverage-requirements: setup-venv setup-coverage
	pip freeze > misc/.coverage-requirements.txt

update-analysis-requirements: setup-venv setup-analysis
	pip freeze > misc/.analysis-requirements.txt

check-style:
	flake8 --count --show-source ${TOP_LEVEL_FILES}

static-analysis:
	vulture --min-confidence 70 --sort-by-size ${TOP_LEVEL_FILES}

check-unused:
	vulture --sort-by-size vermin

security-check:
	bandit -r -s B101 ${MODULES}

semgrep:
	${SEMGREP_CMD}

semgrep-dry-run:
	${SEMGREP_CMD} --dry-run

lint:
	pylint -j 0 --disable=C0103,C0114,C0115,C0116,C0209,C0302,W0201,W0311,W0621,W0703,R0801,R0902,R0903,R0904,R0911,R0912,R0913,R0914,R0915,R0916,R0917,R1702,E1101,E1136\
		${TOP_LEVEL_FILES}

check-pypi:
	pyroma --min=10 .

check: check-style check-pypi static-analysis lint

# NOTE: `check` doesn't check all because bandit doesn't run on py37+ yet.
check-all: check security-check

test-coverage:
	coverage run --source=vermin,tests runtests.py
	coverage run --append --source=vermin -m vermin -v -t=3 vermin

coverage-report:
	coverage report -m

define docs_rule
$(1): $(1).rst
	$(RSTMAN) --validate --strict --verbose --pep-references $(1).rst $(1)
endef

$(foreach manpage,$(MANPAGES),$(eval $(call docs_rule,$(manpage))))

docs: $(MANPAGES)

clean-docs:
	rm -f $(MANPAGES)

.PHONY: docs clean-docs
