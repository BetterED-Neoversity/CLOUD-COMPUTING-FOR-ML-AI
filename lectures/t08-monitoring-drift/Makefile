# Topic 8 lab: run every target from lectures/t08-monitoring-drift/ of your copy of the course repository.
# Offline targets (test, local-*) need no AWS account; the others work in your account.
SHELL      := /bin/bash
PY         ?= ../../.venv/bin/python
SDK_PY     ?= $(PY)
TF         := terraform -chdir=observe
OWNER      ?= $(TLC_OWNER)
PREFIX     ?= $(or $(TLC_NAME_PREFIX),tlc)
CORE       := ../../homework/dz1-iac-containers/core
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
# the replay history of homework 3 (written there by make replay-schedule or by the scheduler)
REPLAY_SCHEDULE ?= ../../homework/dz3-deployment-inference/evidence/replay_schedule.json
BOUNDARY   ?= $(or $(PERMISSIONS_BOUNDARY_ARN),$(shell $(PLATFORM_VALUE) boundary 2>/dev/null))
DATA       := data
comma      := ,
START      ?= 2025-01-03
VERSION    ?= v1
FROM       ?= 2025-02-01
TO         ?= 2025-03-01
TLC        := https://d37ci6vzurychx.cloudfront.net

export TF_PLUGIN_CACHE_DIR ?= $(HOME)/.terraform.d/plugin-cache

.PHONY: help test zones local-data local-calibrate local-monitor tfvars init plan up down env config-up pipeline \
        pipeline-definition run-monitor schedule-time replay-jan exclusions report train-stats calibrate \
        features-list score scores-down quality-sql quality test-rule logs-errors logs-cost break-endpoint \
        rollback evidence mask leftovers

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 22

# ---------------------------------------------------------------- offline

test: ## terraform fmt, validate and test with a mock provider; no AWS
	@mkdir -p $(TF_PLUGIN_CACHE_DIR)
	terraform fmt -check -recursive observe
	@set -e; \
	  test_dir=$$(mktemp -d); trap 'rm -rf "$$test_dir"' EXIT; \
	  mkdir "$$test_dir/observe"; \
	  cp -R observe/*.tf observe/*.csv observe/.terraform.lock.hcl observe/policies observe/tests "$$test_dir/observe/"; \
	  cp -R events "$$test_dir/"; \
	  sed '/^  backend "s3" {}$$/d' observe/versions.tf > "$$test_dir/observe/versions.tf"; \
	  terraform -chdir="$$test_dir/observe" init -backend=false -input=false >/dev/null; \
	  terraform -chdir="$$test_dir/observe" validate; \
	  terraform -chdir="$$test_dir/observe" test

zones: ## monitor/config/taxi_zone_lookup.csv (the jobs read it from the config in S3)
	@test -s monitor/config/taxi_zone_lookup.csv || curl -sSfL -o monitor/config/taxi_zone_lookup.csv $(TLC)/misc/taxi_zone_lookup.csv
	@echo "monitor/config/taxi_zone_lookup.csv"

local-data: zones ## download Green October 2024 - February 2025, Yellow January 2025 and the zone lookup
	@mkdir -p $(DATA)/trips
	@for m in 2024-10 2024-11 2024-12 2025-01 2025-02; do \
		test -s $(DATA)/trips/green_tripdata_$$m.parquet || curl -sSfL -o $(DATA)/trips/green_tripdata_$$m.parquet $(TLC)/trip-data/green_tripdata_$$m.parquet; done
	@test -s $(DATA)/yellow_tripdata_2025-01.parquet || curl -sSfL -o $(DATA)/yellow_tripdata_2025-01.parquet $(TLC)/trip-data/yellow_tripdata_2025-01.parquet
	@ls -la $(DATA)/trips

local-calibrate: local-data ## thresholds of the input features on October-December 2024 (rule 99% + 2 of 3)
	$(PY) monitor/calibrate.py --trips $(DATA)/trips --zones monitor/config/taxi_zone_lookup.csv \
		--cbd-zones monitor/config/cbd_zones.json --level m-of-n --out evidence/local

local-monitor: ## run the actual monitoring code on a small synthetic example, without AWS
	$(PY) scripts/local_monitor.py

# ---------------------------------------------------------------- the stack

tfvars: ## observe/terraform.tfvars and observe/backend.hcl (OWNER, ALERT_EMAIL; course account: PERMISSIONS_BOUNDARY_ARN)
	@test -n "$(OWNER)" || { echo "export OWNER=<your nick> first (the nick of homework 1)"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@test ! -f observe/terraform.tfvars || test "$(FORCE)" = 1 || test "$(FORCE)" = yes || { echo "observe/terraform.tfvars exists: edit it, or rewrite it with make tfvars FORCE=yes"; exit 1; }
	sed 's#key *= *".*"#key = "observe/terraform.tfstate"#' $(CORE)/backend.hcl > observe/backend.hcl
	@bucket=$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl); \
	end=$$($(PY) -c "import datetime as d; print((d.datetime.now(d.timezone.utc)+d.timedelta(days=14)).strftime('%Y-%m-%dT00:00:00Z'))"); \
	{ echo "owner                = \"$(OWNER)\""; echo "name_prefix          = \"$(PREFIX)\""; echo "state_bucket         = \"$$bucket\""; \
	  echo "monitor_schedule_end = \"$$end\""; \
	  test -z "$(ALERT_EMAIL)" || echo "alert_email          = \"$(ALERT_EMAIL)\""; \
	  test -z "$(BOUNDARY)" || { echo "permissions_boundary_arn = \"$(BOUNDARY)\""; echo "manage_account_level     = false"; }; } > observe/terraform.tfvars
	@cat observe/terraform.tfvars

init: ## connect the stack to the state bucket of core
	$(TF) init -backend-config=backend.hcl -input=false

plan: ## save the plan into observe/tfplan and evidence/plan.txt
	@mkdir -p evidence
	$(TF) plan -out=tfplan -input=false
	$(TF) show -no-color tfplan > evidence/plan.txt

up: ## apply the saved plan
	$(TF) apply -input=false tfplan

down: ## delete what homework 4 created: the stack, the monitoring pipeline, the incident leftovers
	-$(SDK_PY) -c "import boto3,os; boto3.client('sagemaker').delete_pipeline(PipelineName='$(PREFIX)-eta-monitor')" 2>/dev/null
	-$(PY) incident/cleanup.py --prefix $(PREFIX)
	$(TF) destroy -input=false -auto-approve
	$(MAKE) leftovers DETECTOR_CLEANUP=--delete-detector

# ---------------------------------------------------------------- the monitoring pipeline

env: ## monitor.env from the stacks of Topics 2, 3, 6 and 7 (works before observe exists); then source monitor.env
	@test -n "$(TRAIN_STATS_URI)" || { echo "Set TRAIN_STATS_URI to the train_stats.json for the Topic 4 baseline."; exit 1; }
	@set -eo pipefail; \
	 TLC_OWNER=$(OWNER) $(PY) scripts/make_env.py > monitor.env.tmp; \
	 . ./monitor.env.tmp; \
	 case "$(TRAIN_STATS_URI)" in s3://$$DATA_BUCKET/features/*/train_stats.json) ;; \
	   *) echo "TRAIN_STATS_URI must point to a features run in the Topic 4 data bucket."; exit 1 ;; esac; \
	 aws s3 cp "$(TRAIN_STATS_URI)" - | $(PY) -c 'import json,sys; json.load(sys.stdin)["numeric"]["pair_median_distance"]["q50"]'; \
	 repo=$$ECR_REPOSITORY_URL; \
	 digest=$$(aws ecr describe-images --repository-name "$${repo##*/}" --query "sort_by(imageDetails[?imageTags && starts_with(imageTags[0], 'processing-')], &imagePushedAt)[-1].imageDigest" --output text); \
	 case "$$digest" in sha256:*) ;; *) echo "No processing image in the Topic 2 ECR repository."; exit 1 ;; esac; \
	 printf 'export PROCESSING_IMAGE_URI=%q\nexport TRAIN_STATS_URI=%q\n' "$$repo@$$digest" "$(TRAIN_STATS_URI)" >> monitor.env.tmp; \
	 mv monitor.env.tmp monitor.env
	@cat monitor.env

config-up: zones ## upload the job code and monitor/config/ (thresholds, CBD zones, zone lookup, prediction reference)
	cp observe/calibration.csv monitor/config/calibration.csv
	. ./monitor.env; aws s3 cp monitor/monitor.py s3://$$MODELS_BUCKET/code/monitor/monitor.py && \
	  aws s3 cp quality/score.py s3://$$MODELS_BUCKET/code/quality/score.py && \
	  aws s3 sync --delete monitor/config/ s3://$$DATA_BUCKET/reports/monitoring/config/

pipeline-definition: ## the pipeline definition JSON, offline
	@mkdir -p evidence
	. ./monitor.env; $(SDK_PY) monitor/pipeline.py --definition > evidence/monitor-pipeline.json

pipeline: config-up ## create or update the pipeline name("eta-monitor") with tags component = monitor
	. ./monitor.env; $(SDK_PY) monitor/pipeline.py --upsert

run-monitor: ## one execution now; DAY=2024-12-30 on the first day after the switch to January
	. ./monitor.env; aws sagemaker start-pipeline-execution --pipeline-name $$MONITOR_PIPELINE \
	  $(if $(DAY),--pipeline-parameters Name=Day$(comma)Value=$(DAY),) --query PipelineExecutionArn --output text

schedule-time: ## the cron of the schedule: 30 minutes after the replay day boundary
	@$(PY) -c "import json,datetime as d; s=json.load(open('$(REPLAY_SCHEDULE)'))[-1]; t=d.datetime.fromisoformat(s['set_at'].replace('Z','+00:00'))+d.timedelta(minutes=30); print(f'monitor_schedule = \"cron({t.minute} {t.hour} * * ? *)\"')"

replay-jan: ## switch the replay to January 2025 (START=2025-01-04 if you start late)
	. ./monitor.env; $(PY) scripts/replay_jan.py --parameter $$REPLAY_PARAMETER --start $(START) --schedule $(REPLAY_SCHEDULE)

exclusions: ## observe/anomaly-detector.json: the holidays the replay really reproduced
	. ./monitor.env; $(PY) scripts/exclusions.py --schedule $(REPLAY_SCHEDULE) --endpoint $$ENDPOINT \
	  --variant $$VARIANT --out observe/anomaly-detector.json

report: ## download monitoring_report.csv for DAY, or combine every report if DAY is empty
	@mkdir -p evidence/reports
ifneq ($(strip $(DAY)),)
	. ./monitor.env; aws s3 cp "s3://$$DATA_BUCKET/reports/monitoring/day=$(DAY)/monitoring_report.csv" evidence/monitoring_report.csv
else
	. ./monitor.env; aws s3 sync s3://$$DATA_BUCKET/reports/monitoring/ evidence/reports/ --exclude "config/*"
	$(PY) -c "import pandas as pd,glob; pd.concat([pd.read_csv(f) for f in sorted(glob.glob('evidence/reports/day=*/monitoring_report.csv'))]).to_csv('evidence/monitoring_report.csv', index=False)"
endif

# ---------------------------------------------------------------- quality (basic level)

train-stats: ## data/train_stats.json of Topic 4 (the baseline the monitoring job uses)
	@mkdir -p $(DATA)
	. ./monitor.env; aws s3 cp "$$TRAIN_STATS_URI" $(DATA)/train_stats.json

calibrate: local-data train-stats ## thresholds with v1's scores of October-December 2024; then the config goes to S3
	$(PY) monitor/calibrate.py --trips $(DATA)/trips --train-stats $(DATA)/train_stats.json --zones monitor/config/taxi_zone_lookup.csv \
	  --cbd-zones monitor/config/cbd_zones.json --predictions $(or $(PREDICTIONS),evidence/scores/v1_2024-10-01_2025-01-01.parquet) \
	  --level $(or $(LEVEL),m-of-n) --out evidence
	cp evidence/calibration.csv observe/calibration.csv
	cp evidence/prediction_reference.json monitor/config/prediction_reference.json
	$(MAKE) config-up

features-list: ## where the features of each window are: Topic 4 (October - 24 January) and the runs of eta-train (February)
	. ./monitor.env; echo "Topic 4:"; aws s3 ls "s3://$$DATA_BUCKET/features/"; \
	 echo "eta-train runs (features/test of a run started with NewMonthManifest of February = February):"; \
	 aws s3 ls "s3://$$MODELS_BUCKET/pipelines/eta-train/runs/"

score: ## one offline scoring job: VERSION=v1 MODEL=s3://… FEATURES=s3://… FROM=… TO=…
	. ./monitor.env; $(SDK_PY) quality/launch.py --version $(VERSION) --model $(MODEL) --features $(FEATURES) --from $(FROM) --to $(TO) --wait

scores-down: ## copy the scores of every job into evidence/scores/
	. ./monitor.env; aws s3 sync s3://$$DATA_BUCKET/reports/quality/scores/ evidence/scores/

quality-sql: ## quality of the served predictions in Athena, FROM..TO
	. ./monitor.env; $(PY) quality/athena.py --from $(FROM) --to $(TO) --out evidence/quality/athena_$(FROM)_$(TO).csv

quality: ## slices of v1 (December - 24 January) and v1 / v2 / v3 on February with paired bootstrap
	$(PY) quality/compare.py slices --scores evidence/scores/v1_2024-12-01_2025-01-25.parquet --out evidence/quality
	$(PY) quality/compare.py versions --scores evidence/scores/v1_2025-02-01_2025-03-01.parquet \
	  evidence/scores/v2_2025-02-01_2025-03-01.parquet evidence/scores/v3_2025-02-01_2025-03-01.parquet --out evidence/quality

test-rule: ## require a match for ALARM and no match for OK; does not start training
	@set -eo pipefail; . ./monitor.env; \
	 account=$$(aws sts get-caller-identity --query Account --output text); \
	 pattern=$$(aws events describe-rule --name $(PREFIX)-eta-retrain --query EventPattern --output text); \
	 result() { \
	   event=$$(sed -e "s/111122223333/$$account/g" -e "s/tlc-eta-/$(PREFIX)-eta-/g" \
	     -e "s/YYYY-MM-DD/$$(date -u +%F)/g" "$$1"); \
	   aws events test-event-pattern --event-pattern "$$pattern" --event "$$event" --query Result --output text; \
	 }; \
	 alarm=$$(result events/alarm-state-change.json); \
	 ok=$$(result events/alarm-state-change-ok.json); \
	 mkdir -p evidence; \
	 printf 'ALARM=%s\nOK=%s\n' "$$alarm" "$$ok" | tee evidence/rule-check.txt; \
	 test "$$alarm" = True && test "$$ok" = False

# ---------------------------------------------------------------- logs and the incident

logs-errors: ## Logs Insights (SQL): answers by model_version and errors by type over the last 72 hours
	. ./monitor.env; $(PY) logs/run_query.py --query logs/errors_by_version.sql --log-group $$FRONT_LOG_GROUP --hours 72 --out evidence/logs-errors-by-version.csv

logs-cost: ## Logs Insights: GB-seconds and the calculated $ of the front from platform.report
	. ./monitor.env; $(PY) logs/run_query.py --query logs/front_cost.query --log-group $$FRONT_LOG_GROUP --hours 72 \
	  --price-gb-second $(or $(PRICE_GB_S),0.0000166667) --price-request $(or $(PRICE_REQ),0.0000002) --out evidence/logs-front-cost.csv

break-endpoint: ## the prepared incident: a broken model behind the endpoint
	. ./monitor.env; $(PY) incident/break_endpoint.py --endpoint $$ENDPOINT --models-bucket $$MODELS_BUCKET | tee evidence/incident.txt

rollback: ## the previous approved version through the CD path of Topic 7
	set -eo pipefail; . ./monitor.env; $(PY) incident/rollback.py --parameter $$ROLLBACK_PARAMETER --function $$CD_FUNCTION | tee -a evidence/incident.txt

# ---------------------------------------------------------------- evidence and cleanup

evidence: ## alarm history, detectors, metrics, CloudTrail, pipeline steps, the model package v3
	. ./monitor.env; PREFIX=$(PREFIX) bash scripts/evidence.sh

mask: ## replace your account number with 111122223333 in evidence/ and README.md
	$(PY) scripts/mask.py evidence README.md

leftovers: ## what is left after make down (every line: gone)
	@mkdir -p evidence
	@set -o pipefail; if test -f monitor.env; then . ./monitor.env; fi; \
	  $(PY) scripts/leftovers.py --prefix $(PREFIX) --endpoint "$${ENDPOINT:-$(PREFIX)-eta}" $(DETECTOR_CLEANUP) | tee evidence/leftovers.txt
