"""The model of a registered version, loaded locally: InferenceSpec of the SageMaker Python SDK v3.

The serving container of the ETA image runs the same steps on the endpoint; here they run in your
Python process, for the offline comparison of versions and for a check before a deploy:

    load(model_dir)   model.skops (trusted types only) or model.joblib (only with allow_joblib),
                      SHA256 checked against metadata.json when it carries one
    invoke(input)     {"instances": [{13 features}, ...]} -> {"predictions": [minutes, ...]}

The encoding of the features is Topic 4's to_matrix (jobs/train.py), the one the model saw in training.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
JOBS = HERE.parent / "jobs"  # features.py and train.py of Topic 4, copied into this folder


def to_matrix():
    sys.path.insert(0, str(JOBS))
    import train  # Topic 4, jobs/train.py

    return train.to_matrix


# Besides scikit-learn and numpy, the serving image trusts functools.partial
# (image/eta_inference.py, TRUSTED_TYPES): a gradient boosting model holds one.
EXTRA_TRUSTED = {"functools.partial"}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ModelFileError(RuntimeError):
    pass


def load_model(model_dir, allow_joblib=False):
    model_dir = Path(model_dir)
    meta_path = model_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    skops_file, joblib_file = model_dir / "model.skops", model_dir / "model.joblib"
    if skops_file.exists():
        path = skops_file
    elif joblib_file.exists() and allow_joblib:
        path = joblib_file
    elif joblib_file.exists():
        raise ModelFileError(f"{joblib_file} is a pickle: load it only from a source you trust (allow_joblib=True)")
    else:
        raise ModelFileError(f"no model.skops or model.joblib in {model_dir}")
    flat, nested = meta.get("model_sha256"), meta.get("sha256")  # the package step writes both; a nested dict has the file name as key
    expected = flat or (nested.get("model.skops") if isinstance(nested, dict) else nested)
    if expected and sha256(path) != expected:
        raise ModelFileError(f"SHA256 of {path.name} differs from metadata.json: the file is not the registered one")
    if path.suffix == ".skops":
        import skops.io as sio

        untrusted = sio.get_untrusted_types(file=str(path))
        unknown = [t for t in untrusted if not t.startswith(("sklearn.", "numpy.")) and t not in EXTRA_TRUSTED]
        if unknown:
            raise ModelFileError(f"model.skops holds types outside scikit-learn and numpy: {unknown}")
        return sio.load(str(path), trusted=untrusted)
    import joblib

    return joblib.load(path)


def make_spec(allow_joblib=False, model_dir=None):
    """An InferenceSpec subclass; imported lazily so that the rest works without the SDK.

    In SDK 3.25.0 Mode.IN_PROCESS calls load(model_dir=None): the spec keeps its own folder.
    """
    from sagemaker.serve.spec.inference_spec import InferenceSpec
    import pandas as pd

    encode = to_matrix()

    class EtaSpec(InferenceSpec):
        def load(self, model_dir):
            return load_model(model_dir or self.model_dir, allow_joblib=allow_joblib)

        def invoke(self, input_object, model):
            frame = pd.DataFrame(input_object["instances"])
            return {"predictions": [float(v) for v in model.predict(encode(frame))]}

    spec = EtaSpec()
    spec.model_dir = model_dir
    return spec


def in_process(model_dir, sample, allow_joblib=False):
    """ModelBuilder in Mode.IN_PROCESS: a local endpoint in this process, nothing in AWS.

    The SDK still wants a role ARN and an S3 URL to fill its settings; without them it would
    call STS and IAM. Both are placeholders here and are never used.
    """
    import logging

    from sagemaker.serve.builder.schema_builder import SchemaBuilder
    from sagemaker.serve.mode.function_pointers import Mode
    from sagemaker.serve.model_builder import ModelBuilder

    os.environ.setdefault("SAGEMAKER_VALIDATE_ROLE", "false")
    spec = make_spec(allow_joblib, model_dir)
    builder = ModelBuilder(inference_spec=spec, schema_builder=SchemaBuilder(sample, spec.invoke(sample, spec.load(model_dir))),
                           model_path=str(model_dir), mode=Mode.IN_PROCESS, log_level=logging.WARNING,
                           role_arn="arn:aws:iam::111122223333:role/local-only", s3_model_data_url="s3://local-only/model/")
    builder.build()
    return builder.deploy()
