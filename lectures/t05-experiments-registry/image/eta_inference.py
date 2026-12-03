"""Load the ETA model safely and predict trip duration: one module for every place that serves it.

Used by
- image/server.py, the HTTP server of the ETA image (SageMaker endpoints of Topic 6);
- spec/eta_spec.py, the InferenceSpec of the SDK for Mode.IN_PROCESS;
- steps/package.py, which writes the package and checks that it loads.

It needs only numpy, pandas, scikit-learn and skops: no SageMaker SDK inside the container.

A serving model.tar.gz holds
    model.skops      the regressor, saved with skops (no pickle)
    metadata.json    features, encoding, sha256 of model.skops, training job, versions
"""
import hashlib
import json
import logging
import math
import os

import numpy as np
import pandas as pd

log = logging.getLogger("eta")

# Types that a HistGradientBoostingRegressor of scikit-learn needs besides the ones skops trusts
# by default. Found with skops.io.get_untrusted_types on a model of train.py (scikit-learn 1.9.1).
# A file that asks for any other type is refused: that is the point of skops.
# The image is built in step 0 and stays in ECR: the list ships ready, the lab checks it in step 4.
TRUSTED_TYPES = [
    "functools.partial",
    "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
    "sklearn.utils.validation.check_array",
]
MAX_INSTANCES = 1000


class ModelRefused(Exception):
    """The model file does not match its hash or asks for code we do not trust."""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load(model_dir, allow_joblib=None):
    """Return (model, metadata). The hash comes from metadata.json inside the package, so the
    environment of an endpoint cannot switch the check off."""
    with open(os.path.join(model_dir, "metadata.json"), encoding="utf-8") as f:
        meta = json.load(f)
    skops_path = os.path.join(model_dir, "model.skops")
    if os.path.exists(skops_path):
        # Topic 5 writes both forms; a package from elsewhere may carry only the top-level key.
        sha = meta.get("sha256")
        expected = meta.get("model_sha256") or (sha.get("model.skops") if isinstance(sha, dict) else sha)
        actual = sha256_file(skops_path)
        if expected != actual:
            raise ModelRefused(f"model.skops has sha256 {actual}, metadata.json says {expected}")
        import skops.io as sio
        untrusted = [t for t in sio.get_untrusted_types(file=skops_path) if t not in TRUSTED_TYPES]
        if untrusted:
            raise ModelRefused(f"model.skops asks for types that are not trusted: {untrusted}")
        model = sio.load(skops_path, trusted=TRUSTED_TYPES)
        meta["model_sha256"] = actual
        return model, meta

    # A raw training output of Topic 4 or 7: joblib is pickle and runs code while it loads.
    if allow_joblib is None:
        allow_joblib = os.environ.get("TLC_ALLOW_JOBLIB") == "1"
    if not allow_joblib:
        raise ModelRefused("no model.skops in the package; joblib is refused unless TLC_ALLOW_JOBLIB=1")
    import joblib
    path = os.path.join(model_dir, "model.joblib")
    log.warning("loading model.joblib (pickle): only for packages from your own training jobs")
    meta["model_sha256"] = sha256_file(path)
    return joblib.load(path), meta


def to_matrix(rows, meta):
    """The encoding of Topic 4's train.py, driven by the model's metadata: booleans as 0/1,
    boroughs as fixed codes, missing features as NaN."""
    df = pd.DataFrame(rows)
    x = pd.DataFrame(index=df.index)
    for col in meta["features"]:
        if col in meta["categorical"]:
            values = df[col] if col in df else pd.Series([None] * len(df), index=df.index)
            x[col] = pd.Categorical(values, categories=meta["boroughs"]).codes.astype("float64")
        elif col in df:
            x[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        else:
            x[col] = np.nan
    return x


def parse(body):
    """Request body → list of instances. Accepts {"instances": [...]} or a bare list."""
    payload = json.loads(body) if isinstance(body, (bytes, str)) else body
    rows = payload.get("instances") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError('expected {"instances": [{<feature>: <value>, ...}, ...]}')
    if len(rows) > MAX_INSTANCES:
        raise ValueError(f"at most {MAX_INSTANCES} instances per request, got {len(rows)}")
    return rows


def predict(model, meta, rows):
    """Minutes for each instance, rounded to 0.01, with the identity of the model."""
    minutes = model.predict(to_matrix(rows, meta))
    return {
        "predictions": [None if math.isnan(v) else round(float(v), 2) for v in minutes],
        "model_sha256": meta.get("model_sha256"),
        "model_version": meta.get("training_job_name"),
        "model_package_arn": os.environ.get("TLC_MODEL_PACKAGE_ARN", ""),
    }
