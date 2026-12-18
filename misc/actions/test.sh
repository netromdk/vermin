#!/bin/bash
set -x

PYTHON_VERSION=$(python -c "import sys;v=sys.version_info;print('%d.%d' % (v[0],v[1]))") || exit 1

if [[ $PYTHON_VERSION = 3.0 ]];
then
  # Python 3.0 will error with "vermin is a package and cannot be directly executed" if run via
  # `python -m vermin` so run it directly instead.
  make test-self-direct test-tests-direct
elif [[ $PYTHON_VERSION = 3.1 ]];
then
  make test-self test-tests
elif [[ $PYTHON_VERSION = 3.2 ||
        $PYTHON_VERSION = 3.3 ||
        $PYTHON_VERSION = 3.4 ||
        $PYTHON_VERSION = 3.5 ||
        $PYTHON_VERSION = 3.6 ]];
then
  make test
else
  setup() {
    make install-deps setup-venv
    source .venv/bin/activate
    make setup-coverage
  }

  # Even if .venv is found, make sure required executables are found, otherwise setup anyway.
  if [[ ! -d .venv ]] || [[ ! -f .venv/bin/coveralls ]]; then
    setup
  else
    source .venv/bin/activate
  fi

  # Coverage's default ctrace is very slow for Python 3.12 in CI. Force it to use the faster sysmon
  # instead.
  if [[ $PYTHON_VERSION = 3.12 ]]; then
    export COVERAGE_CORE="${COVERAGE_CORE:-sysmon}"
  fi

  make test-coverage

  CODE=$?
  echo "Test exit code: $CODE"
  if [ $CODE -ne 0 ]; then
    exit 1
  fi

  # Python 3.7 lacks AST end positions, so much version-gated code and many tests cannot run. The
  # per-job result is structurally below 95%, so skip the upload even though the report is still
  # useful.
  if [[ $PYTHON_VERSION = 3.7 ]]; then
    coverage report -m
  else
    # Output debug info to be able to troubleshoot in cases when the Coveralls command beneath
    # fails.
    coveralls debug --service=github-actions

    # Note that it requires COVERALLS_REPO_TOKEN to be set!
    for i in {1..5}; do
      coveralls --service=github-actions
      CODE=$?
      echo "Coveralls exit code: $CODE"
      if [ $CODE -eq 0 ]; then break; fi
      sleep 10
    done
  fi
fi
