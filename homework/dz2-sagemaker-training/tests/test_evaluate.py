"""Gates of the evaluation job on small, hand-made inputs."""
import numpy as np
import pandas as pd

import evaluate


def gate(name, passed, decides=True):
    return {"name": name, "passed": passed, "decides": decides, "note": f"{name} note"}


def test_verdict_passes_when_every_deciding_gate_passes():
    verdict, reasons = evaluate.decide([gate("better_than_baseline", True), gate("latency_vs_previous", False, decides=False)])
    assert verdict == "pass" and reasons == []


def test_verdict_fails_with_one_reason_per_failed_gate():
    verdict, reasons = evaluate.decide([gate("better_than_baseline", False), gate("artifact_size", False), gate("training_cost", True)])
    assert verdict == "fail"
    assert len(reasons) == 2 and reasons[0].startswith("better_than_baseline")


def test_paired_bootstrap_sees_a_clear_improvement():
    rng = np.random.default_rng(0)
    err_base = rng.exponential(4.0, 5000)
    ci = evaluate.paired_bootstrap(err_base * 0.7, err_base, resamples=1000, confidence=0.95, seed=1)
    assert ci["high"] < 0 and ci["low"] < ci["mean"] < ci["high"]


def test_baseline_uses_the_distance_and_speed_from_the_features_job():
    """The metered trip_distance of the trip is known only after it: the baseline must not read it."""
    test = pd.DataFrame({"baseline_distance": [5.0, 2.0], "baseline_speed_mph": [10.0, 12.0], "trip_distance": [50.0, 20.0]})
    assert np.allclose(evaluate.baseline_predict(test), [30.0, 10.0])


def test_the_context_file_replaces_the_json_arguments(tmp_path):
    """The cloud job gets cost, model, previous model and manifests from one file (input «context»)."""
    import json
    import evaluate
    ctx = {"cost": {"billable_seconds": 28}, "model": {"training_job_name": "tlc-train-1"}, "previous": None,
           "dataset_manifest": [{"key": "curated/manifests/green/v.json", "version_id": "x", "dataset_version": "v"}]}
    (tmp_path / "context.json").write_text(json.dumps(ctx))
    a = evaluate.parse_args(["--context-file", str(tmp_path / "context.json")])
    assert json.loads(a.model_json)["training_job_name"] == "tlc-train-1"
    assert json.loads(a.dataset_manifest_json)[0]["dataset_version"] == "v"
    assert json.loads(a.previous_json) is None and json.loads(a.cost_json)["billable_seconds"] == 28

