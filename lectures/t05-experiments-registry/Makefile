# Topic 5 lab: MLflow App, tuning on Spot, Model Registry. Stack registry.
# Run every target from this folder. Targets marked [AWS] call your account; the others are local.
export AWS_REGION ?= us-east-1
VERSION ?= 0.2.0
PYTHON  ?= ../../.venv/bin/python
TF      := terraform -chdir=registry
BASE    := tlc-prep:processing-$(VERSION)
IMAGE   := tlc-prep:eta-$(VERSION)
WHICH   ?= candidate
# The nick and the prefix come from registry/terraform.tfvars (written by make init), so every
# target and every new terminal tags and names resources the same way.
TFVARS  := registry/terraform.tfvars
SHARED_APP ?= tlc-platform-mlflow
PLATFORM_VALUE ?= ../../scripts/platform_value.sh
export TLC_OWNER       ?= $(shell sed -n 's/^owner *= *"\(.*\)"/\1/p' $(TFVARS) 2>/dev/null)
export TLC_NAME_PREFIX ?= $(or $(shell sed -n 's/^name_prefix *= *"\(.*\)"/\1/p' $(TFVARS) 2>/dev/null),tlc)

.PHONY: help preflight init plan up env image ui log-current tune collect evaluate package register approve versions \
        approve-as-trainer trail inprocess serve-local report leftovers restore-checkpoint test mask down

help:
	@grep -E '^[a-z0-9-]+:.*## ' Makefile | sed 's/:.*## /\t/'

preflight: ## versions, who you are, the Spot quota of the trials (1 or more is enough) and how busy it is [AWS]
	@terraform version | head -1
	@docker version --format 'docker {{.Server.Version}}'
	@$(PYTHON) -c "import importlib.metadata as m; print('sagemaker', m.version('sagemaker'), '| mlflow', m.version('mlflow'), '| skops', m.version('skops'))"
	@aws sts get-caller-identity --query Arn --output text
	@echo "owner=$${TLC_OWNER:-<not set: make init OWNER=...>} prefix=$(TLC_NAME_PREFIX)"
	@aws service-quotas list-service-quotas --service-code sagemaker \
	  --query "Quotas[?QuotaName=='ml.m5.large for spot training job usage'].[QuotaName,Value]" --output text
	@echo "training jobs running in the account now (the group shares the quota): $$(aws sagemaker list-training-jobs \
	  --status-equals InProgress --query 'TrainingJobSummaries[].TrainingJobName' --output text | wc -w | tr -d ' ')"

init: ## backend.hcl and terraform.tfvars from core of Topic 2; in the course account it adds the platform's boundary itself; then terraform init [AWS]
	@test -n "$(OWNER)" || { echo "set OWNER (your nick), e.g. make init OWNER=student"; exit 1; }
	@test -f ../../homework/dz1-iac-containers/core/backend.hcl || { echo "../../homework/dz1-iac-containers/core/backend.hcl is missing: finish homework 1 (make bootstrap, make up in ../../homework/dz1-iac-containers)"; exit 1; }
	@test ! -f $(TFVARS) || test -n "$(FORCE)" || { echo "$(TFVARS) exists; FORCE=1 to rewrite it"; exit 1; }
	sed 's#key *=.*#key = "registry/terraform.tfstate"#' ../../homework/dz1-iac-containers/core/backend.hcl > registry/backend.hcl
	@B=$$($(PLATFORM_VALUE) boundary) || exit 1; \
	  { printf 'owner        = "%s"\nstate_bucket = "%s"\nname_prefix  = "%s"\n' "$(OWNER)" \
	    "$$(sed -n 's/^bucket *= *"\(.*\)"/\1/p' registry/backend.hcl)" "$${TLC_NAME_PREFIX:-tlc}"; \
	  if [ -n "$$B" ]; then printf 'permissions_boundary_arn = "%s"\nmanage_account_level = false\n' "$$B"; fi; } > $(TFVARS)
	@# The course account has one MLflow App for everyone (made by the platform); your own account has none.
	@A=$$(aws sagemaker list-mlflow-apps --query "Summaries[?Name=='$(SHARED_APP)'].Arn | [0]" --output text); \
	  test "$$A" = None || test -z "$$A" || printf 'mlflow_app_arn = "%s"\n' "$$A" >> $(TFVARS)
	$(TF) fmt terraform.tfvars > /dev/null
	cat registry/backend.hcl registry/terraform.tfvars
	$(TF) init -backend-config=backend.hcl

plan: ## save a plan of the stack registry into registry/tfplan and print it [AWS]
	mkdir -p evidence
	$(TF) plan -out=tfplan | tee evidence/terraform-plan-registry.txt

up: ## apply the saved plan: group, roles, your own MLflow App only outside the course account (2-3 min) [AWS]
	$(TF) apply tfplan

env: ## print the buckets, roles and the MLflow App from the stack outputs
	@$(TF) output -json | $(PYTHON) -c "import json,sys; o={k:v['value'] for k,v in json.load(sys.stdin).items()}; \
	  [print(f'export {k.upper()}={o[k]}') for k in ('data_bucket','models_bucket','job_role_arn','mlflow_app_arn')]; \
	  print('export APPROVER_ROLE_ARN=' + o['roles']['approver']); print('export TRAINER_ROLE_ARN=' + o['roles']['trainer'])"

image: ## build the ETA image (trials and endpoints), push tlc-prep:eta-<version>, print the digest [AWS]
	docker buildx build --platform linux/amd64 --provenance=false --target processing -t $(BASE) --load ../t02-iac-containers/tlc-prep
	docker buildx build --platform linux/amd64 --provenance=false --build-arg BASE_IMAGE=$(BASE) -t $(IMAGE) --load image
	$(eval REPO := $(shell $(TF) output -raw ecr_repository_url))
	aws ecr get-login-password | docker login --username AWS --password-stdin $(firstword $(subst /, ,$(REPO)))
	docker tag $(IMAGE) $(REPO):eta-$(VERSION)
	@# tags in ECR are immutable: a second make image keeps the image already pushed with this tag
	docker push $(REPO):eta-$(VERSION) || { aws ecr describe-images --repository-name $(lastword $(subst /, ,$(REPO))) \
	  --image-ids imageTag=eta-$(VERSION) > /dev/null && echo "eta-$(VERSION) is already in ECR: make tune uses that image"; }
	mkdir -p evidence
	aws ecr describe-images --repository-name $(lastword $(subst /, ,$(REPO))) --image-ids imageTag=eta-$(VERSION) \
	  --query 'imageDetails[0].{digest:imageDigest,bytes:imageSizeInBytes}' --output json | tee evidence/ecr-eta-image.json

ui: ## step 0: a one-time link to the MLflow UI (open it within 5 minutes) [AWS]
	$(PYTHON) -m steps.mlflow_ui

log-current: ## step 1: the homework 2 model as the MLflow run «current» [AWS]
	$(PYTHON) -m steps.log_current

tune: ## step 2: AMT on Spot, each trial a child MLflow run; TRIALS=4 PARALLEL=1 (short run: TRIALS=2), ON_DEMAND=1 without Spot [AWS]
	$(PYTHON) -m steps.tune $(if $(TRIALS),--trials $(TRIALS)) $(if $(PARALLEL),--parallel $(PARALLEL)) $(if $(ON_DEMAND),--on-demand)

collect: ## step 2 if the terminal closed: record the trials; TUNING_JOB=<name> [PARENT=<run id>] [AWS]
	@test -n "$(TUNING_JOB)" || { echo "set TUNING_JOB (printed by make tune, or evidence/jobs.json → tuning_started)"; exit 1; }
	$(PYTHON) -m steps.tune --collect $(TUNING_JOB) $(if $(PARENT),--parent-run-id $(PARENT))

evaluate: ## step 3: Topic 4's evaluation job for the best trial; TRIAL=<job> for another [AWS]
	$(PYTHON) -m steps.evaluate_best $(if $(TRIAL),--trial $(TRIAL))

package: ## step 4a: serving package (skops + SHA256); WHICH=current|candidate [AWS]
	$(PYTHON) -m steps.package --which $(WHICH)

register: ## step 4b: a version in the group, PendingManualApproval; WHICH=current|candidate [AWS]
	$(PYTHON) -m steps.register --which $(WHICH)

approve: ## step 4c: the approver role sets a status; APPROVE=current (default)|candidate, STATUS=Approved|Rejected, STAGE=staging [AWS]
	$(PYTHON) -m steps.approve --which $(or $(APPROVE),current) --as approver --status $(or $(STATUS),Approved) $(if $(STAGE),--stage $(STAGE))

approve-as-trainer: ## step 4c: try to approve the candidate as the trainer (expect AccessDenied) [AWS]
	$(PYTHON) -m steps.approve --which candidate --as trainer

versions: ## the versions of your group and their status [AWS]
	aws sagemaker list-model-packages --model-package-group-name $$($(TF) output -json model_package_group | $(PYTHON) -c "import json,sys; print(json.load(sys.stdin)['name'])") \
	  --query 'ModelPackageSummaryList[].[ModelPackageVersion,ModelApprovalStatus]' --output text

trail: ## step 5: CreateModelPackage and UpdateModelPackage in CloudTrail Event history [AWS]
	$(PYTHON) -m steps.trail

inprocess: ## step 6: the version's package through InferenceSpec in Mode.IN_PROCESS; WHICH=candidate [AWS: download]
	$(PYTHON) -m steps.inprocess --which $(WHICH)

serve-local: ## step 6: the ETA image as an endpoint on localhost:8080 with data/package-$(WHICH)/model
	@test -f data/package-$(WHICH)/model/metadata.json || { echo "no package: run make inprocess WHICH=$(WHICH) first"; exit 1; }
	-docker rm -f tlc-eta-local >/dev/null 2>&1
	docker run -d --name tlc-eta-local --platform linux/amd64 -p 8080:8080 \
	  -v "$(CURDIR)/data/package-$(WHICH)/model:/opt/ml/model:ro" $(IMAGE) serve
	@for i in $$(seq 1 60); do curl -sf localhost:8080/ping >/dev/null && break; sleep 1; done; \
	  curl -sf localhost:8080/ping >/dev/null || { docker logs tlc-eta-local; docker rm -f tlc-eta-local; exit 1; }
	curl -sf -X POST localhost:8080/invocations -H 'Content-Type: application/json' -d @spec/sample.json -o evidence/serve-local.json; \
	  rc=$$?; cat evidence/serve-local.json; echo; docker logs tlc-eta-local; docker rm -f tlc-eta-local >/dev/null; exit $$rc

report: ## step 7: cost.md of the trials and the evaluation job [AWS]
	$(PYTHON) -m steps.report

leftovers: ## nothing running: tuning, training, processing jobs, tracking servers; your App, if you made one [AWS]
	scripts/leftovers.sh | tee evidence/leftovers.txt

restore-checkpoint: ## the reference homework 2 state of the course account, if yours failed [AWS]
	CHECKPOINT_URI=$(CHECKPOINT_URI) scripts/restore_checkpoint.sh

test: ## pytest and terraform fmt/validate/test without AWS (the first run downloads the provider)
	$(PYTHON) -m pytest -q tests
	terraform -chdir=registry fmt -check -recursive
	terraform -chdir=registry init -backend=false -input=false >/dev/null
	terraform -chdir=registry validate
	terraform -chdir=registry test

mask: ## a copy of evidence/ and cost.md with 111122223333 for your account, in evidence-masked/ [AWS: reads the account]
	@A=$$(aws sts get-caller-identity --query Account --output text); test -n "$$A" || exit 1; \
	rm -rf evidence-masked && cp -R evidence evidence-masked && cp cost.md evidence-masked/ 2>/dev/null; \
	find evidence-masked -type f ! -name '*.png' -exec perl -pi -e "s/\\b$$A\\b/111122223333/g" {} +; \
	! grep -rl "$$A" evidence-masked && echo "evidence-masked/ has no account number; evidence/ is unchanged (Topics 6-8 read it)"

down: ## only at the end of the final project: destroy the stack registry (the group, and your own App if the stack made it) [AWS]
	@echo "The group $${TLC_NAME_PREFIX:-tlc}-eta is needed by homework 3 and Topics 6-8. Type the prefix to destroy:"; \
	read answer; test "$$answer" = "$${TLC_NAME_PREFIX:-tlc}" || { echo "kept"; exit 1; }
	$(PYTHON) -m steps.cleanup_versions
	$(TF) destroy -auto-approve
