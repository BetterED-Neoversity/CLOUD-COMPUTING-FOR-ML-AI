# Topic 3 lab: S3 -> SQS -> Lambda validator, Athena, manifests. Run every target from this folder.
# Targets marked [AWS] call your account; the others work offline.
export AWS_REGION ?= us-east-1
VERSION ?= 0.2.0
MONTH   ?= 2024-12
PYTHON  ?= ../../.venv/bin/python
T02     := ../t02-iac-containers
CORE    := ../../homework/dz1-iac-containers/core
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
TF      := terraform -chdir=ingest
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
TLC     := https://d37ci6vzurychx.cloudfront.net/trip-data
OUT      = $(TF) output -json
BUCKET   = $(shell $(TF) output -raw data_bucket)
FUNCTION = $(shell $(OUT) validator | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['function_name'])")
QUEUE    = $(shell $(OUT) queue | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['url'])")
DLQ      = $(shell $(OUT) queue | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['dlq_url'])")
DLQ_ARN  = $(shell $(OUT) queue | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['dlq_arn'])")
TOPIC    = $(shell $(OUT) alerts | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['topic_arn'])")
# a TOPIC or OUT in the shell would be expanded and exported before `make init`: keep both inside make
unexport TOPIC OUT
REPO_URL = $(shell terraform -chdir=$(CORE) output -raw ecr_repository_url)
# the name prefix of core: its validator role is <prefix>-lambda-validator
CORE_PREFIX = $(shell terraform -chdir=$(CORE) output -json roles | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['lambda_validator'].rsplit('/', 1)[-1].removesuffix('-lambda-validator'))")

.PHONY: help preflight tfvars init image plan up subscription download upload backfill watch manifest \
        poison csv-copy curate report dataset-version logs-insights revise-month restore-checkpoint \
        clean-lab redrive leftovers down validate-local memory-check profile test

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## tools, who you are, the Lambda concurrency of the account, core outputs [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}} ({{.Server.Arch}})'
	@aws --version
	@aws sts get-caller-identity --query Arn --output text
	aws lambda get-account-settings --query '{ConcurrentExecutions:AccountLimit.ConcurrentExecutions,UnreservedConcurrentExecutions:AccountLimit.UnreservedConcurrentExecutions}' --output table
	terraform -chdir=$(CORE) output -json buckets
	$(PYTHON) scripts/preflight.py

tfvars: ## write ingest/terraform.tfvars from OWNER, ALERT_EMAIL and the backend of core; in the course account it adds the prefix of core and the platform's boundary itself [AWS]
	@test -n "$(OWNER)" -a -n "$(ALERT_EMAIL)" || { echo "set OWNER (your nick) and ALERT_EMAIL (the alarm letter goes there) first"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@B="$(BOUNDARY_ARN)"; [ -n "$$B" ] || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  { printf 'owner        = "%s"\nstate_bucket = "%s"\nalert_email  = "%s"\n' "$(OWNER)" \
	    "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)" "$(ALERT_EMAIL)"; \
	  if [ -n "$$B" ]; then \
	    printf 'name_prefix              = "%s"\npermissions_boundary_arn = "%s"\nmanage_account_level     = false\n' \
	      "$(or $(NAME_PREFIX),$(CORE_PREFIX))" "$$B"; \
	  fi; } > ingest/terraform.tfvars
	@terraform fmt ingest/terraform.tfvars >/dev/null
	cat ingest/terraform.tfvars

init: ## backend.hcl with the key ingest/terraform.tfstate, then terraform init [AWS]
	sed 's|^key *=.*|key    = "ingest/terraform.tfstate"|' $(CORE)/backend.hcl > ingest/backend.hcl
	cat ingest/backend.hcl
	$(TF) init -backend-config=backend.hcl

image: ## build the lambda target with the validator, push it, write ingest/image.auto.tfvars; a rebuild needs a new VERSION (tags are immutable) [AWS]
	$(BUILD) --target lambda -t tlc-prep:lambda-$(VERSION) --load $(T02)/tlc-prep
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO_URL)))
	docker tag tlc-prep:lambda-$(VERSION) $(REPO_URL):lambda-$(VERSION)
	docker push $(REPO_URL):lambda-$(VERSION)
	mkdir -p evidence
	aws ecr describe-images --repository-name $(notdir $(REPO_URL)) --image-ids imageTag=lambda-$(VERSION) \
	  --query 'imageDetails[0].{digest:imageDigest,mediaType:imageManifestMediaType,bytes:imageSizeInBytes}' --output json \
	  | tee evidence/ecr-image.json
	printf 'lambda_image_uri = "%s@%s"\n' "$(REPO_URL)" \
	  "$$(aws ecr describe-images --repository-name $(notdir $(REPO_URL)) --image-ids imageTag=lambda-$(VERSION) --query 'imageDetails[0].imageDigest' --output text)" \
	  > ingest/image.auto.tfvars
	cat ingest/image.auto.tfvars

plan: ## save a plan into ingest/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

subscription: ## is the e-mail subscription of the alarm confirmed? [AWS]
	aws sns list-subscriptions-by-topic --topic-arn $(TOPIC) --query 'Subscriptions[].{endpoint:Endpoint,arn:SubscriptionArn}' --output table

download: ## download one month of Green taxi and the zone table into data/ (MONTH=yyyy-mm)
	mkdir -p data
	curl -sSfL -o data/green_tripdata_$(MONTH).parquet $(TLC)/green_tripdata_$(MONTH).parquet
	test -f data/taxi_zone_lookup.csv || curl -sSfL -o data/taxi_zone_lookup.csv https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv
	ls -l data/green_tripdata_$(MONTH).parquet data/taxi_zone_lookup.csv

profile: ## the Topic 1 profile of data/green_tripdata_$(MONTH).parquet into evidence/, no AWS
	mkdir -p evidence
	PYTHONPATH=$(T02)/tlc-prep/src $(PYTHON) -m tlc_prep.profile --trips data/green_tripdata_$(MONTH).parquet \
	  --zones data/taxi_zone_lookup.csv --out evidence/profile-$(MONTH).md

upload: ## upload data/green_tripdata_$(MONTH).parquet into raw/: the event starts the pipeline [AWS]
	aws s3 cp data/green_tripdata_$(MONTH).parquet s3://$(BUCKET)/raw/green_tripdata_$(MONTH).parquet

backfill: ## a new version of an object that was in raw/ before the notification (copy onto itself) [AWS]
	aws s3 cp s3://$(BUCKET)/raw/green_tripdata_$(MONTH).parquet s3://$(BUCKET)/raw/green_tripdata_$(MONTH).parquet \
	  --metadata backfill=$$(date -u +%Y%m%dT%H%M%SZ) --metadata-directive REPLACE

watch: ## messages in the queue and the DLQ, the alarm, the last log records [AWS]
	@for q in $(QUEUE) $(DLQ); do \
	  echo "$${q##*/}: $$(aws sqs get-queue-attributes --queue-url $$q --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible --query 'Attributes' --output json | tr -d '\n ')"; \
	done
	@aws cloudwatch describe-alarms --alarm-names $$($(OUT) alerts | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['alarm_name'])") \
	  --query 'MetricAlarms[0].{alarm:AlarmName,state:StateValue,since:StateUpdatedTimestamp}' --output table
	aws logs tail /aws/lambda/$(FUNCTION) --since 2h --format short --filter-pattern '{ $$.decision = * }' | tail -30

manifest: ## the monthly manifest of MONTH and head-object of the file it names: VersionId and SHA-256 must match [AWS]
	mkdir -p evidence
	aws s3 cp s3://$(BUCKET)/validated/manifests/green/$(MONTH).json evidence/manifest-$(MONTH).json --quiet
	cat evidence/manifest-$(MONTH).json
	aws s3api head-object --bucket $(BUCKET) --checksum-mode ENABLED \
	  --key $$($(PYTHON) -c "import json; print(json.load(open('evidence/manifest-$(MONTH).json'))['key'])") \
	  --query '{VersionId:VersionId,ChecksumSHA256:ChecksumSHA256,ContentLength:ContentLength}' --output json \
	  | tee evidence/head-object-$(MONTH).json

poison: ## upload a truncated copy of December into raw/poison/: 5 receives, then the DLQ [AWS]
	mkdir -p data/poison
	head -c 100000 data/green_tripdata_2024-12.parquet > data/poison/green_tripdata_2024-12.parquet
	aws s3 cp data/poison/green_tripdata_2024-12.parquet s3://$(BUCKET)/raw/poison/green_tripdata_2024-12.parquet

csv-copy: ## CSV copy of October-December for the report, into reports/csv/green/ [AWS]
	$(PYTHON) scripts/lake.py csv-copy

curate: ## CTAS validated -> curated/green/<version>/ (sql/ctas_curated.sql); MONTHS="2025-01" DATASET_VERSION=<id> for another version [AWS]
	$(PYTHON) scripts/lake.py curate $(if $(MONTHS),--months $(MONTHS)) $(if $(DATASET_VERSION),--version $(DATASET_VERSION))

report: ## scanned bytes and $ of one question over CSV, curated, curated with a partition filter; DuckDB [AWS]
	$(PYTHON) scripts/lake.py report

dataset-version: ## the dataset manifest from the monthly ones, the CTAS and the statistics; MONTHS="2025-01" DATASET_VERSION=<id> for another version [AWS]
	$(PYTHON) scripts/lake.py dataset-version $(if $(MONTHS),--months $(MONTHS)) $(if $(DATASET_VERSION),--version $(DATASET_VERSION))

logs-insights: ## reasons of the decisions and GB-seconds of the validator, evidence/logs-insights.csv [AWS]
	$(PYTHON) scripts/logs_insights.py

revise-month: ## rewrite MONTH on purpose (If-Match): a new manifest version and a new event [AWS]
	mkdir -p evidence
	aws lambda invoke --function-name $(FUNCTION) --cli-binary-format raw-in-base64-out \
	  --payload '{"action": "revise", "key": "raw/green_tripdata_$(MONTH).parquet"}' evidence/revise-$(MONTH).json
	cat evidence/revise-$(MONTH).json

restore-checkpoint: ## the reference validated/ and manifests of October-December without the Lambda [AWS]
	$(PYTHON) scripts/checkpoint.py

clean-lab: ## remove the poison file, empty the DLQ, then print the leftovers (waits up to 70 s for the purge) [AWS]
	aws s3 rm s3://$(BUCKET)/raw/poison/ --recursive
	aws sqs purge-queue --queue-url $(DLQ)
	$(PYTHON) scripts/leftovers.py --wait 70 | tee evidence/leftovers.txt

redrive: ## move the messages of the DLQ back to the queue once their cause is fixed, then show the move task [AWS]
	aws sqs start-message-move-task --source-arn $(DLQ_ARN)
	sleep 5
	aws sqs list-message-move-tasks --source-arn $(DLQ_ARN) --max-results 1 \
	  --query 'Results[0].{status:Status,moved:ApproximateNumberOfMessagesMoved,to_move:ApproximateNumberOfMessagesToMove}' --output table

leftovers: ## what the lab left besides the stack ingest [AWS]
	$(PYTHON) scripts/leftovers.py

down: ## destroy the stack ingest: ONLY at the end of the final project (CONFIRM=yes) [AWS]
	@test "$(CONFIRM)" = "yes" || { echo "ingest lives until the end of the final project: Topics 4-10 use it. make down CONFIRM=yes"; exit 1; }
	$(TF) destroy

validate-local: ## run the validator on data/green_tripdata_$(MONTH).parquet into a fresh out/, no AWS
	rm -rf out
	PYTHONPATH=$(T02)/tlc-prep/src $(PYTHON) -m tlc_prep.validator --file data/green_tripdata_$(MONTH).parquet --out out

memory-check: ## will the file fit into the function memory (pandas memory_usage, ×3)?
	$(PYTHON) scripts/memory_check.py data/green_tripdata_$(MONTH).parquet

test: ## offline: rules tests, terraform fmt, validate, test with mocks
	PYTHONPATH=$(T02)/tlc-prep/src $(PYTHON) -m unittest discover -s tests -v
	terraform -chdir=ingest fmt -check -recursive
	terraform -chdir=ingest init -backend=false -input=false >/dev/null
	terraform -chdir=ingest validate
	terraform -chdir=ingest test
