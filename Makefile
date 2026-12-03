# Course repository: local commands. Nothing here changes an AWS account; aws-profile only reads who you are.
PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
LOGIN   ?= course-login
PROFILE ?= course

.PHONY: help setup test lab aws-profile

help:
	@echo "make setup      create $(VENV) and install requirements.txt"
	@echo "make test       check the lab files offline (no AWS, no network)"
	@echo "make lab        open JupyterLab"
	@echo "make aws-profile OWNER=<nick>  CLI profiles of the course account after aws login --profile $(LOGIN)"

setup:
	@$(PYTHON) -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 'Python 3.12 or newer is needed, and $(PYTHON) is ' + sys.version.split()[0] + '. Try: make setup PYTHON=python3.12')"
	$(PYTHON) -m venv $(VENV)
	$(BIN)/python -m pip install --quiet --upgrade pip
	$(BIN)/python -m pip install --quiet -r requirements.txt
	@$(BIN)/python -c "import duckdb, sys; print('Python', sys.version.split()[0], '| DuckDB', duckdb.__version__)"

test:
	$(BIN)/python -m unittest discover -s tests -v

lab:
	$(BIN)/jupyter lab

aws-profile:
	@OWNER="$(OWNER)" LOGIN="$(LOGIN)" PROFILE="$(PROFILE)" bash scripts/aws_profile.sh
	aws sts get-caller-identity --profile $(PROFILE) --query Arn --output text
