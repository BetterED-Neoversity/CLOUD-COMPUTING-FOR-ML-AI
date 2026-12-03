"""A two-step Kubeflow Pipelines (KFP v2) pipeline on the processing image of tlc-prep.

Compiling needs no cluster and no AWS account:

    TLC_PREP_IMAGE=<registry>/tlc-prep@sha256:<digest> python kfp/pipeline.py

writes kfp/pipeline.yaml, the intermediate representation (IR) that a KFP
backend runs. Step 2 starts only after step 1, because it reads its output.
"""
import os
from pathlib import Path

from kfp import compiler, dsl

IMAGE = os.environ.get(
    "TLC_PREP_IMAGE",
    "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:" + "0" * 64,
)


@dsl.container_component
def profile_trips(trips: dsl.Input[dsl.Dataset], zones: dsl.Input[dsl.Dataset], report: dsl.Output[dsl.Markdown]):
    return dsl.ContainerSpec(
        image=IMAGE,
        command=["python", "-m", "tlc_prep.profile"],
        args=["--trips", trips.path, "--zones", zones.path, "--out", report.path],
    )


@dsl.container_component
def check_report(report: dsl.Input[dsl.Markdown], min_rows: int):
    return dsl.ContainerSpec(
        image=IMAGE,
        command=["python", "-m", "tlc_prep.check"],
        args=["--report", report.path, "--min-rows", min_rows],
    )


@dsl.pipeline(name="tlc-profile", description="Profile one month of Green taxi trips and check the report")
def tlc_profile(trips_uri: str, zones_uri: str, min_rows: int = 1000):
    trips = dsl.importer(artifact_uri=trips_uri, artifact_class=dsl.Dataset, reimport=False)
    zones = dsl.importer(artifact_uri=zones_uri, artifact_class=dsl.Dataset, reimport=False)
    profiled = profile_trips(trips=trips.output, zones=zones.output)
    check_report(report=profiled.outputs["report"], min_rows=min_rows)


if __name__ == "__main__":
    out = Path(os.environ.get("KFP_OUT") or Path(__file__).with_name("pipeline.yaml"))
    compiler.Compiler().compile(tlc_profile, str(out))
    print(f"compiled: {out}")
