"""Checkpoint of the lab: put the reference version of the files with TODOs back.

    python scripts/checkpoint.py            # all three TODOs
    python scripts/checkpoint.py 2          # only the file of TODO(2)

For students whose own TODO does not work: homework 5 builds on this stack, so the stack
must deploy. The whole file is replaced by its reference copy from checkpoint/, so it
works however far the TODO was edited; your version is kept next to it as <file>.mine.
The reference code is also the worked solution in the lesson.
After restoring TODO(3) build a new image: make image VERSION=0.9.1 && make plan && make up.
"""
import shutil
import sys
from pathlib import Path

FILES = {
    "1": (Path("checkpoint/rag/sync.tf"), Path("rag/sync.tf")),
    "2": (Path("checkpoint/rag/iam.tf"), Path("rag/iam.tf")),
    "3": (Path("checkpoint/tlc_prep/rag_api.py"), Path("../t02-iac-containers/tlc-prep/src/tlc_prep/rag_api.py")),
}


def restore(number):
    reference, target = FILES[number]
    if target.exists():
        if target.read_bytes() == reference.read_bytes():
            print(f"TODO({number}): {target} is already the reference")
            return
        shutil.copyfile(target, target.with_name(target.name + ".mine"))
    shutil.copyfile(reference, target)
    print(f"TODO({number}): {target} restored; your version is in {target.name}.mine")


if __name__ == "__main__":
    for number in sys.argv[1:] or sorted(FILES):
        restore(number)
