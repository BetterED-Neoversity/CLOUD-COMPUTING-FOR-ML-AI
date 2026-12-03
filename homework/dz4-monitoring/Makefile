# Homework 4: run from homework/dz4-monitoring/ of your copy of the course repository.
# Offline targets (test, local-*) need no AWS account; the others work in your account.
# `make start` prepares what homework 4 builds on, so the practicums of Topics 7 and 8 are not a precondition.
SHELL      := /bin/bash
PY         ?= ../../.venv/bin/python
SDK_PY     ?= $(PY)
TF         := terraform -chdir=observe
CORE       := ../dz1-iac-containers/core
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
# The nick, the prefix and the boundary come from core/terraform.tfvars (homework 1), a variable you export wins.
tfv         = $(shell sed -n 's/^$(1) *= *"\(.*\)"/\1/p' $(CORE)/terraform.tfvars 2>/dev/null)
OWNER      ?= $(or $(call tfv,owner),$(TLC_OWNER))
PREFIX     ?= $(or $(call tfv,name_prefix),$(TLC_NAME_PREFIX),tlc)
BOUNDARY   ?= $(or $(call tfv,permissions_boundary_arn),$(PERMISSIONS_BOUNDARY_ARN),$(TLC_BOUNDARY_ARN))
DATA       := data
comma      := ,
START      ?= 2025-01-03
TLC        := https://d37ci6vzurychx.cloudfront.net
REPLAY_SCHEDULE ?= ../dz3-deployment-inference/evidence/replay_schedule.json

export TF_PLUGIN_CACHE_DIR ?= $(HOME)/.terraform.d/plugin-cache
export AWS_REGION ?= us-east-1
export AWS_PAGER :=
# tlc_prep/ of this folder holds naming.py of the course library; eta_train/ is the pipeline of the stub eta-train
export PYTHONPATH := $(CURDIR)$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: help test check-autonomy zones local-data local-calibrate local-monitor start start-check env tfvars init plan up down \
        config-up pipeline-definition pipeline run-monitor schedule-time exclusions report test-rule logs-errors mask leftovers zip

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | expand -t 22

# ---------------------------------------------------------------- offline

test: check-autonomy ## unit tests, terraform fmt, validate and test of both stacks with a mock provider; no AWS
	PYTHONPATH=.:scripts $(PY) -m unittest discover -s tests -v
	@mkdir -p $(TF_PLUGIN_CACHE_DIR)
	terraform fmt -check -recursive observe pipeline
	@set -e; \
	  test_dir=$$(mktemp -d); trap 'rm -rf "$$test_dir"' EXIT; \
	  mkdir "$$test_dir/observe" "$$test_dir/pipeline"; \
	  cp -R observe/*.tf observe/*.csv observe/.terraform.lock.hcl observe/policies observe/tests "$$test_dir/observe/"; \
	  cp -R pipeline/*.tf pipeline/.terraform.lock.hcl pipeline/policies pipeline/tests "$$test_dir/pipeline/"; \
	  cp -R events "$$test_dir/"; \
	  for stack in observe pipeline; do \
	    sed '/^  backend "s3" {}$$/d' $$stack/versions.tf > "$$test_dir/$$stack/versions.tf"; \
	    terraform -chdir="$$test_dir/$$stack" init -backend=false -input=false >/dev/null; \
	    terraform -chdir="$$test_dir/$$stack" validate; \
	    terraform -chdir="$$test_dir/$$stack" test; \
	  done

check-autonomy: ## nothing in this folder reads a lecture folder
	@! grep -rnE 'lectures[/]|[.][.]/t[0-9][0-9]-' --include='*.py' --include='*.tf' --include='Makefile' --include='*.sh' . \
	  --exclude-dir=.terraform --exclude-dir=tests --exclude-dir=.venv || { echo "a lecture folder is read from here"; exit 1; }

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

# ---------------------------------------------------------------- what homework 4 builds on

start: ## prepare what the practicums of Topics 7 and 8 leave: the stack pipeline, a stub eta-train, the baseline, monitor.env (CHAIN=1 runs the command of homework 2 or 3 that makes what is missing) [AWS]
	$(PY) scripts/start.py $(if $(filter 1,$(CHAIN)),--chain)

start-check: ## what start would find and what is missing; changes nothing [AWS: reads]
	$(PY) scripts/start.py --check

env: ## monitor.env again, for example with another baseline: make env TRAIN_STATS_URI=s3://<data bucket>/features/<version>/train_stats.json; then source monitor.env [AWS: reads]
	$(PY) scripts/make_env.py --out monitor.env $(if $(TRAIN_STATS_URI),--train-stats-uri $(TRAIN_STATS_URI))
	@cat monitor.env

# ---------------------------------------------------------------- the stack observe

tfvars: ## observe/terraform.tfvars and observe/backend.hcl (ALERT_EMAIL; the nick, prefix and boundary come from core)
	@test -n "$(OWNER)" || { echo "no nick: finish homework 1 (core/terraform.tfvars has it) or export TLC_OWNER=<your nick>"; exit 1; }
	@test -f $(CORE)/backend.hcl || { echo "$(CORE)/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../dz1-iac-containers)"; exit 1; }
	@test ! -f observe/terraform.tfvars || test "$(FORCE)" = 1 -o "$(FORCE)" = yes || { echo "observe/terraform.tfvars exists: edit it, or rewrite it with make tfvars FORCE=yes"; exit 1; }
	sed 's#key *= *".*"#key = "observe/terraform.tfstate"#' $(CORE)/backend.hcl > observe/backend.hcl
	@bucket=$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' $(CORE)/backend.hcl); \
	B="$(BOUNDARY)"; test -n "$$B" || B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	end=$$($(PY) -c "import datetime as d; print((d.datetime.now(d.timezone.utc)+d.timedelta(days=14)).strftime('%Y-%m-%dT00:00:00Z'))"); \
	{ echo "owner                = \"$(OWNER)\""; echo "name_prefix          = \"$(PREFIX)\""; echo "state_bucket         = \"$$bucket\""; \
	  echo "monitor_schedule_end = \"$$end\""; \
	  test -z "$(ALERT_EMAIL)" || echo "alert_email          = \"$(ALERT_EMAIL)\""; \
	  test -z "$$B" || { echo "permissions_boundary_arn = \"$$B\""; echo "manage_account_level     = false"; }; } > observe/terraform.tfvars
	@cat observe/terraform.tfvars

init: ## connect the stack to the state bucket of core
	$(TF) init -backend-config=backend.hcl -input=false

plan: ## save the plan into observe/tfplan and evidence/plan.txt
	@mkdir -p evidence
	$(TF) plan -out=tfplan -input=false
	$(TF) show -no-color tfplan > evidence/plan.txt

up: ## apply the saved plan
	$(TF) apply -input=false tfplan

down: ## delete what homework 4 and make start created: the monitoring pipeline, the incident leftovers, the stack observe, the stub eta-train and the stack pipeline
	-$(SDK_PY) -c "import boto3; boto3.client('sagemaker').delete_pipeline(PipelineName='$(PREFIX)-eta-monitor')" 2>/dev/null
	-$(PY) incident/cleanup.py --prefix $(PREFIX)
	$(TF) destroy -input=false -auto-approve
	$(PY) scripts/teardown.py --prefix $(PREFIX)
	$(MAKE) leftovers DETECTOR_CLEANUP=--delete-detector

# ---------------------------------------------------------------- the monitoring pipeline

config-up: zones ## upload the job code and monitor/config/ (thresholds, CBD zones, zone lookup)
	cp observe/calibration.csv monitor/config/calibration.csv
	. ./monitor.env; aws s3 cp monitor/monitor.py s3://$$MODELS_BUCKET/code/monitor/monitor.py && \
	  aws s3 sync --delete monitor/config/ s3://$$DATA_BUCKET/reports/monitoring/config/

pipeline-definition: ## the pipeline definition JSON from monitor.env (make start writes it)
	@mkdir -p evidence
	@test -f monitor.env || { echo "monitor.env is missing: make start writes it (needs AWS). Offline, the finished definition is checkpoint/monitor-pipeline.json"; exit 1; }
	. ./monitor.env; $(SDK_PY) monitor/pipeline.py --definition > evidence/monitor-pipeline.json

pipeline: config-up ## create or update the pipeline name("eta-monitor") with tags component = monitor
	. ./monitor.env; $(SDK_PY) monitor/pipeline.py --upsert

run-monitor: ## one execution now; DAY=2024-12-30 on the first day after the switch to January
	. ./monitor.env; aws sagemaker start-pipeline-execution --pipeline-name $$MONITOR_PIPELINE \
	  $(if $(DAY),--pipeline-parameters Name=Day$(comma)Value=$(DAY),) --query PipelineExecutionArn --output text

schedule-time: ## optional: the cron of the daily schedule, 30 minutes after the replay day boundary (needs the replay history of homework 3)
	@test -f $(REPLAY_SCHEDULE) || { echo "$(REPLAY_SCHEDULE) is missing: it is the replay history of homework 3 (make replay-schedule there); the daily schedule is optional"; exit 1; }
	@$(PY) -c "import json,datetime as d; s=json.load(open('$(REPLAY_SCHEDULE)'))[-1]; t=d.datetime.fromisoformat(s['set_at'].replace('Z','+00:00'))+d.timedelta(minutes=30); print(f'monitor_schedule = \"cron({t.minute} {t.hour} * * ? *)\"')"

exclusions: ## optional: observe/anomaly-detector.json, the holidays the replay of homework 3 really reproduced
	@test -f $(REPLAY_SCHEDULE) || { echo "$(REPLAY_SCHEDULE) is missing: it is the replay history of homework 3 (make replay-schedule there)"; exit 1; }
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

logs-errors: ## Logs Insights (SQL): answers by model_version and errors by type over the last 72 hours (extra level)
	. ./monitor.env; $(PY) logs/run_query.py --query logs/errors_by_version.sql --log-group $$FRONT_LOG_GROUP --hours 72 --out evidence/logs-errors-by-version.csv

# ---------------------------------------------------------------- evidence and cleanup

mask: ## replace your account number with 111122223333 in evidence/ and README.md
	$(PY) scripts/mask.py evidence README.md

leftovers: ## what is left after make down (every line: gone); the stack pipeline made by Topic 7 shows as EXISTS until you remove it there
	@mkdir -p evidence
	@set -o pipefail; if test -f monitor.env; then . ./monitor.env; fi; \
	  { $(PY) scripts/leftovers.py --prefix $(PREFIX) --endpoint "$${ENDPOINT:-$(PREFIX)-eta}" $(DETECTOR_CLEANUP); \
	    $(PY) scripts/teardown.py --prefix $(PREFIX) --leftovers; } | tee evidence/leftovers.txt

zip: ## hw4-evidence.zip for the LMS (not committed)
	rm -f hw4-evidence.zip && zip -r hw4-evidence.zip evidence README.md -x "evidence/reports/*" "evidence/scores/*.parquet"
