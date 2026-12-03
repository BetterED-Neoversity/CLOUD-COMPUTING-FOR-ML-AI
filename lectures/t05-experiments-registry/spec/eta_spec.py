"""InferenceSpec of the ETA model for the SDK v3 (ModelBuilder, Mode.IN_PROCESS).

load() and invoke() call image/eta_inference.py, the same code the ETA image runs, so a
check in IN_PROCESS checks the endpoint's code path: the SHA256 of model.skops, the trusted
types, the encoding of the features and the response format.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "image"))
import eta_inference  # noqa: E402
from sagemaker.serve.spec.inference_spec import InferenceSpec  # noqa: E402

# Two trips of January 2025 as the endpoint receives them: one Manhattan trip, one to JFK.
SAMPLE_INPUT = {"instances": [
    {"pu_location_id": 74, "do_location_id": 75, "pickup_hour": 8, "day_of_week": 2, "is_weekend": 0,
     "is_rush_hour": 1, "is_airport_trip": 0, "pair_median_distance": 1.39, "pair_trips": 6001, "pair_hour_median_speed": 9.4,
     "pair_hour_trips": 31, "pu_borough": "Manhattan", "do_borough": "Manhattan"},
    {"pu_location_id": 82, "do_location_id": 132, "pickup_hour": 15, "day_of_week": 4, "is_weekend": 0,
     "is_rush_hour": 0, "is_airport_trip": 1, "pair_median_distance": 13.53, "pair_trips": 38, "pair_hour_median_speed": None,
     "pair_hour_trips": None, "pu_borough": "Queens", "do_borough": "Queens"},
]}
SAMPLE_OUTPUT = {"predictions": [7.5, 24.0], "model_sha256": "0" * 64, "model_version": "tlc-train-…",
                 "model_package_arn": ""}


class EtaSpec(InferenceSpec):
    def __init__(self, model_dir=None):
        # SDK 3.25.0 calls load(model_dir=None) in Mode.IN_PROCESS (its server was written for
        # Hugging Face models that download themselves), so the folder is kept here as well.
        self.model_dir = model_dir

    def load(self, model_dir: str):
        model, meta = eta_inference.load(model_dir or self.model_dir)
        return {"model": model, "meta": meta}

    def invoke(self, input_object, model):
        rows = eta_inference.parse(json.dumps(input_object) if isinstance(input_object, dict) else input_object)
        return eta_inference.predict(model["model"], model["meta"], rows)


def schema_builder():
    from sagemaker.serve.builder.schema_builder import SchemaBuilder
    return SchemaBuilder(sample_input=SAMPLE_INPUT, sample_output=SAMPLE_OUTPUT)
