"""The serving package: skops instead of pickle, SHA256 from metadata.json, trusted types only."""
import json
import shutil
import tarfile

import pytest

import eta_inference

ROWS = [{"pair_median_distance": 1.39, "pickup_hour": 8, "is_rush_hour": 1, "pu_borough": "Manhattan", "do_borough": "Manhattan"},
        {"pair_median_distance": 13.53, "pickup_hour": 15, "pu_borough": "Queens", "do_borough": "Queens", "extra": "ignored"}]


def test_package_has_no_pickle(package):
    with tarfile.open(package["tar"]) as tar:
        assert sorted(tar.getnames()) == ["metadata.json", "model.skops"]
    meta = json.loads((package["dir"] / "metadata.json").read_text())
    assert meta["format"] == "skops"
    assert meta["sha256"]["model.skops"] == eta_inference.sha256_file(package["dir"] / "model.skops")
    assert meta["training_job_name"] == "tlc-trial-test-001"
    assert meta["model_sha256"] == meta["sha256"]["model.skops"], "the flat key Topic 6 reads"


def test_the_pipeline_step_runs_the_same_code(training_tar, tmp_path):
    """The step «Package» of Topic 7 is `python eta_package.py --model-tar … --out …` on the ETA image."""
    import eta_package

    meta = eta_package.main(["--model-tar", str(training_tar), "--out", str(tmp_path / "out"), "--training-job-name", "tlc-eta-train-x"])
    with tarfile.open(tmp_path / "out" / "model.tar.gz") as tar:
        assert sorted(tar.getnames()) == ["metadata.json", "model.skops"]
    assert meta["training_job_name"] == "tlc-eta-train-x" and meta["format"] == "skops"
    assert meta["package_sha256"] == eta_package.sha256_bytes(tmp_path / "out" / "model.tar.gz")


def test_predicts_minutes_with_identity(package, monkeypatch):
    monkeypatch.setenv("TLC_MODEL_PACKAGE_ARN", "arn:aws:sagemaker:us-east-1:111122223333:model-package/tlc-eta/2")
    model, meta = eta_inference.load(str(package["dir"]))
    out = eta_inference.predict(model, meta, ROWS)
    assert len(out["predictions"]) == 2 and all(p > 0 for p in out["predictions"])
    assert out["model_sha256"] == package["meta"]["sha256"]["model.skops"]
    assert out["model_version"] == "tlc-trial-test-001"
    assert out["model_package_arn"].endswith("tlc-eta/2")


def test_tampered_model_is_refused(package, tmp_path):
    copy = tmp_path / "pkg"
    shutil.copytree(package["dir"], copy)
    with open(copy / "model.skops", "ab") as f:
        f.write(b"\0")
    with pytest.raises(eta_inference.ModelRefused, match="sha256"):
        eta_inference.load(str(copy))


def test_flat_hash_alone_is_enough(package, tmp_path):
    """A package whose metadata.json has only model_sha256 (as Topic 6 writes it) loads too."""
    copy = tmp_path / "pkg"
    shutil.copytree(package["dir"], copy)
    meta = json.loads((copy / "metadata.json").read_text())
    meta.pop("sha256")
    (copy / "metadata.json").write_text(json.dumps(meta))
    assert eta_inference.load(str(copy))[1]["model_sha256"] == meta["model_sha256"]


def test_untrusted_type_is_refused(package, tmp_path, monkeypatch):
    monkeypatch.setattr(eta_inference, "TRUSTED_TYPES", eta_inference.TRUSTED_TYPES[:1])
    with pytest.raises(eta_inference.ModelRefused, match="not trusted"):
        eta_inference.load(str(package["dir"]))


def test_joblib_only_with_explicit_permission(training_tar, tmp_path, monkeypatch):
    with tarfile.open(training_tar) as tar:
        tar.extractall(tmp_path, filter="data")
    monkeypatch.delenv("TLC_ALLOW_JOBLIB", raising=False)
    with pytest.raises(eta_inference.ModelRefused, match="joblib"):
        eta_inference.load(str(tmp_path))
    monkeypatch.setenv("TLC_ALLOW_JOBLIB", "1")
    model, meta = eta_inference.load(str(tmp_path))
    assert eta_inference.predict(model, meta, ROWS)["predictions"]


@pytest.mark.parametrize("body", [b"{}", b'{"instances": []}', b'{"instances": [1, 2]}', b"[" + b'{"a":1},' * 1000 + b'{"a":1}]'])
def test_bad_requests(body):
    with pytest.raises(ValueError):
        eta_inference.parse(body)
