# Homework 1: the stack core in Terraform, the image tlc-prep in ECR, the KFP pipeline.
# Run every target from this folder. Targets marked [AWS] call your account.
export AWS_REGION ?= us-east-1
# a failed command before | tee fails the target too
SHELL       := /bin/bash
.SHELLFLAGS := -o pipefail -c
VERSION ?= 0.1.0
PYTHON  ?= ../../.venv/bin/python
TF      := terraform -chdir=core
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
ACCOUNT  = $(shell aws sts get-caller-identity --query Account --output text)
REPO_URL = $(shell $(TF) output -raw ecr_repository_url)
# name_prefix of core/terraform.tfvars: tlc in your own account, tlc-<owner> in the course account
PREFIX   = $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' core/terraform.tfvars 2>/dev/null),tlc)
REPO     = $(PREFIX)-prep
# the course repository's script: the boundary and the trail of the course platform, empty in your own account
PLATFORM_VALUE ?= ../../scripts/platform_value.sh

.PHONY: help preflight start tfvars bootstrap init generate plan up build run-processing push digests kfp \
        validate-policies passrole-zip logs-insights evidence mask down leftovers test

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## versions of the tools and who you are in AWS [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}} ({{.Server.Arch}})'
	@aws --version
	@aws sts get-caller-identity --query Arn --output text

start: ## create or verify what Topic 1 leaves (bucket, data, reader role, log group, baseline report); safe to repeat [AWS]
	@test -n "$(OWNER)" || { echo "set your nick: make start OWNER=<nick>"; exit 1; }
	OWNER="$(OWNER)" NAME_PREFIX="$(NAME_PREFIX)" BOUNDARY_ARN="$(BOUNDARY_ARN)" PYTHON="$(PYTHON)" PLATFORM_VALUE="$(PLATFORM_VALUE)" scripts/start.sh

tfvars: ## write core/terraform.tfvars from OWNER and DATA_BUCKET; in the course account it adds the boundary and the platform trail itself [AWS]
	@test -n "$(OWNER)" -a -n "$(DATA_BUCKET)" || { echo "set OWNER and DATA_BUCKET first"; exit 1; }
	@B="$(BOUNDARY_ARN)"; T="$(PLATFORM_TRAIL_ARN)"; \
	  [ -n "$$B" ] || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  [ -z "$$B" ] || [ -n "$$T" ] || T=$$($(PLATFORM_VALUE) trail) || exit 1; \
	  { printf 'owner       = "%s"\ndata_bucket = "%s"\n' "$(OWNER)" "$(DATA_BUCKET)"; \
	  if [ -n "$$B" ]; then \
	    printf 'name_prefix              = "%s"\npermissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$(or $(NAME_PREFIX),tlc-$(OWNER))" "$$B"; \
	    [ -z "$$T" ] || printf 'platform_trail_arn       = "%s"\n' "$$T"; \
	    [ -z "$(PLATFORM_BUDGET_NAME)" ] || printf 'platform_budget_name     = "%s"\n' "$(PLATFORM_BUDGET_NAME)"; \
	  fi; } > core/terraform.tfvars
	cat core/terraform.tfvars

bootstrap: ## create the state bucket outside core and write core/backend.hcl [AWS]
	scripts/bootstrap.sh

init: ## terraform init with the S3 backend [AWS]
	$(TF) init -backend-config=backend.hcl

generate: ## generate the configuration of the imported Topic 1 resources [AWS]
	@test ! -f core/generated.tf || { echo "core/generated.tf exists: Terraform does not overwrite it. Delete it to generate again: rm core/generated.tf"; exit 1; }
	$(TF) plan -generate-config-out=generated.tf

plan: ## save a plan into core/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

build: ## build both image targets for linux/amd64, without provenance
	$(BUILD) --target lambda -t tlc-prep:lambda-$(VERSION) --load tlc-prep
	$(BUILD) --target processing -t tlc-prep:processing-$(VERSION) --load tlc-prep
	docker image ls tlc-prep

run-processing: ## run the processing image on the two Green taxi files in data/ (make start puts them there)
	docker run --rm --platform linux/amd64 -v "$(CURDIR)/data:/data" tlc-prep:processing-$(VERSION) \
	  --trips /data/green_tripdata_2024-12.parquet --zones /data/taxi_zone_lookup.csv --out /data/report.md \
	  | tee evidence/docker-run.log

push: ## push both images to ECR and save their digests [AWS]
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO_URL)))
	for t in lambda processing; do \
	  docker tag tlc-prep:$$t-$(VERSION) $(REPO_URL):$$t-$(VERSION) && docker push $(REPO_URL):$$t-$(VERSION) || exit 1; \
	done
	for t in lambda processing; do \
	  aws ecr start-image-scan --repository-name $(REPO) --image-id imageTag=$$t-$(VERSION) --query imageScanStatus.status --output text || true; \
	done
	$(MAKE) digests

digests: ## digest, size and manifest type of both images, and the scan results [AWS]
	aws ecr describe-images --repository-name $(REPO) \
	  --image-ids imageTag=lambda-$(VERSION) imageTag=processing-$(VERSION) \
	  --query 'imageDetails[].{tags:imageTags,digest:imageDigest,bytes:imageSizeInBytes,mediaType:imageManifestMediaType}' \
	  --output json | tee evidence/ecr-image.json
	for t in lambda processing; do \
	  aws ecr describe-image-scan-findings --repository-name $(REPO) --image-id imageTag=$$t-$(VERSION) \
	    --query '{tag:imageId.imageTag,status:imageScanStatus.status,findings:imageScanFindings.findingSeverityCounts}' --output json; \
	done | tee evidence/ecr-scan.json

kfp: ## compile the KFP pipeline with the processing image by digest [AWS: reads the digest]
	TLC_PREP_IMAGE=$(REPO_URL)@$$(aws ecr describe-images --repository-name $(REPO) \
	  --image-ids imageTag=processing-$(VERSION) --query 'imageDetails[0].imageDigest' --output text) \
	  $(PYTHON) kfp/pipeline.py

validate-policies: ## check every policy of core with IAM Access Analyzer [AWS]
	$(PYTHON) scripts/validate_policies.py

passrole-zip: ## the zip of the test function for the PassRole exercise
	cd passrole && zip -q -X ../evidence/passrole.zip handler.py
	ls -l evidence/passrole.zip

logs-insights: ## query the Topic 1 log group and save evidence/logs-insights.csv [AWS]
	$(PYTHON) scripts/logs_insights.py --group /$(PREFIX)/profile

evidence: ## trail, CUR export, cost tags and budget as JSON: yours, or the platform's in the course account [AWS]
	@TRAIL=$$($(TF) output -raw trail_arn 2>/dev/null); BUDGET=$$($(TF) output -raw budget_name 2>/dev/null); \
	CUR=$$($(TF) output -raw cur_export_arn 2>/dev/null); \
	aws cloudtrail describe-trails --trail-name-list "$$TRAIL" --output json > evidence/trail.json \
	  || echo "no trail: ask the teacher for platform_trail_arn" > evidence/trail.json; \
	aws cloudtrail get-trail-status --name "$$TRAIL" --output json > evidence/trail-status.json \
	  || echo "no trail status: see trail.json" > evidence/trail-status.json; \
	aws bcm-data-exports get-export --export-arn "$$CUR" --output json > evidence/cur-export.json \
	  || echo "no CUR 2.0 export to read: in the course account billing data belong to the platform" > evidence/cur-export.json; \
	aws ce list-cost-allocation-tags --status Active --tag-keys course component --output json > evidence/cost-tags.json \
	  || echo "cost allocation tags: refused (no billing access, or a member account); the course admins activate them" > evidence/cost-tags.json; \
	aws budgets describe-budget --account-id $(ACCOUNT) --budget-name "$$BUDGET" --output json > evidence/budget.json \
	  || echo "no budget to read: in the course account students have no access to budgets" > evidence/budget.json; \
	aws budgets describe-budget-actions-for-budget --account-id $(ACCOUNT) --budget-name "$$BUDGET" \
	  --output json > evidence/budget-actions.json || echo "no budget actions to read" > evidence/budget-actions.json
	ls -l evidence

mask: ## hide the account number, access keys, e-mails and IP addresses in the files you submit, then check [AWS: reads the account]
	@A=$(ACCOUNT); test -n "$$A" || { echo "no account: sign in first (aws login --profile <your sign-in profile, course-login by default>, then make aws-profile OWNER=<nick> in the repository root if the profile course is missing, export AWS_PROFILE=course)"; exit 1; }; \
	$(PYTHON) scripts/mask.py --account "$$A" evidence kfp README.md storage-compute.md

down: ## remove what the lab part created outside core, then prove it [AWS]
	-aws lambda delete-function --function-name $(PREFIX)-passrole-test
	NAME_PREFIX=$(PREFIX) scripts/leftovers.sh | tee evidence/leftovers.txt

leftovers: ## print what is left [AWS]
	NAME_PREFIX=$(PREFIX) scripts/leftovers.sh

test: ## offline, needs core/generated.tf (after make generate): format, validate, terraform test with mocks, KFP compile
	@test -f core/generated.tf || { echo "core/generated.tf is missing: make test runs after make generate (homework step 2), because the test mocks the resources that file describes"; exit 1; }
	terraform -chdir=core fmt terraform.tfvars >/dev/null 2>&1 || true
	terraform -chdir=core fmt -check -recursive
	terraform -chdir=core init -backend=false -input=false >/dev/null
	terraform -chdir=core validate
	terraform -chdir=core test
	KFP_OUT=$$(mktemp -d)/pipeline.yaml $(PYTHON) kfp/pipeline.py
