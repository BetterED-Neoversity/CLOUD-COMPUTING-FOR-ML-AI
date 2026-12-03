# Model package group `name("eta")` — what Topic 5 writes, what Topics 6–8 read

Owner: Topic 5 (stack `registry`, `steps/register.py`). Consumers: Topic 6 (deploys a version by ARN; ДЗ3 records the deployed version), Topic 7 (new versions through `ModelStep`, deploys through a CD Lambda), Topic 8 (rollback). Every name is `<name_prefix>-<name>`; the examples use the default `name_prefix = "tlc"`.

## Group

| Item | Value |
|---|---|
| Name | `name("eta")` → `tlc-eta` |
| Created by | Terraform, stack `registry` (`aws_sagemaker_model_package_group.eta`), tags `default_tags` with `component = "registry"` |
| Stack output | `model_package_group = { name, arn }` |
| Versions | `arn:aws:sagemaker:us-east-1:<account>:model-package/tlc-eta/<n>`; versions take the tags of the group (a versioned package has no tags of its own) |

## A version (`DescribeModelPackage`)

| Field | Value written by Topic 5 | Read by |
|---|---|---|
| `ModelApprovalStatus` | `Approved` for «current» (by the approver role), `PendingManualApproval` for the candidate | 6, 7 (CD only on Approved) |
| `ModelPackageDescription` | `current: <run>` or `candidate: <tuning job>/<trial>` | people |
| `InferenceSpecification.Containers[0].Image` | `<ecr>/tlc-prep@sha256:<digest>` of the ETA image (tag `eta-<version>`, built by Topic 5 on `tlc-prep:processing`) | 6 (endpoint), 7 (same image for new versions) |
| `InferenceSpecification.Containers[0].ModelDataUrl` | `s3://<models>/registry/<run>/model.tar.gz` (serving package: `model.skops`, `metadata.json`) | 6 |
| `InferenceSpecification.Containers[0].Environment` | `{"TLC_MODEL_FILE": "model.skops", "TLC_LOG_LEVEL": "INFO"}` | 6, 7 (copied to new versions) |
| `InferenceSpecification.SupportedContentTypes` / `SupportedResponseMIMETypes` | `["application/json"]` / `["application/json"]` | 6 |
| `InferenceSpecification.SupportedRealtimeInferenceInstanceTypes` | `["ml.t2.medium", "ml.m5.large"]` | 6 |
| `ModelMetrics.ModelQuality.Statistics` | `{ContentType: application/json, S3Uri: s3://<models>/<run>/evaluation.json}` — Topic 4's `evaluation.json` | 6, 7 (comparison with version 1, comes in Topic 7), ДЗ3 |
| `CustomerMetadataProperties` | below | 6, 7, 8 |

### `CustomerMetadataProperties` (all values are strings, as the API requires)

| Key | Value | Defined by |
|---|---|---|
| `hyperparameters` | key=value pairs of the training hyperparameters separated by spaces (`learning-rate=0.07 max-leaf-nodes=63`); a JSON string only by `registry.hyperparameters_format: json` | the course: Topics 6–8 read it |
| `dataset_manifest` | S3 key of the dataset version manifest (`curated/manifests/green/<version>.json`); several keys separated by spaces when the features used several versions | the course: Topics 6–8 read it |
| `model_sha256` | SHA256 (hex) of `model.skops` inside the serving package | Topic 5 |
| `package_sha256` | SHA256 (hex) of the serving `model.tar.gz` as uploaded | Topic 5 |
| `training_job_name` | the training job that produced the model | Topic 5 |
| `image_digest` | `sha256:…` of the image the training job ran on (`processing` for homework 2, `eta` for trials) | Topic 5 |
| `code_commit` | `git rev-parse HEAD` of the student's repository at packaging time (`unknown` outside git) | Topic 5 |
| `mlflow_run_id` | id of the MLflow run of this model (`none` when logging was off) | Topic 5 |
| `evaluation_verdict` | `pass` or `fail` of `evaluation.json` | Topic 5 |
| `features_version` | Topic 4's features version | Topic 5 |
| `source` | `sagemaker-training` or `external` (own model, ДЗ3) | Topic 5 |

The API limits (botocore model of `CreateModelPackage`): up to 50 keys, a key up to 128 and a value up to 256 characters, and the pattern `[\p{L}\p{Z}\p{N}_.:/=+\-@]*` — letters, digits, spaces and `_.:/=+-@`. A JSON string has `{`, `}`, `"` and `,`, so `hyperparameters` is written as `key=value` pairs separated by spaces (`registry.hyperparameters_format: kv`, the default) and `dataset_manifest` is one S3 key; a JSON list of keys would break the pattern, so a version trained on several dataset versions lists them as keys separated by spaces. Topic 7 reads both forms of `hyperparameters`.

## ETA image (`image/`): serving container and training image of the trials

| Item | Value |
|---|---|
| Start | SageMaker runs `docker run <image> serve` for an endpoint (port 8080) and `docker run <image> train` for a training job (the SDK driver in the channel `sm_drivers`) |
| `GET /ping` | 200 when the model is loaded |
| `POST /invocations` | `Content-Type: application/json`, body `{"instances": [{<feature>: <value>, …}, …]}` with the 13 features of Topic 4's `train.py` (`FEATURES`); missing numeric features are NaN |
| Response | `{"predictions": [<minutes>, …], "model_sha256": "<hex>", "model_version": "<training job name>", "model_package_arn": "<value of TLC_MODEL_PACKAGE_ARN or empty>"}` |
| Environment | `TLC_MODEL_PACKAGE_ARN` (optional, set by Topic 6 in CreateModel and by Topic 7's CD); `TLC_ALLOW_JOBLIB=1` (optional, see below); `TLC_LOG_LEVEL`. The SHA256 check reads `metadata.json` inside the package, so no environment variable switches it off |
| Limit | at most 1 000 instances per request (serverless payload limit 4 MB) |
| Model file | `model.skops` (trusted types checked); `model.joblib` only with `TLC_ALLOW_JOBLIB=1` |

## Event for Topic 7

Every change of `ModelApprovalStatus` emits «SageMaker Model Package State Change» on the default bus (`source = aws.sagemaker`, `detail.ModelPackageGroupName`, `detail.ModelApprovalStatus`). Topic 5 shows it in CloudTrail Event history (`UpdateModelPackage`) and leaves the rule to Topic 7.
