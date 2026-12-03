# Homework 2: features, Spot training and evaluation in SageMaker AI, stack train.
# Run every target from this folder. Targets marked [AWS] call your account; the others are local.
# Needs from homework 1 only the stack core (../dz1-iac-containers/core); `make start` prepares the rest.
export AWS_REGION ?= us-east-1
VERSION ?= 0.2.0
# the one source of the image tag: make image pushes it, the launchers read it
export TLC_IMAGE_TAG := processing-$(VERSION)
PYTHON  ?= ../../.venv/bin/python
IMAGE   := tlc-prep:processing-$(VERSION)
TF      := terraform -chdir=train
TLC     := https://d37ci6vzurychx.cloudfront.net
DATA    := $(CURDIR)/data
RUN     ?= run1
CORE    := ../dz1-iac-containers/core
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
INGEST  := ingest
TFI     := terraform -chdir=$(INGEST)
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
DOCKER  := docker run --rm --platform linux/amd64 --entrypoint python3 -v "$(CURDIR)/jobs:/opt/ml/code:ro"

.PHONY: help preflight start init plan up env image ingest-image ingest-plan ingest-up download upload backfill manifest curate \
        dataset-version restore-checkpoint local-data local-curated local-features local-train local-interrupt local-evaluate test zones \
        ingest-hw2-start ingest-hw2 features train interrupt evaluate report evidence poison clean-poison idempotency ddp down down-ingest \
        leftovers zip

help:
	@grep -E '^[a-z0-9-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## versions, who you are, quotas of the three job types [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}}'
	@$(PYTHON) -c "import sys; from importlib.metadata import version; print('sagemaker', version('sagemaker'), '| python', sys.version.split()[0])"
	@aws sts get-caller-identity --query Arn --output text
	@for q in "ml.m5.large for spot training job usage" "ml.t3.large for processing job usage" "ml.t3.medium for processing job usage"; do \
	  aws service-quotas list-service-quotas --service-code sagemaker \
	    --query "Quotas[?QuotaName=='$$q'].[QuotaName,Value]" --output text; done

start: ## the lake state this homework starts from: ingest stack, raw and validated Oct-Dec 2024, curated dataset, Jan 2025 in raw/; safe to repeat [AWS]
	@test -n "$(OWNER)" || { echo "start: set your nick: make start OWNER=<nick> ALERT_EMAIL=<e-mail you read>"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "start: $(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../dz1-iac-containers)"; exit 1; }
	$(PYTHON) scripts/start.py --owner "$(OWNER)" --core $(CORE) --platform-value $(PLATFORM_VALUE) \
	  $(if $(ALERT_EMAIL),--alert-email "$(ALERT_EMAIL)") $(if $(NAME_PREFIX),--name-prefix "$(NAME_PREFIX)") $(if $(BOUNDARY_ARN),--boundary-arn "$(BOUNDARY_ARN)")

init: ## backend.hcl and terraform.tfvars for the stack train from core of homework 1, then terraform init [AWS]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick), e.g. make init OWNER=student"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../dz1-iac-containers)"; exit 1; }
	sed 's#key *=.*#key = "train/terraform.tfstate"#' $(CORE)/backend.hcl > train/backend.hcl
	printf 'owner        = "%s"\nstate_bucket = "%s"\nname_prefix  = "%s"\n' "$(OWNER)" \
	  "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' train/backend.hcl)" "$${TLC_NAME_PREFIX:-tlc}" > train/terraform.tfvars
	cat train/backend.hcl train/terraform.tfvars
	$(TF) init -backend-config=backend.hcl

plan: ## save a plan of the stack train into train/tfplan and print it [AWS]
	$(TF) plan -out=tfplan | tee evidence/terraform-plan-train.txt

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

env: ## print the buckets and the role from the stack outputs
	@$(TF) output -json | $(PYTHON) -c "import json,sys; o=json.load(sys.stdin); [print(f'export {k.upper()}={o[k][\"value\"]}') for k in ('data_bucket','models_bucket','job_role_arn')]"

image: ## build tlc-prep:processing with the ML libraries, push it to ECR, print the digest [AWS]
	$(BUILD) --target processing -t $(IMAGE) --load tlc-prep
	$(eval REPO := $(shell $(TF) output -raw ecr_repository_url))
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO)))
	docker tag $(IMAGE) $(REPO):processing-$(VERSION) && docker push $(REPO):processing-$(VERSION)
	aws ecr describe-images --repository-name $(notdir $(REPO)) --image-ids imageTag=processing-$(VERSION) \
	  --query 'imageDetails[0].{digest:imageDigest,bytes:imageSizeInBytes}' --output json | tee evidence/ecr-image.json

ingest-image: ## build and push the Lambda image lambda-<LAMBDA_VERSION> of the validator, write ingest/image.auto.tfvars; a rebuild needs a new version (tags are immutable) [AWS]
	@test -n "$(LAMBDA_VERSION)" || { echo "set LAMBDA_VERSION, e.g. make ingest-image LAMBDA_VERSION=0.2.1"; exit 1; }
	$(PYTHON) scripts/start.py image --core $(CORE) --tag lambda-$(LAMBDA_VERSION)

ingest-plan: ## save a plan of the stack ingest into ingest/tfplan and print it [AWS]
	mkdir -p evidence
	$(TFI) plan -out=tfplan | tee evidence/terraform-plan-ingest.txt

ingest-up: ## apply the saved plan of the stack ingest [AWS]
	$(TFI) apply tfplan

download: ## one month of Green taxi into data/raw/ (MONTH=yyyy-mm)
	@test -n "$(MONTH)" || { echo "set MONTH=yyyy-mm"; exit 1; }
	mkdir -p data/raw
	curl -sSfL -o data/raw/green_tripdata_$(MONTH).parquet $(TLC)/trip-data/green_tripdata_$(MONTH).parquet
	ls -l data/raw/green_tripdata_$(MONTH).parquet

upload: ## data/raw/green_tripdata_<MONTH>.parquet into raw/ of the data bucket: the event starts the pipeline (MONTH=yyyy-mm) [AWS]
	@test -n "$(MONTH)" || { echo "set MONTH=yyyy-mm"; exit 1; }
	aws s3 cp data/raw/green_tripdata_$(MONTH).parquet s3://$$($(TFI) output -raw data_bucket)/raw/green_tripdata_$(MONTH).parquet

backfill: ## a new version of an object that was in raw/ before the notification (copy onto itself), MONTH=yyyy-mm [AWS]
	@test -n "$(MONTH)" || { echo "set MONTH=yyyy-mm"; exit 1; }
	B=$$($(TFI) output -raw data_bucket); aws s3 cp s3://$$B/raw/green_tripdata_$(MONTH).parquet s3://$$B/raw/green_tripdata_$(MONTH).parquet \
	  --metadata backfill=$$(date -u +%Y%m%dT%H%M%SZ) --metadata-directive REPLACE

manifest: ## the monthly manifest of MONTH and head-object of the file it names: VersionId and SHA-256 must match [AWS]
	@test -n "$(MONTH)" || { echo "set MONTH=yyyy-mm"; exit 1; }
	mkdir -p evidence
	B=$$($(TFI) output -raw data_bucket); aws s3 cp s3://$$B/validated/manifests/green/$(MONTH).json evidence/manifest-$(MONTH).json --quiet; \
	cat evidence/manifest-$(MONTH).json; \
	aws s3api head-object --bucket $$B --checksum-mode ENABLED \
	  --key $$($(PYTHON) -c "import json; print(json.load(open('evidence/manifest-$(MONTH).json'))['key'])") \
	  --query '{VersionId:VersionId,ChecksumSHA256:ChecksumSHA256,ContentLength:ContentLength}' --output json \
	  | tee evidence/head-object-$(MONTH).json

curate: ## CTAS validated -> curated/green/<version>/ (sql/ctas_curated.sql); MONTHS="2025-01" DATASET_VERSION=<id> for another version [AWS]
	$(PYTHON) scripts/lake.py curate $(if $(MONTHS),--months $(MONTHS)) $(if $(DATASET_VERSION),--version $(DATASET_VERSION))

dataset-version: ## the dataset manifest from the monthly ones, the CTAS and the statistics; MONTHS="2025-01" DATASET_VERSION=<id> [AWS]
	$(PYTHON) scripts/lake.py dataset-version $(if $(MONTHS),--months $(MONTHS)) $(if $(DATASET_VERSION),--version $(DATASET_VERSION))

restore-checkpoint: ## validate raw/ of MONTHS="2024-10 2024-11 2024-12" with the validator on your laptop, without the Lambda [AWS]
	$(PYTHON) scripts/checkpoint.py $(if $(MONTHS),--months $(MONTHS))

local-data: ## download Green taxi October 2024 - January 2025 and the zone lookup into data/raw/
	mkdir -p data/raw
	for m in 2024-10 2024-11 2024-12 2025-01; do \
	  curl -sSfL -o data/raw/green_tripdata_$$m.parquet $(TLC)/trip-data/green_tripdata_$$m.parquet || exit 1; done
	curl -sSfL -o data/raw/taxi_zone_lookup.csv $(TLC)/misc/taxi_zone_lookup.csv
	ls -l data/raw

local-curated: ## a local stand-in for the Topic 3 checkpoint: curated/ and dataset manifests in data/processing/input/
	$(PYTHON) scripts/local_curated.py --raw data/raw --out data/processing/input

local-features: ## the features job in the image, with the paths of SageMaker Processing
	rm -rf data/processing/output && mkdir -p data/processing/output
	$(DOCKER) -v "$(DATA)/processing/input:/opt/ml/processing/input:ro" -v "$(DATA)/processing/output:/opt/ml/processing/output" \
	  $(IMAGE) /opt/ml/code/features.py --features-version f-local | tee evidence/local-features.log

local-train: ## the training script in the image, with the paths of SageMaker Training; RUN=run1|run2
	rm -rf data/model && mkdir -p data/model data/checkpoints/$(RUN)
	$(DOCKER) -v "$(DATA)/processing/output/features/train:/opt/ml/input/data/train:ro" \
	  -v "$(DATA)/processing/output/features/valid:/opt/ml/input/data/valid:ro" \
	  -v "$(DATA)/checkpoints/$(RUN):/opt/ml/checkpoints" -v "$(DATA)/model:/opt/ml/model" \
	  $(IMAGE) /opt/ml/code/train.py $$($(PYTHON) -c "import yaml; r=yaml.safe_load(open('config/course.yaml'))['runs']['$(RUN)']; print(' '.join(f'--{k} {v}' for k,v in r.items()))") \
	  | tee evidence/local-train-$(RUN).log
	tar -czf data/model-$(RUN).tar.gz -C data/model .

local-interrupt: ## stop the training container after its first checkpoint (SIGTERM), start it again: it resumes
	rm -rf data/checkpoints/interrupt data/model && mkdir -p data/checkpoints/interrupt data/model
	$(DOCKER) -d --name tlc-interrupt -v "$(DATA)/processing/output/features/train:/opt/ml/input/data/train:ro" \
	  -v "$(DATA)/processing/output/features/valid:/opt/ml/input/data/valid:ro" \
	  -v "$(DATA)/checkpoints/interrupt:/opt/ml/checkpoints" -v "$(DATA)/model:/opt/ml/model" \
	  $(IMAGE) /opt/ml/code/train.py --max-iter 150 --step-iterations 50 --step-pause-seconds 30
	until [ -f data/checkpoints/interrupt/state.json ]; do sleep 2; done; docker stop tlc-interrupt
	$(DOCKER) -v "$(DATA)/processing/output/features/train:/opt/ml/input/data/train:ro" \
	  -v "$(DATA)/processing/output/features/valid:/opt/ml/input/data/valid:ro" \
	  -v "$(DATA)/checkpoints/interrupt:/opt/ml/checkpoints" -v "$(DATA)/model:/opt/ml/model" \
	  $(IMAGE) /opt/ml/code/train.py --max-iter 150 --step-iterations 50 | tee evidence/local-resume.log

local-evaluate: ## the evaluation job in the image; PREVIOUS=run1 adds the comparison with that local run
	rm -rf data/evaluation && mkdir -p data/evaluation/input/model data/evaluation/out
	cp data/model-$(RUN).tar.gz data/evaluation/input/model/model.tar.gz
	if [ -n "$(PREVIOUS)" ]; then mkdir -p data/evaluation/input/previous && cp data/model-$(PREVIOUS).tar.gz data/evaluation/input/previous/model.tar.gz; fi
	$(DOCKER) -v "$(DATA)/processing/output/features:/opt/ml/processing/input/features:ro" \
	  -v "$(DATA)/evaluation/input/model:/opt/ml/processing/input/model:ro" \
	  $(if $(PREVIOUS),-v "$(DATA)/evaluation/input/previous:/opt/ml/processing/input/previous:ro") \
	  -v "$(DATA)/evaluation/out:/opt/ml/processing/output/evaluation" \
	  $(IMAGE) /opt/ml/code/evaluate.py --train-cost-usd 0 | tee evidence/local-evaluate-$(RUN).log

test: ## offline: pytest of the jobs, terraform fmt/validate/test of the stack train
	$(PYTHON) -m pytest -q tests
	terraform -chdir=train fmt -check -recursive
	terraform -chdir=train init -backend=false -input=false >/dev/null
	terraform -chdir=train validate
	terraform -chdir=train test

ingest-hw2-start: ## put the ingest files with settings removed into ingest/; LEVEL=lighter (mandatory level: 2) or basic (additional level*: 5)
	@test -n "$(LEVEL)" || { echo "set LEVEL=lighter (mandatory level) or LEVEL=basic (additional level*)"; exit 1; }
	@test -f ingest-hw2/$(LEVEL)/queue.tf || { echo "LEVEL is lighter or basic"; exit 1; }
	@mkdir -p evidence/ingest-before-hw2
	@for f in queue.tf lambda.tf; do test -e evidence/ingest-before-hw2/$$f || cp $(INGEST)/$$f evidence/ingest-before-hw2/$$f; done
	cp ingest-hw2/$(LEVEL)/queue.tf ingest-hw2/$(LEVEL)/lambda.tf $(INGEST)/
	@echo "now write the TODO blocks in $(INGEST)/queue.tf and $(INGEST)/lambda.tf, then: make ingest-hw2"
	@echo "the files as they were before this step are in evidence/ingest-before-hw2/ (copy them back to begin the step again)"

ingest-hw2: ## the five settings: the offline test of the stack ingest, then a plan of the live stack (expect no changes) [AWS]
	$(TFI) fmt -check
	$(TFI) validate
	mkdir -p evidence
	$(TFI) test -no-color | tee evidence/ingest-hw2-test.txt
	$(TFI) plan -no-color | tee evidence/terraform-plan-ingest.txt

features: ## the features job in SageMaker Processing; MANIFESTS="<key> <key>" [AWS]
	@test -n "$(MANIFESTS)" || { echo 'set MANIFESTS="curated/manifests/green/<version>.json ..."'; exit 1; }
	$(PYTHON) -m launch.features $(foreach m,$(MANIFESTS),--manifest $(m))

train: ## a Spot training job; RUN=run1|run2, MODE=File|FastFile [AWS]
	$(PYTHON) -m launch.train --run $(RUN) --input-mode $(or $(MODE),File)

interrupt: ## stop a Spot job after the first checkpoint and resume it in a new job [AWS]
	$(PYTHON) -m launch.interrupt

evaluate: ## the evaluation job; RUN_DIR=<run folder> of the candidate, PREVIOUS=<run folder> [AWS]
	$(PYTHON) -m launch.evaluate $(if $(RUN_DIR),--run $(RUN_DIR)) $(if $(PREVIOUS),--previous $(PREVIOUS))

report: ## cost.md and describe-*.json for every job [AWS]
	$(PYTHON) -m launch.report

evidence: ## list-tags, two Logs Insights exports, CPU/memory of the training job, CloudTrail [AWS]
	$(PYTHON) -m launch.evidence

zones: ## put the TLC zone lookup into raw/ of the bucket data if it is not there; the features job reads it [AWS]
	@B=$$($(TF) output -raw data_bucket); aws s3api head-object --bucket $$B --key raw/taxi_zone_lookup.csv >/dev/null 2>&1 \
	  && echo "s3://$$B/raw/taxi_zone_lookup.csv is there" \
	  || { test -f data/raw/taxi_zone_lookup.csv || curl -sSfL --create-dirs -o data/raw/taxi_zone_lookup.csv $(TLC)/misc/taxi_zone_lookup.csv; \
	       aws s3 cp data/raw/taxi_zone_lookup.csv s3://$$B/raw/taxi_zone_lookup.csv; }

idempotency: ## after make up: the same raw file twice gives one object, one manifest, «duplicate» in the log [AWS]
	DATA_BUCKET=$$($(TF) output -raw data_bucket) scripts/idempotency.sh

ddp: ## task *: Torchrun on NODES=1 or NODES=2 Spot ml.m5.large [AWS]
	$(PYTHON) -m launch.ddp --nodes $(NODES)

down: ## destroy the stack train and prove nothing is left (core and ingest stay) [AWS]
	$(TF) destroy -auto-approve
	scripts/leftovers.sh | tee evidence/leftovers.txt

down-ingest: ## destroy the stack ingest: ONLY after the final project (CONFIRM=yes); the lake data in the bucket stays [AWS]
	@test "$(CONFIRM)" = "yes" || { echo "ingest stays until the end of the final project: later topics use it. make down-ingest CONFIRM=yes"; exit 1; }
	$(TFI) destroy

poison: ## (additional level) a truncated copy of December into raw/poison/: 5 receives, then the DLQ and the DLQ > 0 alarm e-mail [AWS]
	@test -f data/raw/green_tripdata_2024-12.parquet || $(MAKE) --no-print-directory download MONTH=2024-12
	mkdir -p data/poison
	head -c 100000 data/raw/green_tripdata_2024-12.parquet > data/poison/green_tripdata_2024-12.parquet
	aws s3 cp data/poison/green_tripdata_2024-12.parquet s3://$$($(TFI) output -raw data_bucket)/raw/poison/green_tripdata_2024-12.parquet

clean-poison: ## remove the poison file and empty the DLQ [AWS]
	aws s3 rm s3://$$($(TFI) output -raw data_bucket)/raw/poison/ --recursive
	aws sqs purge-queue --queue-url $$($(TFI) output -json queue | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['dlq_url'])")

leftovers: ## print what is left [AWS]
	scripts/leftovers.sh

zip: ## hw2-evidence.zip from a copy with your account number replaced by 111122223333 (the originals stay) [AWS: reads the account]
	@rm -f hw2-evidence.zip; \
	A=$$(aws sts get-caller-identity --query Account --output text); test -n "$$A" || { echo "no account: sign in first (aws login --profile <your sign-in profile, course-login by default>, then make aws-profile OWNER=<nick> in the repository root if the profile course is missing, export AWS_PROFILE=course)"; exit 1; }; \
	rm -rf build/hw2 && mkdir -p build/hw2 && cp -R evidence adr checks tests README.md build/hw2/ && cp cost.md cost-notes.md build/hw2/ 2>/dev/null; \
	find build/hw2 -type f ! -name '*.png' ! -name '*.parquet' -exec perl -pi -e "s/\\b$$A\\b/111122223333/g" {} +; \
	if grep -rIlE '(^|[^0-9])[0-9]{12}([^0-9]|$$)' build/hw2 | xargs grep -hoE '(^|[^0-9A-Za-z.])[0-9]{12}([^0-9A-Za-z.]|$$)' 2>/dev/null | grep -v 111122223333 | grep -q .; then \
	  echo "a 12-digit number other than 111122223333 is left in build/hw2"; exit 1; fi
	cd build/hw2 && rm -f ../../hw2-evidence.zip && zip -qr ../../hw2-evidence.zip . -x '*.pyc' -x '*__pycache__*'
	@echo "hw2-evidence.zip: only 111122223333 left"; ls -l hw2-evidence.zip
