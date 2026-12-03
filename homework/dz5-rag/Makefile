# Homework 5: a RAG service for one group on a Bedrock knowledge base, and the checks of your own case.
# Run every target from this folder. Targets marked [AWS] call your account; the others work offline.
# Only the group operator runs the [AWS] targets: make start, then make stop.
export AWS_REGION ?= us-east-1
SHELL       := /bin/bash
.SHELLFLAGS := -o pipefail -c
Q       ?= What does RatecodeID 5 mean?
# the shared environment of the course repository when it is there, else the one `make setup` creates here
PYTHON  ?= $(firstword $(wildcard ../../.venv/bin/python) $(wildcard .venv/bin/python) python3)
# the stack core of homework 1: the state bucket, the data bucket, the ECR repository
CORE    ?= ../dz1-iac-containers/core
PLATFORM_VALUE ?= scripts/platform_value.sh
TF      := terraform -chdir=rag
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
DICT    := https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf
DICT_MIRROR := https://home4.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf
PDF     := docs/tlc/data_dictionary_trip_records_green.pdf
DOCS_URI = $(shell terraform -chdir=$(CORE) output -json buckets | $(PYTHON) -c "import json,sys; print('s3://' + json.load(sys.stdin)['data'] + '/docs/')")
KB       = $(shell $(TF) output -json knowledge_base | $(PYTHON) -c "import json,sys; d=json.load(sys.stdin); print(d['id'], d['data_source_id'])")
REPO_URL = $(shell terraform -chdir=$(CORE) output -raw ecr_repository_url)

.PHONY: help setup unit test check planned cloud ask-local docs preflight tfvars init image plan up upload ingest verify start \
        jobs ask replay stop leftovers

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

setup: ## create .venv here unless the course repository's environment is next to this folder
	@if [ -x ../../.venv/bin/python ]; then echo "using ../../.venv"; \
	  else python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt && echo ".venv is ready"; fi

unit: ## unit tests of the RAG modules (offline)
	PYTHONPATH=lib $(PYTHON) -m unittest discover -s tests

test: unit ## offline: terraform fmt and validate, the scripts compile
	$(TF) fmt -check -recursive
	$(TF) init -backend=false -input=false >/dev/null
	$(TF) validate
	$(PYTHON) -m py_compile scripts/*.py rag-homework/*.py

check: ## local check of the three classroom cases, offline; CASE=rag-homework/my-case.json adds your own
	$(PYTHON) rag-homework/check_rag.py $(if $(CASE),--case $(CASE)) --out evidence/rag.json

planned: ## the inputs the service would get, masked, no network: CASE=rag-homework/my-case.json -> evidence/planned.json
	@test -n "$(CASE)" || { echo "set CASE=rag-homework/my-case.json"; exit 1; }
	$(PYTHON) rag-homework/check_cloud.py --case $(CASE) --dry-run --out evidence/planned.json

cloud: ## the same three requests sent to your own service, signed with your role: CASE=rag-homework/my-case.json -> evidence/cloud.json [AWS, tokens]
	@test -n "$(CASE)" || { echo "set CASE=rag-homework/my-case.json"; exit 1; }
	$(PYTHON) rag-homework/check_cloud.py --case $(CASE) --out evidence/cloud.json

ask-local: ## the handler with the local fallback over docs/: no AWS, no tokens
	RAG_BACKEND=local RAG_DOCS_DIR=docs PYTHONPATH=lib $(PYTHON) -m tlc_prep.rag_api "$(Q)"

docs: ## optional: download the TLC data dictionary PDF into docs/tlc/ (the service then also answers from it)
	@set -eu; tmp="$$(mktemp "$(PDF).XXXXXX")"; trap 'rm -f "$$tmp"' EXIT; \
	  curl -sSfL -o "$$tmp" "$(DICT)" || curl -sSfL -o "$$tmp" "$(DICT_MIRROR)"; \
	  test "$$(head -c 4 "$$tmp")" = "%PDF"; mv "$$tmp" "$(PDF)"
	ls -l docs/tlc

preflight: ## tools, who you are, core of homework 1, the quota of knowledge bases, leftovers of the same name [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}} ({{.Server.Arch}})'
	@aws --version
	@set -eu; me=$$(aws sts get-caller-identity --query Arn --output text); \
	  case "$$me" in *:root) echo "this is the root user: sign in as your student role (aws login)"; exit 1;; esac; \
	  echo "$$me" | sed -E 's/[0-9]{12}/<account>/'
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: apply core of homework 1 first, or set CORE=<its folder>"; exit 1; }
	@terraform -chdir=$(CORE) output -raw ecr_repository_url >/dev/null || { echo "core is not applied: make up in its folder"; exit 1; }
	@n=$$($(PYTHON) scripts/ops.py kbcount) || { echo "$$n knowledge bases in the account (hard limit 100): wait for other groups to stop theirs"; exit 1; }; \
	  echo "knowledge bases in the account: $$n"
	@n=$$(aws bedrock get-inference-profile --inference-profile-identifier us.amazon.nova-2-lite-v1:0 --query 'length(models)' --output text 2>/dev/null || echo unknown); \
	  echo "regions of the Nova 2 Lite profile: $$n (expected 3)"; test "$$n" = 3 -o "$$n" = unknown
	@$(PYTHON) scripts/leftovers.py | sed 's/nothing of Topic 9 is left/no leftovers of this stack/' \
	  || { echo "a stack of this name is still there: make stop CONFIRM=yes"; exit 1; }

tfvars: ## write rag/terraform.tfvars from OWNER; in the course account it adds the prefix, the boundary and expires_on [AWS]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: apply core of homework 1 first, or set CORE=<its folder>"; exit 1; }
	@B="$(BOUNDARY_ARN)"; [ -n "$$B" ] || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  { printf 'owner        = "%s"\nstate_bucket = "%s"\n' "$(OWNER)" "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)"; \
	  printf 'expires_on   = "%s"\n' "$$($(PYTHON) scripts/ops.py expiry $(or $(DAYS),1))"; \
	  if [ -n "$$B" ]; then \
	    printf 'name_prefix              = "%s"\npermissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$(or $(NAME_PREFIX),tlc-$(OWNER))" "$$B"; \
	  fi; } > rag/terraform.tfvars
	cat rag/terraform.tfvars

init: ## backend.hcl with its own state key, then terraform init [AWS]
	sed 's|^key *=.*|key    = "dz5-rag/terraform.tfstate"|' $(CORE)/backend.hcl > rag/backend.hcl
	$(TF) init -input=false -backend-config=backend.hcl

image: unit ## push the image dev-rag-<hash> to the ECR repository of core (once per code state), write rag/image.auto.tfvars [AWS]
	@set -eu; tag=$$($(PYTHON) scripts/ops.py tag); url="$(REPO_URL)"; repo="$${url##*/}"; \
	  find_digest() { aws ecr describe-images --repository-name "$$repo" --image-ids imageTag="$$tag" \
	    --query 'imageDetails[0].imageDigest' --output text 2>/dev/null || true; }; \
	  digest=$$(find_digest); \
	  if [ -z "$$digest" ] || [ "$$digest" = None ]; then \
	    aws ecr get-login-password | docker login --username AWS --password-stdin "$${url%%/*}"; \
	    $(BUILD) -f image/Dockerfile -t "$$url:$$tag" --push lib; \
	    digest=$$(find_digest); \
	  fi; \
	  test -n "$$digest" -a "$$digest" != None; \
	  printf 'lambda_image_uri = "%s@%s"\n' "$$url" "$$digest" > rag/image.auto.tfvars; \
	  cat rag/image.auto.tfvars

plan: ## save a plan into rag/tfplan and print it [AWS]
	$(TF) plan -input=false -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply -input=false tfplan

upload: ## put the course document (and the PDF, if you downloaded it) into the zone docs/ of your data bucket [AWS]
	@set -eu; dst="$(DOCS_URI)"; test -n "$$dst"; files="course/course-system-uk.md"; \
	  if [ -f $(PDF) ]; then files="$$files tlc/data_dictionary_trip_records_green.pdf"; fi; \
	  for key in $$files; do test -f "docs/$$key" -a -f "docs/$$key.metadata.json"; done; \
	  for key in $$files; do aws s3 cp "docs/$$key" "$${dst%/}/$$key"; aws s3 cp "docs/$$key.metadata.json" "$${dst%/}/$$key.metadata.json"; done

ingest: ## start the ingestion job and wait for it (retries while other jobs of the account run) [AWS]
	@set -eu; set -- $(KB); $(PYTHON) scripts/ops.py ingest "$$1" "$$2"

verify: ## two or three control questions through the service [AWS, tokens]
	$(PYTHON) scripts/ops.py verify $$([ -f $(PDF) ] && echo --pdf)

start: ## the whole chain for the group operator: OWNER=<nick> make start; prints the service URL, ends with the reminder to stop [AWS]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first"; exit 1; }
	$(MAKE) tfvars
	$(MAKE) preflight
	$(MAKE) init
	$(MAKE) image plan up upload ingest verify || { echo "The stack may be partly up: fix the cause and run the failed targets again, or make stop CONFIRM=yes"; exit 1; }
	@echo "RAG_URL=$$($(TF) output -json api | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['function_url'])")"
	@echo "Ready. The members send planned.json; you run make replay. When the group has its evidence: make stop CONFIRM=yes"

jobs: ## the last ingestion jobs and their statistics [AWS]
	@set -eu; set -- $(KB); aws bedrock-agent list-ingestion-jobs --knowledge-base-id "$$1" --data-source-id "$$2" \
	  --sort-by attribute=STARTED_AT,order=DESCENDING --max-results 5 \
	  --query 'ingestionJobSummaries[].{id:ingestionJobId,status:status,started:startedAt,scanned:statistics.numberOfDocumentsScanned,indexed:statistics.numberOfNewDocumentsIndexed,failed:statistics.numberOfDocumentsFailed}' \
	  --output table

ask: ## one question to the service, signed with SigV4: make ask Q="..." [AWS, tokens]
	$(PYTHON) scripts/ask.py "$(Q)"

replay: ## the operator replays a member's planned.json: make replay MEMBER=<nick> PLANNED=<file> -> evidence/replayed-<nick>.json [AWS, tokens]
	@echo "$(MEMBER)" | grep -Eq '^[a-z0-9][a-z0-9-]{0,20}$$' || { echo "set MEMBER=<nick of the member>"; exit 1; }
	@test -f "$(PLANNED)" || { echo "set PLANNED=<the member's planned.json>"; exit 1; }
	$(PYTHON) rag-homework/replay_planned.py --planned "$(PLANNED)" --out evidence/replayed-$(MEMBER).json

stop: ## destroy the stack, remove the uploaded documents and the image, check for leftovers: make stop CONFIRM=yes [AWS]
	@test "$(CONFIRM)" = "yes" || { echo "save the evidence first, then run make stop CONFIRM=yes"; exit 1; }
	@test -f rag/terraform.tfvars || { echo "rag/terraform.tfvars is missing: make tfvars OWNER=<nick> first"; exit 1; }
	@if [ -f rag/backend.hcl ]; then \
	  $(TF) init -input=false -backend-config=backend.hcl >/dev/null && \
	  $(TF) destroy -input=false -auto-approve -var "lambda_image_uri=placeholder@sha256:$$(printf '%064d' 0)"; \
	  else echo "no rag/backend.hcl: the stack was never initialised, nothing to destroy"; fi
	@set -eu; dst="$(DOCS_URI)"; test -n "$$dst"; \
	  for key in course/course-system-uk.md tlc/data_dictionary_trip_records_green.pdf; do \
	    aws s3 rm "$${dst%/}/$$key"; aws s3 rm "$${dst%/}/$$key.metadata.json"; done
	@url="$(REPO_URL)"; tag=$$($(PYTHON) scripts/ops.py tag); \
	  aws ecr batch-delete-image --repository-name "$${url##*/}" --image-ids imageTag="$$tag" --query 'failures' --output text \
	  || echo "could not delete the image $$tag: remove it in the ECR console or leave it, core teardown removes the repository"
	rm -f rag/image.auto.tfvars rag/tfplan
	$(MAKE) leftovers

leftovers: ## what of this stack is still alive in the account [AWS]
	$(PYTHON) scripts/leftovers.py | sed 's/nothing of Topic 9 is left/nothing of this stack is left/'
