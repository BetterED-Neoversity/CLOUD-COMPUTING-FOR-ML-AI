"""Packaging inside the ETA image: a training model.tar.gz (model.joblib) → a serving package (model.skops).

    python eta_package.py --model-tar /opt/ml/processing/input/model/model.tar.gz --out /opt/ml/processing/output/package

Two callers use it: the lab step `steps/package.py` (on the student's machine) and the step «Package»
of the pipeline of Topic 7 (a Processing job on this image, before «Register»). joblib is loaded once,
here, where the file comes from our own training job; from then on only model.skops travels. The package
is checked by loading it with eta_inference.py, the code of the endpoint, before it is returned.
"""
import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eta_inference  # noqa: E402


def sha256_bytes(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_package(training_tar, out_dir, extra=None):
    """training model.tar.gz → <out_dir>/model.tar.gz for serving. Returns the metadata written."""
    import joblib
    import skops.io as sio
    out_dir = Path(out_dir)
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(training_tar, "r:gz") as tar:
        tar.extractall(work, filter="data")
    meta = json.loads((work / "metadata.json").read_text(encoding="utf-8"))
    model = joblib.load(work / "model.joblib")

    package = out_dir / "package"
    package.mkdir(exist_ok=True)
    sio.dump(model, package / "model.skops")
    meta.update(extra or {})
    meta["format"] = "skops"
    meta["sha256"] = {"model.skops": sha256_bytes(package / "model.skops"),
                      "training model.tar.gz": sha256_bytes(training_tar)}
    meta["model_sha256"] = meta["sha256"]["model.skops"]  # the flat key Topic 6 reads
    (package / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    # The package must load with the endpoint's code and predict the same as the joblib model.
    loaded, loaded_meta = eta_inference.load(str(package))
    rows = [{f: None for f in meta["features"]}]
    if eta_inference.predict(loaded, loaded_meta, rows)["predictions"] != \
            eta_inference.predict(model, {**meta, "model_sha256": None}, rows)["predictions"]:
        raise RuntimeError("model.skops predicts differently from model.joblib")

    target = out_dir / "model.tar.gz"
    with tarfile.open(target, "w:gz") as tar:
        for f in ("model.skops", "metadata.json"):
            tar.add(package / f, arcname=f)
    meta["package_sha256"] = sha256_bytes(target)
    return meta


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model-tar", required=True, help="model.tar.gz of the training job")
    p.add_argument("--out", required=True, help="folder for the serving model.tar.gz")
    p.add_argument("--training-job-name", default=None, help="written into metadata.json when given")
    a = p.parse_args(argv)
    extra = {"training_job_name": a.training_job_name} if a.training_job_name else None
    meta = build_package(a.model_tar, a.out, extra)
    print(json.dumps({"model_sha256": meta["model_sha256"], "package_sha256": meta["package_sha256"]}))
    return meta


if __name__ == "__main__":
    main()
