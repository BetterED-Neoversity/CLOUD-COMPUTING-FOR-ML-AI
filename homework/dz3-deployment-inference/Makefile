# Homework 3: from the registry to a service. Run every target from this folder.
# Targets marked [AWS] call your account; the others work offline.
export AWS_REGION ?= us-east-1
export AWS_PAGER :=
VERSION  ?= 0.2.6
PYTHON   ?= ../../.venv/bin/python
CORE     := ../dz1-iac-containers/core
HW1      := ../dz1-iac-containers
HW2      := ../dz2-sagemaker-training
ETA_VERSION ?= 0.2.0
BASE     := tlc-prep:processing-$(ETA_VERSION)
ETA      := tlc-prep:eta-$(ETA_VERSION)
REG      := terraform -chdir=registry
TLC      := https://d37ci6vzurychx.cloudfront.net
LIST_VERSIONS = aws sagemaker list-model-packages --model-package-group-name $(GROUP) \
  --query 'ModelPackageSummaryList[].[ModelPackageVersion,ModelApprovalStatus]' --output text
ACCOUNT   = $(shell aws sts get-caller-identity --query Account --output text)
# make start only reads the stacks of the earlier homeworks; CHAIN=1 lets it run `make -C ../dz2-sagemaker-training start` itself
export AWS_RETRY_MODE ?= adaptive
export AWS_MAX_ATTEMPTS ?= 10
TF       := terraform -chdir=serve
MODELS_BUCKET = terraform -chdir=$(CORE) output -json buckets | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['models'])"
BUILD    := docker buildx build --platform linux/amd64 --provenance=false
OUT       = $(TF) output -json
OUTPUT    = $(OUT) $(1) | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['$(2)'])"
REPO_URL  = $(shell terraform -chdir=$(CORE) output -raw ecr_repository_url)
# The nick and the prefix come from serve/terraform.tfvars (written by make tfvars) or, before it exists,
# from the core of homework 1, so every target and every new terminal names and tags resources the same
# way; a variable you export wins.
TFVARS   := serve/terraform.tfvars
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
export TLC_OWNER       ?= $(shell sed -n 's/^owner *= *"\(.*\)"/\1/p' $(TFVARS) $(CORE)/terraform.tfvars 2>/dev/null | head -1)
export TLC_NAME_PREFIX ?= $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' $(TFVARS) $(CORE)/terraform.tfvars 2>/dev/null | head -1),tlc)
PREFIX   ?= $(or $(TLC_NAME_PREFIX),tlc)
BOUNDARY ?= $(TLC_BOUNDARY_ARN)
VARIANT  ?= AllTraffic
ENDPOINT ?= $(PREFIX)-eta
GROUP    ?= $(PREFIX)-eta
# make restore-checkpoint swaps in scripts/checkpoint_deploy.py (the given code of ready/)
DEPLOY_SCRIPT ?= deploy/deploy.py
OWNER    ?= $(TLC_OWNER)
NEED_ARNS = @test -n "$(CURRENT)" -a -n "$(CANDIDATE)" || { echo "set CURRENT and CANDIDATE to the ARNs of the two versions (make versions lists them)"; exit 1; }
DAY      ?= 2025-01-25
STEPS    ?= 1,2,4,6,8,10,12
DURATION ?= 30

.PHONY: help start start-gates registry-up eta-image versions approve mask local-data preflight tfvars init image plan up env replay-data replay-upload deploy url-check replay-on replay-off replay-resume \
        replay-schedule fetch compare-offline lambda-settings loadtest \
        loadtest-url analyze metrics logs trail tags sample cost leftovers \
        down test zip restore-checkpoint

help:
	@grep -E '^[a-z0-9-]+:.*## ' Makefile | sed 's/:.*## /\t/'

start: ## everything homework 3 needs from the earlier work, idempotent: stack registry, the ETA image, two versions (1 Approved, 1 PendingManualApproval), TLC files, replay data; CHAIN=1 also runs homework 2's start [AWS]
	@$(MAKE) --no-print-directory start-gates
	$(MAKE) registry-up
	$(MAKE) eta-image
	$(PYTHON) -m steps.start versions
	$(MAKE) local-data replay-data
	@mkdir -p evidence; $(LIST_VERSIONS) | tee evidence/start.txt
	@echo "Ready: the group has 1 Approved and at least 1 other live version. Next: step 1 of homework.md."

start-gates:
	@for t in terraform aws; do command -v $$t >/dev/null || { echo "$$t is not installed"; exit 1; }; done
	@aws sts get-caller-identity --query Arn --output text >/dev/null || { echo "no AWS session: sign in first (see README.md)"; exit 1; }
	@test -n "$(OWNER)" || { echo "no owner: homework 1 (make up in $(HW1)) writes core/terraform.tfvars; or pass OWNER=<nick>"; exit 1; }
	@test -f $(CORE)/backend.hcl && terraform -chdir=$(CORE) output -json roles >/dev/null 2>&1 \
	  || { echo "the core stack of homework 1 is not up: finish make up in $(HW1) first"; exit 1; }
	@B=$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl); \
	have() { aws s3api head-object --bucket "$$B" --key ingest/terraform.tfstate >/dev/null 2>&1; }; \
	have || { echo "the ingest stack (homework 2) does not exist yet: make -C $(HW2) start OWNER=$(OWNER) ALERT_EMAIL=<e-mail you read>"; \
	  test "$(CHAIN)" = 1 || exit 1; "$$MAKE" -C $(HW2) start OWNER="$(OWNER)" ALERT_EMAIL="$(ALERT_EMAIL)" && have; } \
	  || { echo "the ingest stack is still missing after homework 2's start"; exit 1; }

registry-up:
	@test -n "$(OWNER)" || { echo "set OWNER=<nick>"; exit 1; }
	@if [ ! -f registry/terraform.tfvars ]; then \
	  sed 's#key *=.*#key    = "registry/terraform.tfstate"#' $(CORE)/backend.hcl > registry/backend.hcl; \
	  B=$$(test -n "$(BOUNDARY)" && echo "$(BOUNDARY)" || $(PLATFORM_VALUE) boundary) || exit 1; \
	  A=$$(aws sagemaker list-mlflow-apps --query "Summaries[?Name=='tlc-platform-mlflow'].Arn | [0]" --output text); \
	  { printf 'owner        = "%s"\nstate_bucket = "%s"\nname_prefix  = "%s"\n' "$(OWNER)" \
	      "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' registry/backend.hcl)" "$(PREFIX)"; \
	    if [ -n "$$B" ]; then printf 'permissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$$B"; fi; \
	    if [ -n "$$A" ] && [ "$$A" != None ]; then printf 'mlflow_app_arn           = "%s"\n' "$$A"; fi; } > registry/terraform.tfvars; \
	  $(REG) fmt terraform.tfvars > /dev/null; \
	fi
	$(REG) init -backend-config=backend.hcl -input=false >/dev/null
	$(REG) plan -input=false -out=tfplan >/dev/null
	$(REG) show -json tfplan > registry/plan.json
	$(PYTHON) -m steps.start guard-plan registry/plan.json
	$(REG) apply -input=false tfplan

eta-image:
	@R=$$($(REG) output -raw ecr_repository_url); N=$${R##*/}; \
	if aws ecr describe-images --repository-name $$N --image-ids imageTag=eta-$(ETA_VERSION) >/dev/null 2>&1; then \
	  echo "image eta-$(ETA_VERSION) is in ECR: not rebuilt"; exit 0; fi; \
	command -v docker >/dev/null || { echo "docker is not installed: the image eta-$(ETA_VERSION) has to be built once"; exit 1; }; \
	$(BUILD) --target processing -t $(BASE) --load tlc-prep && \
	$(BUILD) --build-arg BASE_IMAGE=$(BASE) -t $(ETA) --load image && \
	aws ecr get-login-password | docker login --username AWS --password-stdin $${R%%/*} && \
	docker tag $(ETA) $$R:eta-$(ETA_VERSION) && \
	{ docker push $$R:eta-$(ETA_VERSION) || aws ecr describe-images --repository-name $$N --image-ids imageTag=eta-$(ETA_VERSION) >/dev/null; } && \
	mkdir -p evidence && aws ecr describe-images --repository-name $$N --image-ids imageTag=eta-$(ETA_VERSION) \
	  --query 'imageDetails[0].{digest:imageDigest,bytes:imageSizeInBytes}' --output json | tee evidence/ecr-eta-image.json

versions: ## the versions of your group and their status [AWS]
	$(LIST_VERSIONS)

approve: ## the approver role sets a status of a version; APPROVE=candidate (default)|current, STATUS=Approved|Rejected, STAGE=staging [AWS]
	$(PYTHON) -m steps.approve --which $(or $(APPROVE),candidate) --as approver --status $(or $(STATUS),Approved) $(if $(STAGE),--stage $(STAGE))

local-data: ## download Green taxi October 2024 - January 2025 and the zone lookup into data/raw/ (files that are there are kept)
	mkdir -p data/raw
	for m in 2024-10 2024-11 2024-12 2025-01; do \
	  test -s data/raw/green_tripdata_$$m.parquet || curl -sSfL -o data/raw/green_tripdata_$$m.parquet $(TLC)/trip-data/green_tripdata_$$m.parquet || exit 1; done
	test -s data/raw/taxi_zone_lookup.csv || curl -sSfL -o data/raw/taxi_zone_lookup.csv $(TLC)/misc/taxi_zone_lookup.csv
	ls -l data/raw

mask: ## hide the account number, access keys, e-mails and IP addresses in the files you submit, then check [AWS: reads the account]
	@A=$(ACCOUNT); test -n "$$A" || { echo "no account: sign in first (see README.md)"; exit 1; }; \
	$(PYTHON) scripts/mask.py --account "$$A" evidence $(wildcard README.md cost.md adr_lb_cdn.md comparison_report.md)

preflight: ## tools, who you are, the stacks start creates, quotas of endpoints, Lambda concurrency [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}}'
	@$(PYTHON) -c "import importlib.metadata as m; print('sagemaker', m.version('sagemaker'))"
	@aws sts get-caller-identity --query Arn --output text
	@echo "owner=$${TLC_OWNER:-<not set: make tfvars OWNER=...>} prefix=$(PREFIX) group=$(GROUP)"
	terraform -chdir=$(CORE) output -json roles
	@$(REG) output -raw data_bucket 2>/dev/null || echo "registry: not created yet (make start)"; echo
	aws sagemaker list-model-packages --model-package-group-name $(GROUP) \
	  --query 'ModelPackageSummaryList[].[ModelPackageVersion,ModelApprovalStatus,ModelPackageArn]' --output table
	aws service-quotas list-service-quotas --service-code sagemaker \
	  --query "Quotas[?contains(QuotaName,'ml.t2.medium for endpoint usage') || contains(QuotaName,'serverless endpoint')].[QuotaName,Value]" --output table
	aws lambda get-account-settings --query 'AccountLimit.{concurrency:ConcurrentExecutions,unreserved:UnreservedConcurrentExecutions}'

tfvars: ## write serve/terraform.tfvars (once; FORCE=1 rewrites it); in the course account the platform's boundary is added by itself
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first, e.g. make tfvars OWNER=student REPLAY_END=... SWITCH_AT=..."; exit 1; }
	@test ! -f serve/terraform.tfvars -o "$(FORCE)" = "1" || { echo "serve/terraform.tfvars exists: edit it, or make tfvars FORCE=1 to write it again"; exit 1; }
	@test -n "$(REPLAY_END)" || { echo "set REPLAY_END=YYYY-MM-DDT23:59:00Z (end of week 4); SWITCH_AT=YYYY-MM-DDT06:00:00 (first day of week 4) is optional, leave it out and no switch is scheduled"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in $(HW1))"; exit 1; }
	@B="$(BOUNDARY)"; test -n "$$B" || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  printf 'owner            = "%s"\nstate_bucket     = "%s"\nname_prefix      = "%s"\nreplay_end_date  = "%s"\nclient_principal_arns = ["%s"]\n' \
	  "$(OWNER)" "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)" "$(PREFIX)" "$(REPLAY_END)" \
	  "$$($(PYTHON) scripts/whoami.py)" > serve/terraform.tfvars; \
	  if [ -n "$(SWITCH_AT)" ]; then printf 'replay_switch_at = "%s"\n' "$(SWITCH_AT)" >> serve/terraform.tfvars; fi; \
	  if [ -n "$$B" ]; then printf 'permissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$$B" >> serve/terraform.tfvars; fi
	terraform -chdir=serve fmt terraform.tfvars > /dev/null
	cat serve/terraform.tfvars

init: ## backend.hcl with the key serve/terraform.tfstate, then terraform init [AWS]
	sed 's|^key *=.*|key    = "serve/terraform.tfstate"|' $(CORE)/backend.hcl > serve/backend.hcl
	cat serve/backend.hcl
	$(TF) init -backend-config=backend.hcl

image: ## build the lambda target with the front and the replay, push it, write serve/image.auto.tfvars; tags are immutable, so a rebuild needs a new VERSION=0.2.7 [AWS]
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO_URL)))
	$(BUILD) --target lambda -t $(REPO_URL):lambda-$(VERSION) --push tlc-prep
	printf 'lambda_image_uri = "%s@%s"\n' "$(REPO_URL)" \
	  "$$(aws ecr describe-images --repository-name $(notdir $(REPO_URL)) --image-ids imageTag=lambda-$(VERSION) --query 'imageDetails[0].imageDigest' --output text)" \
	  > serve/image.auto.tfvars
	cat serve/image.auto.tfvars

plan: ## save a plan of the stack serve into serve/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

env: ## print the names this homework uses (paste the export lines into your terminal)
	@echo "export TLC_OWNER=$(TLC_OWNER)"
	@echo "export TLC_NAME_PREFIX=$(TLC_NAME_PREFIX)"
	@echo "export ENDPOINT=$(ENDPOINT)"
	@echo "export FRONT_URL=$$($(call OUTPUT,front,function_url))"
	@echo "export DATA_BUCKET=$$($(TF) output -raw data_bucket)"
	@echo "export REPLAY_PARAMETER=$$($(call OUTPUT,replay,parameter_name))"
	@echo "export JOB_ROLE_ARN=$$($(call OUTPUT,endpoint,execution_role_arn))"

replay-data: ## day files of the replay and labels of 25-31 January from the TLC files (make local-data first)
	$(PYTHON) scripts/replay_data.py --raw data/raw --jobs jobs --out data/replay

replay-upload: ## copy the day files (features only, no labels) to features/replay/green/ of bucket data (after make up) [AWS]
	aws s3 sync data/replay/days/ s3://$$($(TF) output -raw data_bucket)/features/replay/green/ --only-show-errors
	aws s3 ls s3://$$($(TF) output -raw data_bucket)/features/replay/green/ --summarize | tail -2

deploy: ## the newest Approved version of the group (or ARN=...) on the serverless endpoint, smoke test, evidence/deploy.json [AWS]
	$(PYTHON) $(DEPLOY_SCRIPT) --group $(GROUP) --endpoint $(ENDPOINT) $(if $(ARN),--arn $(ARN)) \
	  --role $$(terraform -chdir=$(CORE) output -json roles | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['sagemaker_job'])")
	aws sagemaker describe-endpoint-config --endpoint-config-name \
	  $$(aws sagemaker describe-endpoint --endpoint-name $(ENDPOINT) --query EndpointConfigName --output text) > evidence/describe-endpoint-config.json
	aws sagemaker describe-model-package --model-package-name \
	  $$($(PYTHON) -c "import json; print(json.load(open('evidence/deploy.json'))['model_package_arn'])") > evidence/model_package.json

url-check: ## an unsigned request (403) and a signed one (200) to the Function URL [AWS]
	$(PYTHON) scripts/url_call.py --url $$($(call OUTPUT,front,function_url))

replay-on: ## switch the replay schedule on; ReplayStart = 2024-12-24 from now; evidence/replay_schedule.json [AWS]
	aws ssm put-parameter --name $$($(call OUTPUT,replay,parameter_name)) --value 2024-12-24 --type String --overwrite
	echo 'replay_enabled = true' > serve/replay.auto.tfvars
	$(TF) apply -auto-approve
	$(MAKE) replay-schedule
	aws scheduler get-schedule --name $$($(call OUTPUT,replay,schedule_name)) > evidence/replay_get_schedule.json

replay-off: ## stop the replay before the end date (make down does it too); later plans keep it off [AWS]
	echo 'replay_enabled = false' > serve/replay.auto.tfvars
	$(TF) apply -auto-approve

replay-resume: ## switch the schedule on again after replay-off, without resetting ReplayStart [AWS]
	echo 'replay_enabled = true' > serve/replay.auto.tfvars
	$(TF) apply -auto-approve

replay-schedule: ## evidence/replay_schedule.json from the history of ReplayStart [AWS]
	$(PYTHON) scripts/replay_schedule.py --parameter $$($(call OUTPUT,replay,parameter_name))

fetch: ## download both versions for the offline comparison: CURRENT=<ARN> CANDIDATE=<ARN> [AWS]
	$(NEED_ARNS)
	$(PYTHON) compare/compare.py fetch --arn $(CURRENT) --out data/models/current
	$(PYTHON) compare/compare.py fetch --arn $(CANDIDATE) --out data/models/candidate

compare-offline: ## both versions on the trips of DAY (25-31 January 2025), paired bootstrap -> evidence/comparison_offline.json
	$(PYTHON) compare/compare.py offline --current data/models/current --candidate data/models/candidate --day $(DAY)

lambda-settings: ## Lambda concurrency of the account before the load test [AWS]
	@# only the concurrency: the code-size limits are 12-digit byte counts that make mask would take for an account number
	aws lambda get-account-settings --query 'AccountLimit.{concurrency:ConcurrentExecutions,unreserved:UnreservedConcurrentExecutions}' \
	  > evidence/lambda_account_settings.json
	cat evidence/lambda_account_settings.json

loadtest: lambda-settings ## steps 1 -> 12 straight into InvokeEndpoint (the replay stays on) [AWS]
	$(PYTHON) loadtest/loadtest.py --endpoint $(ENDPOINT) --steps $(STEPS) --seconds $(DURATION) --out evidence/loadtest.csv

loadtest-url: ## control run 1 -> 4 through the Function URL [AWS]
	$(PYTHON) loadtest/loadtest.py --url $$($(call OUTPUT,front,function_url)) --steps 1,2,3,4 --seconds $(DURATION) --out evidence/loadtest_url.csv

analyze: ## p50 / p95 per step, the first throttling and whose it is -> evidence/p50_p95.png
	$(PYTHON) loadtest/analyze.py evidence/loadtest.csv $(wildcard evidence/loadtest_url.csv) --png evidence/p50_p95.png

metrics: ## metrics of ENDPOINT / VARIANT for the last HOURS (default 3) -> evidence/cloudwatch_metrics[_<variant>].csv and .png [AWS]
	$(PYTHON) scripts/metrics.py --endpoint $(ENDPOINT) --variant $(VARIANT) --hours $(or $(HOURS),3) \
	  --csv evidence/cloudwatch_metrics$(if $(filter AllTraffic,$(VARIANT)),,_$(VARIANT)).csv \
	  --png evidence/cloudwatch_metrics$(if $(filter AllTraffic,$(VARIANT)),,_$(VARIANT)).png

logs: ## the two saved Logs Insights queries -> two CSV files [AWS]
	$(PYTHON) scripts/logs_query.py --name $(PREFIX)-serve-front-p95 --hours $(or $(HOURS),24) --out evidence/logs_insights_lambda.csv
	$(PYTHON) scripts/logs_query.py --name $(PREFIX)-serve-endpoint-errors --hours $(or $(HOURS),24) --out evidence/logs_insights_endpoint.csv

trail: ## CloudTrail Event history: who created and changed the endpoints and approved the version -> evidence/cloudtrail_events.json [AWS]
	$(PYTHON) scripts/trail.py --out evidence/cloudtrail_events.json

tags: ## list-tags of the model, endpoint config and endpoint of the serverless endpoint -> evidence/tags.json [AWS]
	$(PYTHON) scripts/tags.py --endpoint $(ENDPOINT) $(TAGS_EXTRA) --out evidence/tags.json

sample: ## 2 000 rows of the prediction log into evidence/predictions_sample.parquet [AWS]
	$(PYTHON) scripts/athena_csv.py --sql "SELECT request_id, time, regexp_replace(model_package_arn, ':[0-9]{12}:', ':111122223333:') AS model_package_arn, model_version, variant, trip_id, feature_hash, prediction, latency_ms, source FROM $$($(call OUTPUT,prediction_log,table)) WHERE dt >= date_format(current_date - interval '2' day, '%Y-%m-%d') AND source = 'replay' ORDER BY time LIMIT 2000" \
	  --database $$($(call OUTPUT,prediction_log,database)) --workgroup $$($(call OUTPUT,prediction_log,workgroup)) --out evidence/predictions_sample.parquet

cost: ## measured inputs of cost.md and the table; PREDICTIONS=<rows of the prediction log> (count(*) in Athena), otherwise the divisor is requests, not trips [AWS]
	$(PYTHON) scripts/cost.py gather --endpoint $(ENDPOINT) --front $$($(call OUTPUT,front,function_name)) --hours $(or $(HOURS),48)
	$(PYTHON) scripts/cost.py report --inputs evidence/cost_inputs.json $(if $(PREDICTIONS),--predictions $(PREDICTIONS)) $(COST_EXTRA)

leftovers: ## what is left of Topic 6 and what of it is billed while idle -> evidence/leftovers.txt [AWS]
	$(PYTHON) scripts/leftovers.py --prefix $(PREFIX) | tee evidence/leftovers.txt

restore-checkpoint: ## the state of homework 3 that Topics 7-8 need, without doing the homework (REPLAY_END=<last day of week 4>): start, serve stack, endpoint on the newest Approved version, replay on; a re-run skips tfvars and image [AWS]
	@test -f $(TFVARS) || test -n "$(REPLAY_END)" || { echo "set REPLAY_END=YYYY-MM-DDT23:59:00Z (the last day of week 4): make restore-checkpoint REPLAY_END=..."; exit 1; }
	$(MAKE) start
	@$(PYTHON) scripts/checkpoint_check.py --group $(GROUP) || { echo "no Approved version in $(GROUP) after make start: read evidence/start.txt"; exit 1; }
	@for f in $(wildcard ready/serve/*.tf); do t=serve/$$(basename $$f); if grep -q TODO $$t; then cp $$f $$t && echo "$$t: taken from ready/ (its TODO was not done)" || exit 1; fi; done
	test -f $(TFVARS) || $(MAKE) tfvars
	test -f serve/image.auto.tfvars || $(MAKE) image
	$(MAKE) init plan up
	$(MAKE) replay-upload
	$(MAKE) deploy DEPLOY_SCRIPT=scripts/checkpoint_deploy.py
	$(MAKE) replay-on
	@echo "Restored: stack serve, endpoint $(ENDPOINT) on the newest Approved version, the prediction log table, replay on from 2024-12-24."
	@echo "Not restored: the endpoint metrics of the last days and the log history. Topic 8's anomaly band needs about 7 days of replay: start now and wait."

down: ## end of homework 4 only: the stack serve and the serverless endpoint (Topics 7-8 use them until then) [AWS]
	@echo "Topics 7 and 8 use this endpoint until the end of homework 4. Type yes to delete it now:"; read answer; test "$$answer" = "yes"
	$(TF) destroy
	aws sagemaker delete-endpoint --endpoint-name $(ENDPOINT)
	for c in $$(aws sagemaker list-endpoint-configs --name-contains $(PREFIX)-eta-v --query 'EndpointConfigs[].EndpointConfigName' --output text); do aws sagemaker delete-endpoint-config --endpoint-config-name $$c; done
	for m in $$(aws sagemaker list-models --name-contains $(PREFIX)-eta-v --query 'Models[].ModelName' --output text); do aws sagemaker delete-model --model-name $$m; done
	$(MAKE) leftovers

test: ## offline: Terraform fmt / validate / test of serve, Python syntax of the scripts
	terraform -chdir=serve fmt -check -recursive
	terraform -chdir=serve init -backend=false -input=false > /dev/null
	terraform -chdir=serve validate
	terraform -chdir=serve test
	terraform -chdir=registry fmt -check -recursive
	terraform -chdir=registry init -backend=false -input=false > /dev/null
	terraform -chdir=registry validate
	terraform -chdir=registry test
	$(PYTHON) -m pytest -q tests
	$(PYTHON) -m py_compile deploy/*.py compare/*.py loadtest/*.py scripts/*.py steps/*.py

zip: ## the evidence archive for the LMS
	rm -f hw3-evidence.zip && zip -r hw3-evidence.zip README.md adr_lb_cdn.md comparison_report.md cost.md evidence deploy serve/*.tf serve/policies sql -x 'evidence/.gitkeep'
