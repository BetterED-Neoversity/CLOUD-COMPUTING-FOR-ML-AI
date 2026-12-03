# Topic 7 lab: the pipeline eta-train, its triggers, CD after approval and CI.
# Run every target from this folder. Targets marked [AWS] call your account; the others work offline.
export AWS_REGION ?= us-east-1
export AWS_PAGER :=
VERSION ?= 0.3.0
PYTHON  ?= ../../.venv/bin/python
T02     := ../t02-iac-containers
CORE    := ../../homework/dz1-iac-containers/core
HW2     := ../../homework/dz2-sagemaker-training
HW3     := ../../homework/dz3-deployment-inference
T05     := ../t05-experiments-registry
TF      := terraform -chdir=pipeline
BUILD   := docker buildx build --platform linux/amd64 --provenance=false
CONFIG  := out/config.json
ETA     := $(PYTHON) -m eta_train --config $(CONFIG)
# 1 = Train on Managed Spot (default); SPOT=0 builds on-demand training: make upsert SPOT=0
SPOT    ?= 1
OUT      = $(TF) output -json
REPO_URL = $(shell terraform -chdir=$(CORE) output -raw ecr_repository_url)
# After make down the stack has no outputs: the name falls back to the stack's own rule <prefix>-eta-train.
PIPELINE = $(or $(shell $(OUT) pipeline 2>/dev/null | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['name'])" 2>/dev/null),$(PREFIX)-eta-train)
FUNCTION = $(shell $(OUT) cd | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['function_name'])")
GROUP    = $(shell $(PYTHON) -c "import json; print(json.load(open('$(CONFIG)'))['model_package_group'])")
DIGEST   = aws ecr describe-images --repository-name $(notdir $(REPO_URL)) --query 'imageDetails[0].imageDigest' --output text --image-ids imageTag=
# The nick and the prefix come from pipeline/terraform.tfvars (written by make tfvars), as in Topic 6,
# so a new terminal names resources the same way; a variable you export wins.
TFVARS   := pipeline/terraform.tfvars
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
export TLC_OWNER       ?= $(shell sed -n 's/^owner *= *"\(.*\)"/\1/p' $(TFVARS) 2>/dev/null)
export TLC_NAME_PREFIX ?= $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' $(TFVARS) 2>/dev/null),tlc)
PREFIX   ?= $(or $(TLC_NAME_PREFIX),tlc)
BOUNDARY ?= $(TLC_BOUNDARY_ARN)
OWNER    ?= $(TLC_OWNER)

.PHONY: help preflight tfvars init image plan up config v1-config definition upsert start-january executions steps \
        compare-v1 pending approve cd-logs trigger-on watch reupload-january upload-february break why-failed who-started \
        replay-check rollback restore-checkpoint leftovers down test ci-config params window cd-replay zones

help:
	@grep -E '^[a-z0-9-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## tools, the Topic 4 jobs the pipeline runs, who you are, the stacks of Topics 2-6, the endpoint and the newest Approved version [AWS]
	@terraform version | head -1
	@# The pipeline runs features.py and evaluate.py of Topic 4: only their tests, not the optional level of Topic 4.
	@$(PYTHON) -m pytest -q -p no:cacheprovider $(HW2)/tests/test_features.py $(HW2)/tests/test_evaluate.py \
	  $(HW2)/tests/test_point_in_time.py::test_test_window_has_no_aggregate_from_its_own_month \
	  || { echo "finish Topic 4 jobs first: features.py (the pair-hour speed, TODO(B) or the file from ready/) and evaluate.py (TODO(A))"; exit 1; }
	@docker version --format 'docker {{.Server.Version}}'
	@docker buildx version
	@$(PYTHON) -c "import importlib.metadata as m; print('sagemaker', m.version('sagemaker'))"
	@aws sts get-caller-identity --query Arn --output text
	@echo "owner=$${TLC_OWNER:-<not set: export TLC_OWNER=...>} prefix=$(PREFIX)"
	terraform -chdir=$(CORE) output -json buckets
	terraform -chdir=$(HW2)/ingest output -json manifests
	aws s3 ls s3://$$(terraform -chdir=$(HW2)/ingest output -raw data_bucket)/validated/manifests/green/
	aws s3 ls s3://$$(terraform -chdir=$(HW2)/ingest output -raw data_bucket)/raw/taxi_zone_lookup.csv || echo "the zone lookup is missing: make zones"
	aws sagemaker describe-endpoint --endpoint-name $$(terraform -chdir=../../homework/dz3-deployment-inference/serve output -json endpoint | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['name'])") --query '{endpoint:EndpointName,status:EndpointStatus}' --output table
	aws sagemaker list-model-packages --model-package-group-name $(PREFIX)-eta --model-approval-status Approved \
	  --sort-by CreationTime --sort-order Descending --max-results 1 --query 'ModelPackageSummaryList[].ModelPackageArn' --output text

zones: ## raw/taxi_zone_lookup.csv in the bucket data, if it is not there: the Features step reads it (a fresh course bucket has no copy) [AWS]
	@B=$$(terraform -chdir=$(HW2)/ingest output -raw data_bucket); aws s3api head-object --bucket $$B --key raw/taxi_zone_lookup.csv >/dev/null 2>&1 \
	  && echo "s3://$$B/raw/taxi_zone_lookup.csv is there" \
	  || { mkdir -p out && curl -sSfL -o out/taxi_zone_lookup.csv https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv \
	       && aws s3 cp out/taxi_zone_lookup.csv s3://$$B/raw/taxi_zone_lookup.csv; }

tfvars: ## write pipeline/terraform.tfvars: nick, prefix, the platform's boundary, ALERT_EMAIL, the backend of core (once; FORCE=yes rewrites it)
	@test -n "$(OWNER)" || { echo "set OWNER (your nick) first: export TLC_OWNER=<nick> TLC_NAME_PREFIX=tlc-<nick>"; exit 1; }
	@test ! -f pipeline/terraform.tfvars -o "$(FORCE)" = "yes" || { echo "pipeline/terraform.tfvars exists: edit it, or make tfvars FORCE=yes to start it again"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@B="$(BOUNDARY)"; test -n "$$B" || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  printf 'owner        = "%s"\nstate_bucket = "%s"\nname_prefix  = "%s"\nalert_email  = "%s"\n' "$(OWNER)" \
	  "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl)" "$(PREFIX)" "$(ALERT_EMAIL)" > pipeline/terraform.tfvars; \
	  if [ -n "$$B" ]; then printf 'permissions_boundary_arn = "%s"\nmanage_account_level     = false\n' "$$B" >> pipeline/terraform.tfvars; fi
	@if [ -f $(T05)/spec/sample.json ]; then \
	  printf 'smoke_payload = %s\n' "$$($(PYTHON) -c "import json; print(json.dumps(json.dumps(json.load(open('$(T05)/spec/sample.json')))))")" >> pipeline/terraform.tfvars; \
	else echo "no $(T05)/spec/sample.json: the CD function runs without a smoke test until you set smoke_payload"; fi
	terraform fmt pipeline/terraform.tfvars >/dev/null
	cat pipeline/terraform.tfvars

init: ## backend.hcl with the key pipeline/terraform.tfstate, then terraform init [AWS]
	sed 's|^key *=.*|key    = "pipeline/terraform.tfstate"|' $(CORE)/backend.hcl > pipeline/backend.hcl
	cat pipeline/backend.hcl
	$(TF) init -backend-config=backend.hcl

image: ## build both targets of tlc-prep with the modules of Topic 7, push, write pipeline/image.auto.tfvars [AWS]
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO_URL)))
	for target in lambda processing; do \
	  $(BUILD) --target $$target -t $(REPO_URL):$$target-$(VERSION) --push $(T02)/tlc-prep || exit 1; \
	done
	printf 'lambda_image_uri     = "%s@%s"\nprocessing_image_uri = "%s@%s"\n' \
	  "$(REPO_URL)" "$$($(DIGEST)lambda-$(VERSION))" "$(REPO_URL)" "$$($(DIGEST)processing-$(VERSION))" > pipeline/image.auto.tfvars
	cat pipeline/image.auto.tfvars

plan: ## save a plan into pipeline/tfplan and print it [AWS]
	$(TF) plan -out=tfplan

up: ## apply the saved plan [AWS]
	$(TF) apply tfplan

config: ## out/config.json for python -m eta_train from the outputs of the stack (FORCE=yes drops what v1-config added) [AWS: reads the state]
	@test ! -f $(CONFIG) -o "$(FORCE)" = "yes" || ! grep -q v1_package_arn $(CONFIG) || { echo "$(CONFIG) already has v1 from make v1-config: make config FORCE=yes, then make v1-config again"; exit 1; }
	mkdir -p out
	$(OUT) pipeline_config > $(CONFIG)
	cat $(CONFIG)

v1-config: ## add the version served by the Topic 6 endpoint to out/config.json: hyperparameters, serving image, MAE threshold; run it in step 0, before you approve anything [AWS]
	@! grep -q v1_package_arn $(CONFIG) || test "$(FORCE)" = "yes" || { echo "v1 is already in $(CONFIG); after step 2 the endpoint may serve a later version. FORCE=yes to read it again"; exit 1; }
	$(ETA) v1-config

definition: ## write out/definition.json from out/config.json of make config (no AWS call; offline the definition is checked by make test)
	$(ETA) definition --out out/definition.json --spot $(SPOT)

upsert: ## create or update the pipeline eta-train [AWS]
	$(ETA) upsert --code-version $$(git rev-parse --short HEAD 2>/dev/null || echo local) --spot $(SPOT)

start-january: ## step 1: the manual execution on January 2025, test 1-24 January [AWS]
	$(ETA) start NewMonthManifest=validated/manifests/green/2025-01.json TestTo=2025-01-24 DisplayName=january-v1

executions: ## the last executions of the pipeline with their status [AWS]
	aws sagemaker list-pipeline-executions --pipeline-name $(PIPELINE) --max-results 5 \
	  --query 'PipelineExecutionSummaries[].{name:PipelineExecutionDisplayName,status:PipelineExecutionStatus,started:StartTime,arn:PipelineExecutionArn}' --output table

steps: ## the steps of the last execution: status, cache hit, failure reason (EXECUTION=<arn> for another one) [AWS]
	aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn $${EXECUTION:-$$(aws sagemaker list-pipeline-executions --pipeline-name $(PIPELINE) --max-results 1 --query 'PipelineExecutionSummaries[0].PipelineExecutionArn' --output text)} \
	  --query 'PipelineExecutionSteps[].{step:StepName,status:StepStatus,cache:CacheHitResult.SourcePipelineExecutionArn,reason:FailureReason}' --output table

compare-v1: ## step 1: months, SHA-256, test window, row count and MAE against the T6 baseline [AWS]
	@test -n "$(PACKAGE)" || { echo "PACKAGE=<arn of the new version> (make pending shows it)"; exit 1; }
	$(ETA) compare-v1 --package-arn $(PACKAGE)

pending: ## versions of the group waiting for a human, the newest first (the candidate of Topic 5 is among them) [AWS]
	aws sagemaker list-model-packages --model-package-group-name $(GROUP) --model-approval-status PendingManualApproval \
	  --sort-by CreationTime --sort-order Descending \
	  --query 'ModelPackageSummaryList[].{version:ModelPackageVersion,arn:ModelPackageArn,created:CreationTime}' --output table

approve: ## step 2: approve PACKAGE as the approver role of Topic 5: the event starts the CD function [AWS]
	@test -n "$(PACKAGE)" || { echo "PACKAGE=<arn of the version>"; exit 1; }
	$(PYTHON) scripts/approve.py --package $(PACKAGE) --registry $(HW3)/registry

params: ## step 2: the rollback ARNs in Parameter Store [AWS]
	for name in $$($(OUT) parameters | $(PYTHON) -c "import json,sys; print(' '.join(json.load(sys.stdin).values()))"); do \
	  echo "$$name = $$(aws ssm get-parameter --name $$name --query Parameter.Value --output text)"; \
	done

window: ## step 3: train, valid and test of the newest training-set manifest [AWS]
	$(PYTHON) -c "import json,boto3; c=json.load(open('$(CONFIG)')); s3=boto3.client('s3'); \
	objs=[o for o in s3.list_objects_v2(Bucket=c['data_bucket'], Prefix='training-sets/green/').get('Contents', []) if '/markers/' not in o['Key']]; \
	o=max(objs, key=lambda o: o['LastModified']); t=json.load(s3.get_object(Bucket=c['data_bucket'], Key=o['Key'])['Body']); \
	print(o['Key'], t['new_month'], {r: v['from'] + '..' + v['to'] for r, v in t['roles'].items()})"

cd-replay: ## step 2: send the CD function the approval event of PACKAGE once more: it must answer skipped [AWS]
	@test -n "$(PACKAGE)" || { echo "PACKAGE=<arn of the deployed version>"; exit 1; }
	mkdir -p evidence
	$(PYTHON) -c "import json,sys; e=json.load(open('events/model-package-approved.json')); \
	e['detail'].update(ModelPackageArn='$(PACKAGE)', ModelPackageGroupName='$(GROUP)'); open('evidence/approved-again.json','w').write(json.dumps(e))"
	aws lambda invoke --function-name $(FUNCTION) --cli-binary-format raw-in-base64-out \
	  --payload file://evidence/approved-again.json evidence/cd-replay.json
	cat evidence/cd-replay.json

cd-logs: ## the decisions of the CD function in the last 30 minutes [AWS]
	aws logs tail /aws/lambda/$(FUNCTION) --since 30m --format short

trigger-on: ## step 3: switch the rule «new monthly manifest -> pipeline» on [AWS]
	printf 'trigger_enabled = true\n' > pipeline/trigger.auto.tfvars
	$(TF) plan -out=tfplan
	$(TF) apply tfplan
	$(OUT) rules

watch: ## step 3: the last decisions of the validator of the ingest stack (homework 2) [AWS]
	aws logs tail /aws/lambda/$$(terraform -chdir=$(HW2)/ingest output -json validator | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['function_name'])") \
	  --since 2h --format short --filter-pattern '{ $$.decision = * }' | tail -30

reupload-january: ## step 3: January into raw/ again: the validator answers 412, nothing starts [AWS]
	$(MAKE) -C $(HW2) download upload MONTH=2025-01

upload-february: ## step 3: February 2025 into raw/: a new manifest starts the pipeline [AWS]
	$(MAKE) -C $(HW2) download upload MONTH=2025-02

break: ## step 6: an execution with a manifest that does not exist: Failed and a letter [AWS]
	$(ETA) start NewMonthManifest=validated/manifests/green/2099-01.json DisplayName=broken-on-purpose

why-failed: ## step 6: reasons of the failed steps and the last error lines of their jobs [AWS]
	$(PYTHON) scripts/why_failed.py --pipeline $(PIPELINE)

who-started: ## step 6: who started each execution of the last 24 hours, from CloudTrail [AWS]
	$(PYTHON) scripts/who_started.py --pipeline $(PIPELINE)

replay-check: ## step 5: Invocations of the endpoint per hour for 7 days: the daily shape for Topic 8 [AWS]
	$(PYTHON) scripts/replay_check.py --endpoint $$($(OUT) endpoint | $(PYTHON) -c "import json,sys; e=json.load(sys.stdin); print(e['name'], e['variant_name'])")

rollback: ## the previous version from Parameter Store back to the endpoint (homework 4) [AWS]
	mkdir -p evidence
	@echo "a rollback is a full endpoint update: the call waits for minutes"
	AWS_MAX_ATTEMPTS=1 aws lambda invoke --function-name $(FUNCTION) --cli-binary-format raw-in-base64-out \
	  --cli-read-timeout 0 --payload '{"action": "rollback"}' evidence/rollback.json
	cat evidence/rollback.json

ci-config: ## step 4, optional part: the config CI uses (ci/config.json): names and ARNs with ACCOUNT_ID for the account number, no secrets
	$(PYTHON) -c "import json; t = open('$(CONFIG)').read(); a = json.loads(t)['pipeline_role_arn'].split(':')[4]; open('ci/config.json', 'w').write(t.replace(a, 'ACCOUNT_ID'))"
	@echo "Commit ci/config.json and ci/github-actions.yml as .github/workflows/eta-train.yml in your repository. The deploy job puts the account number in place of ACCOUNT_ID."

restore-checkpoint: ## the state of Topic 7 for Topic 8 from ready/: pipeline, the January version deployed, the February version pending (REQUIRE_CHECKSUM=1 refreshes old packages) [AWS]
	$(PYTHON) scripts/checkpoint.py --config $(CONFIG) --registry $(HW3)/registry $(if $(filter 1,$(REQUIRE_CHECKSUM)),--require-checksum,)

leftovers: ## what the lab left besides the stacks: running executions, jobs, pending versions [AWS]
	$(PYTHON) scripts/leftovers.py --pipeline $(PIPELINE)

# The pipeline itself is made by the SDK (make upsert), not by Terraform: down deletes it after the stack.
down: ## destroy the stack pipeline and delete the pipeline: ONLY at the end of homework 4 (CONFIRM=yes) [AWS]
	@test "$(CONFIRM)" = "yes" || { echo "pipeline lives until the end of homework 4: Topic 8 uses it. make down CONFIRM=yes"; exit 1; }
	$(TF) destroy
	@err=$$(aws sagemaker delete-pipeline --pipeline-name $(PIPELINE) 2>&1 >/dev/null) && echo "pipeline $(PIPELINE) deleted" \
	  || case "$$err" in *ResourceNotFound*) echo "pipeline $(PIPELINE) was already deleted" ;; *) echo "$$err"; exit 1 ;; esac

test: ## offline: unit tests, the definition, terraform fmt, validate, test with mocks
	PYTHONPATH=.:$(T02)/tlc-prep/src $(PYTHON) -m unittest discover -s tests -v
	terraform -chdir=pipeline fmt -check -recursive
	terraform -chdir=pipeline init -backend=false -input=false >/dev/null
	terraform -chdir=pipeline validate
	terraform -chdir=pipeline test
