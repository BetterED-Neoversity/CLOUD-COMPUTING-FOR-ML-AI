"""Homework 2 stands on its own: it reaches only homework 1 (core), scripts/platform_value.sh and the shared .venv."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
TEXT = {".py", ".tf", ".md", ".sql", ".json", ".toml", ".hcl", ".starter", ".tftest", ".txt", ".yml", ".yaml"}
SKIP = {".terraform", "__pycache__", ".venv", "data", "evidence", ".pytest_cache"}
ALLOWED = re.compile(r"\.\./dz1-iac-containers|\.\./\.\./scripts/platform_value\.sh|\.\./\.\./\.venv/|\.\./\.\./hw2-evidence\.zip")
OUTSIDE = re.compile(r"lectures/|\bt0\d-[a-z]|(?<!\.)\.\./\.\./|(?<!\.)\.\./[a-z]")


def text_files():
    for p in sorted(HERE.rglob("*")):
        if p.is_file() and not SKIP & set(p.relative_to(HERE).parts) and (p.suffix in TEXT or p.name in {"Makefile", ".gitignore"}):
            yield p


def test_no_text_file_names_a_path_outside_this_folder():
    hits = []
    for p in text_files():
        if p.name == "test_autonomy.py":
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if '"$id"' not in line and OUTSIDE.search(ALLOWED.sub("", line)):  # a $id is a name, not a path that is read
                hits.append(f"{p.relative_to(HERE)}:{n}: {line.strip()[:100]}")
    assert not hits, "a path outside this folder (only ../dz1-iac-containers and ../../scripts/platform_value.sh are allowed):\n" + "\n".join(hits)


@pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")
@pytest.mark.parametrize("target", [
    "start OWNER=ann", "init OWNER=ann", "image", "ingest-image LAMBDA_VERSION=1", "ingest-plan", "ingest-up",
    "download MONTH=2024-10", "upload MONTH=2024-10", "curate", "dataset-version", "restore-checkpoint",
    "ingest-hw2-start LEVEL=lighter", "ingest-hw2", "down-ingest CONFIRM=yes",
])
def test_make_targets_expand_to_commands_inside_this_folder(target):
    done = subprocess.run(["make", "-n", *target.split()], cwd=HERE, capture_output=True, text=True)
    commands = done.stdout
    for allowed in ("../dz1-iac-containers", "../../scripts/platform_value.sh", "../../.venv/bin/python"):
        commands = commands.replace(allowed, "")
    assert not re.search(r"lectures|\.\./\.\./|\.\./t0|\.\./\.\./\.\.", commands), commands
