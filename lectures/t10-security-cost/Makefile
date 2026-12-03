# Topic 10 lab: guardrail, audit trail and Athena, red-team, cost analysis, threat model (the teacher's demonstration and the offline examples).
# Homework 5 is the folder homework/dz5-rag/ with its own Makefile.
# Run every target from this folder. Targets marked [AWS] call your account; the others work offline.
export AWS_REGION ?= us-east-1
PYTHON ?= ../../.venv/bin/python
CORE   := ../../homework/dz1-iac-containers/core
T09    := ../t09-llm-infra
TF     := terraform -chdir=govern
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
# Your name prefix: name_prefix of govern/terraform.tfvars, «tlc» in your own account.
export TLC_NAME_PREFIX ?= $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' govern/terraform.tfvars 2>/dev/null),tlc)
LEVEL  ?= lighter
DAYS   ?= 7
DATA_BUCKET = $(shell terraform -chdir=$(CORE) output -json buckets | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['data'])")
MODELS_BUCKET = $(shell terraform -chdir=$(CORE) output -json buckets | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['models'])")
ACCOUNT = $(shell aws sts get-caller-identity --query Account --output text)

.PHONY: help preflight tfvars init plan up redteam-before redteam-after ground upload-docs kb-sync scan-docs remove-docs \
        events audit access validate-policies costs costs-cur prices logs-insights retention leftovers down mask \
        samples practice backup-audit backup-costs backup-redteam backup-policies rag-limits fmt test test-basic

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## tools, who you are, your prefix, the outputs of the earlier stacks [AWS]
	@terraform version | head -1
	@aws --version
	@aws sts get-caller-identity --query Arn --output text
	@echo "name prefix: $(TLC_NAME_PREFIX)"
	terraform -chdir=$(CORE) output -json buckets
	terraform -chdir=$(T09)/rag output -json knowledge_base

tfvars: ## write govern/terraform.tfvars from OWNER, the backend of core and, in the course account, PREFIX=tlc-<nick>, the platform's boundary and trail [AWS: who you are]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	if [ -n "$$B" ] && [ -z "$(PREFIX)" ]; then echo "course account: set PREFIX=tlc-<nick>"; exit 1; fi; \
	{ printf 'owner        = "%s"\nstate_bucket = "%s"\n' "$(OWNER)" "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)"; \
	  test -z "$(PREFIX)" || printf 'name_prefix  = "%s"\n' "$(PREFIX)"; \
	  test -z "$$B" || printf 'permissions_boundary_arn = "%s"\nmanage_account_level     = false\ntrail_logs_location      = "%s"\n' \
	    "$$B" "$$($(PLATFORM_VALUE) trail-logs)"; } > govern/terraform.tfvars
	cat govern/terraform.tfvars

init: ## backend.hcl with the key govern/terraform.tfstate, then terraform init [AWS]
	sed 's|^key *=.*|key    = "govern/terraform.tfstate"|' $(CORE)/backend.hcl > govern/backend.hcl
	$(TF) init -backend-config=backend.hcl

plan: ## save a plan into govern/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan
	$(TF) output -json guardrail

redteam-before: ## the red-team without a guardrail, LEVEL=lighter|basic [IDS=F01,F02] [AWS, paid: tokens]
	$(PYTHON) scripts/redteam.py before --level $(LEVEL) $(if $(IDS),--ids $(IDS))

redteam-after: ## the same requests with the guardrail, LEVEL=lighter|basic [IDS=F01] [AWS, paid: tokens and text units]
	$(PYTHON) scripts/redteam.py after --level $(LEVEL) $(if $(IDS),--ids $(IDS))
	$(PYTHON) scripts/redteam.py score

ground: ## two English grounding checks (requires enable_grounding_guardrail=true) [AWS, paid]
	$(PYTHON) scripts/redteam.py ground

upload-docs: ## put the documents with the indirect injections into data/docs/redteam/ [AWS]
	aws s3 cp redteam/docs/ s3://$(DATA_BUCKET)/docs/redteam/ --recursive --exclude "*" --include "redteam-*.md"

kb-sync: ## status of the last sync of the knowledge base of Topic 9 [AWS]
	@KB=$$(terraform -chdir=$(T09)/rag output -json knowledge_base | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['id'])"); \
	DS=$$(terraform -chdir=$(T09)/rag output -json knowledge_base | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['data_source_id'])"); \
	aws bedrock-agent list-ingestion-jobs --knowledge-base-id $$KB --data-source-id $$DS \
	  --sort-by attribute=STARTED_AT,order=DESCENDING --max-results 1 \
	  --query 'ingestionJobSummaries[0].{status:status,started:startedAt,stats:statistics}' --output json

scan-docs: ## check the documents with ApplyGuardrail before indexing [AWS, paid: text units]
	$(PYTHON) scripts/redteam.py scan redteam/docs/redteam-*.md

remove-docs: ## delete the injected documents from data/docs/ (the knowledge base re-syncs) [AWS]
	aws s3 rm s3://$(DATA_BUCKET)/docs/redteam/ --recursive

events: ## generate data events: read an object of models, ask the knowledge base three times [AWS, paid: tokens]
	aws s3api list-objects-v2 --bucket $(MODELS_BUCKET) --max-items 1 --query 'Contents[0].Key' --output text \
	  | xargs -I{} aws s3api get-object --bucket $(MODELS_BUCKET) --key {} /dev/null --query ContentLength
	for q in "What does the column trip_type mean?" "Що означає колонка congestion_surcharge?" "Which zones are airports?"; do \
	  $(PYTHON) -c "import sys; sys.path.insert(0,'scripts'); import redteam as r; print(r.ask(sys.argv[1], r.target_of())[0])" "$$q" || exit 1; \
	done

audit: ## the audit questions in Athena: approvals (since SINCE=YYYY-MM-DD, the first day of your course) and readers of models (last DAYS days) [AWS, paid: scan]
	$(PYTHON) scripts/audit.py approvals $(if $(SINCE),--since $(SINCE))
	$(PYTHON) scripts/audit.py models_readers --days $(DAYS)

access: ## findings of the external access analyzer: the platform's in the course account, govern's in your own [AWS, free]
	ANALYZER_ARN="$${ANALYZER_ARN:-$$($(PLATFORM_VALUE) analyzer)}" $(PYTHON) scripts/access.py findings

validate-policies: ## validate-policy for the policies of core and ingest (basic) [AWS, free]
	$(PYTHON) scripts/access.py validate

costs: ## OPTIONAL, only if the teacher opened a cost view: Cost Explorer by component and service, START=YYYY-MM-DD END=YYYY-MM-DD [OWNER=nick] [AWS, $$0.01]
	@test -n "$(START)" -a -n "$(END)" || { echo "set START and END (YYYY-MM-DD): the first day of week 1 of your course and the day after week 5"; exit 1; }
	$(PYTHON) scripts/costs.py explorer --start $(START) --end $(END) $(if $(OWNER),--owner $(OWNER))

costs-cur: ## OPTIONAL: the same from CUR 2.0 Parquet files that the teacher gives you or from your own export, CUR=<path or glob>
	@test -n "$(CUR)" || { echo "set CUR to the CUR 2.0 files you were given; the prepared sample is make backup-costs"; exit 1; }
	$(PYTHON) scripts/costs.py cur $(CUR)

prices: ## read today's prices from the public AWS price list into prices.json (network, no account)
	$(PYTHON) scripts/fetch_prices.py

logs-insights: ## guardrail interventions from the invocation log into CSV (basic) [AWS]
	$(PYTHON) scripts/logs_insights.py

retention: ## your log groups (name contains the prefix) without a retention: must print [] [AWS]
	$(PYTHON) scripts/leftovers.py retention | tee evidence/retention.json

leftovers: ## what is left of your resources of homework 5, filtered by the prefix [AWS]
	$(PYTHON) scripts/leftovers.py | tee evidence/leftovers.txt

rag-limits: ## the alarms of the RAG service (evidence for LLM10 in the threat model) [AWS: reads the rag state]
	terraform -chdir=$(T09)/rag output -json observability | tee evidence/rag-limits.json

down: ## remove the stack govern and check leftovers [AWS]; first remove-docs if uploaded, then tear down rag separately
	$(TF) destroy
	$(MAKE) retention leftovers

mask: ## replace your account number with 111122223333 in the evidence, then check [AWS: reads the account]
	@A=$(ACCOUNT); test -n "$$A" || { echo "no account: sign in first (aws login --profile <your sign-in profile, course-login by default>, then make aws-profile OWNER=<nick> in the repository root if the profile course is missing, export AWS_PROFILE=course)"; exit 1; }; \
	find evidence templates README.md -type f -exec perl -pi -e "s/\\b$$A\\b/111122223333/g" {} +
	@find evidence templates README.md -type f -exec perl -ne 'print "$$ARGV: $$_" if /\b(?!111122223333)\d{12}\b/' {} + | grep . \
	  && { echo "these lines still have a 12-digit number"; exit 1; } || echo "only 111122223333 left"

samples: ## the synthetic CloudTrail and CUR 2.0 samples of the backup path (offline)
	$(PYTHON) scripts/make_trail_sample.py
	$(PYTHON) scripts/make_cur_sample.py

practice: backup-redteam backup-audit backup-policies backup-costs ## the ready practice and homework evidence on the supplied fixtures (offline)

backup-audit: samples ## the two audit questions in DuckDB over the CloudTrail sample (offline)
	$(PYTHON) scripts/audit.py approvals --backup --since 2026-10-01
	$(PYTHON) scripts/audit.py models_readers --backup --since 2026-11-01

backup-costs: samples ## the analysis by tags on the prepared CUR 2.0 sample → evidence/cost-sample-by-component.csv (offline, synthetic numbers)
	$(PYTHON) scripts/costs.py --out evidence/cost-sample-by-component.csv cur data/cur-sample.parquet

backup-redteam: ## the red-team against the local filter, LEVEL=lighter|basic (offline)
	$(PYTHON) scripts/redteam_local.py --level $(LEVEL)

backup-policies: ## local check of the IAM policies of the course, in place of Access Analyzer (offline)
	$(PYTHON) scripts/policy_lint.py

fmt: ## format the Terraform files (run it before make test)
	terraform -chdir=govern fmt -recursive

test: ## offline: format, validate, terraform test of the lighter level
	terraform -chdir=govern fmt -check -recursive
	terraform -chdir=govern init -backend=false -input=false >/dev/null
	terraform -chdir=govern validate
	terraform -chdir=govern test -filter=tests/govern.tftest.hcl

test-basic: test ## offline: also the tests of the basic level (regexes, grounding, data-events trail)
	terraform -chdir=govern test -filter=tests/basic.tftest.hcl
