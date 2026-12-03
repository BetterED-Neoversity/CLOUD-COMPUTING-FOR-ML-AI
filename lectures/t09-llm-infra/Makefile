# Topic 9 lab: a Bedrock knowledge base on S3 Vectors, a RAG service behind a Function URL,
# token metrics. Run every target from this folder.
# Targets marked [AWS] call your account; the others work offline.
export AWS_REGION ?= us-east-1
# Image tags in the core repository are immutable: after a change in rag_api.py build a new
# one, e.g. make image VERSION=0.9.1 && make plan && make up.
VERSION ?= 0.9.0
Q       ?= What does RatecodeID 5 mean?
PYTHON  ?= ../../.venv/bin/python
T02     := ../t02-iac-containers
CORE    := ../../homework/dz1-iac-containers/core
LIB     := $(T02)/tlc-prep/src
TF      := terraform -chdir=rag
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
DICT    := https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf
DICT_MIRROR := https://home4.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf
CORPUS  := tlc/data_dictionary_trip_records_green.pdf course/course-system-uk.md
CORPUS_FILES := $(addsuffix .metadata.json,$(CORPUS)) $(CORPUS)
OUT      = $(TF) output -json
DOCS     = $(shell $(OUT) knowledge_base | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['docs_uri'])")
KB       = $(shell $(OUT) knowledge_base | $(PYTHON) -c "import json,sys; d=json.load(sys.stdin); print(d['id'], d['data_source_id'])")
REPO_URL = $(shell terraform -chdir=$(CORE) output -raw ecr_repository_url)
PREFIX   = $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' rag/terraform.tfvars 2>/dev/null),tlc)


.PHONY: unit help preflight tfvars init image prepare plan up docs upload sync jobs kb-logs ask eval invocation-logs \
        metrics prices ask-local eval-local restore-checkpoint check leftovers down clean-docs test

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## tools, who you are, the outputs of core and ingest the stack needs [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}} ({{.Server.Arch}})'
	@aws --version
	@aws sts get-caller-identity --query Arn --output text
	terraform -chdir=$(CORE) output -json buckets
	terraform -chdir=../../homework/dz2-sagemaker-training/ingest output -json manifests

tfvars: ## write rag/terraform.tfvars from OWNER and the backend of core; in the course account it adds the prefix and the boundary [AWS: who you are]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	{ printf 'owner        = "%s"\nstate_bucket = "%s"\n' "$(OWNER)" "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)"; \
	  test -z "$$B" || printf 'name_prefix              = "tlc-%s"\npermissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$(OWNER)" "$$B"; \
	} > rag/terraform.tfvars
	cat rag/terraform.tfvars

init: ## backend.hcl with the key rag/terraform.tfstate, then terraform init [AWS]
	sed 's|^key *=.*|key    = "rag/terraform.tfstate"|' $(CORE)/backend.hcl > rag/backend.hcl
	cat rag/backend.hcl
	$(TF) init -backend-config=backend.hcl

unit: ## the unit tests of the three TODOs (offline); make image runs them first
	PYTHONPATH=$(LIB) $(PYTHON) -m unittest discover -s tests

image: unit ## build the lambda target with the RAG modules, push it, write rag/image.auto.tfvars [AWS]
	$(BUILD) --target lambda -t tlc-prep:lambda-$(VERSION) --load $(T02)/tlc-prep
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO_URL)))
	docker tag tlc-prep:lambda-$(VERSION) $(REPO_URL):lambda-$(VERSION)
	docker push $(REPO_URL):lambda-$(VERSION)
	printf 'lambda_image_uri = "%s@%s"\n' "$(REPO_URL)" \
	  "$$(aws ecr describe-images --repository-name $(notdir $(REPO_URL)) --image-ids imageTag=lambda-$(VERSION) --query 'imageDetails[0].imageDigest' --output text)" \
	  > rag/image.auto.tfvars
	cat rag/image.auto.tfvars

prepare: ## verify course prerequisites, download the public corpus, initialize and build [AWS]
	$(MAKE) preflight
	$(MAKE) docs
	$(MAKE) init
	$(MAKE) image

plan: ## save a plan into rag/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

docs: ## download the TLC data dictionary of Green trips into docs/tlc/
	@set -eu; pdf="docs/tlc/data_dictionary_trip_records_green.pdf"; tmp="$$(mktemp "$$pdf.XXXXXX")"; \
	  trap 'rm -f "$$tmp"' EXIT; \
	  curl -sfL -o "$$tmp" "$(DICT)" || curl -sSfL -o "$$tmp" "$(DICT_MIRROR)"; \
	  test "$$(head -c 4 "$$tmp")" = "%PDF"; \
	  mv "$$tmp" "$$pdf"
	ls -l docs/tlc docs/course

upload: ## put docs/ into the zone docs/ of the bucket data: the events start an ingestion job [AWS]
	@set -eu; dst="$(DOCS)"; test -n "$$dst"; \
	  for key in $(CORPUS_FILES); do test -f "docs/$$key"; done; \
	  for key in $(CORPUS_FILES); do aws s3 cp "docs/$$key" "$${dst%/}/$$key"; done
	@echo "The sync function starts an ingestion job about a minute after the last upload: make jobs"

sync: ## start an ingestion job by hand (when the documents were there before the rule) [AWS]
	aws bedrock-agent start-ingestion-job --knowledge-base-id $(word 1,$(KB)) --data-source-id $(word 2,$(KB)) \
	  --query 'ingestionJob.{id:ingestionJobId,status:status}' --output table

jobs: ## the last ingestion jobs and their statistics [AWS]
	aws bedrock-agent list-ingestion-jobs --knowledge-base-id $(word 1,$(KB)) --data-source-id $(word 2,$(KB)) \
	  --sort-by attribute=STARTED_AT,order=DESCENDING --max-results 5 \
	  --query 'ingestionJobSummaries[].{id:ingestionJobId,status:status,started:startedAt,scanned:statistics.numberOfDocumentsScanned,indexed:statistics.numberOfNewDocumentsIndexed,failed:statistics.numberOfDocumentsFailed}' \
	  --output table

kb-logs: ## the available ingestion diagnostics from the last hour [AWS]
	@set -eu; group=$$($(OUT) knowledge_base | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['log_group'] or '')"); \
	  if [ -z "$$group" ]; then group=$$($(OUT) sync | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['log_group'])"); fi; \
	  aws logs tail "$$group" --since 1h --format short

ask: ## one question to the service, signed with SigV4: make ask Q="..." [AWS, tokens]
	$(PYTHON) scripts/ask.py "$(Q)"

eval: ## the 10 control questions, evidence/eval.csv [AWS, tokens]
	$(PYTHON) scripts/eval.py

invocation-logs: ## your records of Bedrock invocation logging for the last 15 minutes (prompts and answers) [AWS]
	@group=$$($(OUT) observability | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['invocation_log_group'] or '')"); \
	test -n "$$group" || { echo "invocation_log_group is empty: in the course account set invocation_log_group_name (ask the teacher)"; exit 1; }; \
	aws logs filter-log-events --log-group-name "$$group" --start-time $$(( ($$(date +%s) - 900) * 1000 )) \
	  --filter-pattern '"$(PREFIX)-lambda-rag"' --query 'events[-5:].message' --output text

metrics: ## tokens, latency, time to first token, throttles and $ of the last 3 hours, evidence/metrics.json [AWS]
	$(PYTHON) scripts/metrics.py --hours 3

prices: ## today's prices of this lab from the public AWS price list into prices.json; the old file is kept as prices.json.bak
	$(PYTHON) scripts/prices.py > prices.json.tmp
	cp prices.json prices.json.bak
	mv prices.json.tmp prices.json
	@echo "The lesson's numbers use the previous price file (prices.json.bak until you overwrite it again)."

ask-local: ## the handler with the local fallback over docs/: no AWS, no tokens
	RAG_BACKEND=local RAG_DOCS_DIR=docs PYTHONPATH=$(LIB) $(PYTHON) -m tlc_prep.rag_api "$(Q)"

eval-local: ## the control questions against the local fallback: retrieval only
	RAG_BACKEND=local RAG_DOCS_DIR=docs PYTHONPATH=$(LIB) $(PYTHON) scripts/eval.py --local --out evidence/eval-local.csv

restore-checkpoint: ## restore the three worked-example files for this lab or homework 5
	$(PYTHON) scripts/checkpoint.py

check: ## self-check of the three TODOs, offline: terraform test (TODO 1, 2), then the unit tests (TODO 3)
	$(TF) init -backend=false -input=false >/dev/null
	$(TF) test; tf=$$?; \
	PYTHONPATH=$(LIB) $(PYTHON) -m unittest discover -s tests -v; py=$$?; \
	test $$tf -eq 0 -a $$py -eq 0

leftovers: ## what of Topic 9 is still alive [AWS]
	$(PYTHON) scripts/leftovers.py

down: ## destroy the stack rag at the end of the current lab (CONFIRM=yes) [AWS]
	@test "$(CONFIRM)" = "yes" || { echo "save your evidence first, then run make down CONFIRM=yes"; exit 1; }
	$(TF) destroy

clean-docs: ## after down, remove just the lab's documents: make clean-docs DOCS=<saved docs URI> [AWS]
	@set -eu; dst="$(DOCS)"; case "$$dst" in s3://*/docs/) ;; *) echo "Set DOCS to the saved s3://…/docs/ URI"; exit 1;; esac; \
	  for key in $(CORPUS_FILES); do aws s3 rm "$${dst%/}/$$key"; done

test: ## offline: terraform fmt and validate, scripts compile
	$(TF) fmt -check -recursive
	$(TF) init -backend=false -input=false >/dev/null
	$(TF) validate
	$(PYTHON) -m py_compile scripts/*.py
