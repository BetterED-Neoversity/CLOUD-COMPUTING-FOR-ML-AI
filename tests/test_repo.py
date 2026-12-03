"""The repository is shared: no account numbers, access keys or home folders may get into it."""
import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(os.environ.get("SCAN_ROOT") or Path(__file__).resolve().parent.parent).resolve()
SKIP_DIRS = {".venv", ".git", "__pycache__", ".ipynb_checkpoints", ".terraform"}
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".txt", ".ipynb", ".tf", ".yaml", ".yml", ".sql", ".toml", ".cfg"}
TEXT_NAMES = {"Makefile", ".gitignore"}

FORBIDDEN = {
    "AWS account number": re.compile(r"(?<![\d.])(?!111122223333|123456789012)\d{12}(?![\d.])"),
    "access key id": re.compile(r"\bA[KS]IA(?!EXAMPLE)[A-Z0-9]{12,}\b"),
    "home folder": re.compile(r"/Users/[A-Za-z]|/home/(?!ec2-user\b|ssm-user\b)[a-z]|C:\\Users\\"),
}


def text_of(path):
    if path.suffix != ".ipynb":
        return path.read_text(encoding="utf-8")
    # only what a reader sees: sources and text outputs, not the base64 of the charts
    parts = []
    for cell in json.loads(path.read_text(encoding="utf-8"))["cells"]:
        parts.append("".join(cell["source"]))
        for output in cell.get("outputs", []):
            parts.append("".join(output.get("text", [])))
            for kind, value in output.get("data", {}).items():
                if kind.startswith("text/"):
                    parts.append("".join(value))
    return "\n".join(parts)


class NoPersonalData(unittest.TestCase):
    def test_text_files(self):
        checked = 0
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or SKIP_DIRS & set(path.relative_to(ROOT).parts):
                continue
            if path.suffix not in TEXT_SUFFIXES and path.name not in TEXT_NAMES:
                continue
            if path == Path(__file__).resolve():
                continue
            checked += 1
            text = text_of(path)
            for what, pattern in FORBIDDEN.items():
                found = pattern.search(text)
                with self.subTest(file=str(path.relative_to(ROOT)), check=what):
                    self.assertIsNone(found, f"{what}: {found.group(0) if found else ''}")
        self.assertGreater(checked, 10)


if __name__ == "__main__":
    unittest.main()
