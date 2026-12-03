"""The step «Package» of the pipeline eta-train: the training output becomes a serving package.

Runs as a Processing job on the serving image of Topic 5 (the image of v1 from the registry), where
/opt/program/eta_package.py sits next to eta_inference.py, the code of the endpoint. The model that
the Train step wrote is model.joblib; the endpoint refuses pickle, so the package is model.skops plus
metadata.json with SHA256 (Topic 5, «Що лежить у версії»). The step runs only after the gate said pass.

    python3 package_entry.py --model-tar /opt/ml/processing/input/model/model.tar.gz --out /opt/ml/processing/output/package
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/opt/program")  # the ETA image of Topic 5
from eta_package import main  # noqa: E402


def package(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-tar", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    main(["--model-tar", args.model_tar, "--out", str(args.out)])
    with (args.out / "model.tar.gz").open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    (args.out / "package.json").write_text(
        json.dumps({"package_sha256": digest}) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    package()
