"""The config of the pipeline: out/config.json.

`make start` writes it from `terraform output pipeline_config` of the stack pipeline (names, buckets,
roles, images). Nothing in it is a secret. In homework 4 the pipeline eta-train is a stub, so the jobs
are the files of pipeline_jobs/, not the jobs of homework 2.
"""
import json
import os

REQUIRED = ("region", "owner", "name_prefix", "pipeline_name", "pipeline_role_arn", "job_role_arn",
            "data_bucket", "models_bucket", "processing_image_uri", "model_package_group")
DEFAULTS = {"jobs_dir": "pipeline_jobs", "mae_threshold": 100.0, "hyperparameters": {}}


def load(path):
    with open(path, encoding="utf-8") as f:
        config = {**DEFAULTS, **json.load(f)}
    missing = [k for k in REQUIRED if not config.get(k)]
    if missing:
        raise SystemExit(f"{path}: missing {', '.join(missing)}. Run make start.")
    config.setdefault("inference_image_uri", config["processing_image_uri"])
    config["jobs_dir"] = os.path.abspath(config["jobs_dir"])
    return config


def save(path, config):
    stored = dict(config)
    stored["jobs_dir"] = os.path.relpath(config["jobs_dir"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(stored, f, indent=2, ensure_ascii=False)
