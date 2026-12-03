"""Replace every 12-digit account number with 111122223333 in the files you submit.

    python3 scripts/mask.py evidence README.md
"""
import re
import sys
from pathlib import Path

ACCOUNT = re.compile(r"(?<!\d)(\d{12})(?!\d)")
SAFE = "111122223333"


def mask_text(text):
    return ACCOUNT.sub(SAFE, text)


def main(paths):
    changed = 0
    for target in map(Path, paths):
        files = [target] if target.is_file() else [p for p in target.rglob("*") if p.is_file()] if target.exists() else []
        for path in files:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            masked = mask_text(text)
            if masked != text:
                path.write_text(masked, encoding="utf-8")
                changed += 1
    left = {m for p in paths if Path(p).exists() for f in ([Path(p)] if Path(p).is_file() else Path(p).rglob("*")) if f.is_file()
            for m in ACCOUNT.findall(f.read_text(encoding="utf-8", errors="ignore"))} - {SAFE}
    print(f"{changed} files changed; " + ("only 111122223333 left" if not left else f"still found: {sorted(left)}"))
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
