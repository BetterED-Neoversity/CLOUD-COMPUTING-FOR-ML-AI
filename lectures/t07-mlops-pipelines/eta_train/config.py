"""The config of the pipeline: out/config.json.

`make config` writes it from `terraform output -json pipeline_config` (names, buckets,
roles, images); `make v1-config` adds what v1 in the registry says (hyperparameters,
serving container, MAE threshold). Nothing in it is a secret.
"""
import json
import os

REQUIRED = ("region", "owner", "name_prefix", "pipeline_name", "pipeline_role_arn", "job_role_arn",
            "data_bucket", "models_bucket", "processing_image_uri", "model_package_group")
# Homework 2 keeps the jobs of Topic 4 in its own folder; the pipeline runs the same files.
DEFAULTS = {"jobs_dir": "../../homework/dz2-sagemaker-training/jobs", "mae_threshold": 100.0, "hyperparameters": {}}


def load(path):
    with open(path, encoding="utf-8") as f:
        config = {**DEFAULTS, **json.load(f)}
    missing = [k for k in REQUIRED if not config.get(k)]
    if missing:
        raise SystemExit(f"{path}: missing {', '.join(missing)}. Run make config.")
    config.setdefault("inference_image_uri", config["processing_image_uri"])
    config["jobs_dir"] = os.path.abspath(config["jobs_dir"])
    return config


def save(path, config):
    stored = dict(config)
    stored["jobs_dir"] = os.path.relpath(config["jobs_dir"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(stored, f, indent=2, ensure_ascii=False)
