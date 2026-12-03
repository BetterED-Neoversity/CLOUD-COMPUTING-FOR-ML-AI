"""Hide what identifies you in the files you submit, then check that nothing is left.

    python scripts/mask.py --account <your account id> evidence kfp README.md storage-compute.md

Replaces, in every text file under the given paths:
  - your account number -> 111122223333;
  - access key ids (AKIA..., ASIA...) -> AKIAEXAMPLEKEYID / ASIAEXAMPLEKEYID;
  - unique ids of roles and users (AROA..., AIDA...) -> AROAEXAMPLEROLEID / AIDAEXAMPLEUSERID;
  - e-mail addresses, e.g. the session name of your `aws login` sign-in -> student@example.com;
  - the value of sourceIPAddress -> 203.0.113.10 (an address reserved for documentation).
Exits with 1 if a 12-digit number other than 111122223333 is still there.
"""
import argparse
import re
import sys
from pathlib import Path

RULES = [
    (re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{12,}\b"), lambda m: f"{m.group(1)}EXAMPLEKEYID"),
    (re.compile(r"\bAROA[A-Z0-9]{12,}\b"), lambda m: "AROAEXAMPLEROLEID"),
    (re.compile(r"\bAIDA[A-Z0-9]{12,}\b"), lambda m: "AIDAEXAMPLEUSERID"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
     lambda m: m.group(0) if m.group(0).endswith("@example.com") else "student@example.com"),
    (re.compile(r'("sourceIPAddress"\s*:\s*")[^"]+(")'), lambda m: f"{m.group(1)}203.0.113.10{m.group(2)}"),
]
OTHER_ACCOUNT = re.compile(r"\b(?!111122223333\b)\d{12}\b")


def files(paths):
    for p in map(Path, paths):
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.is_file() and f.suffix != ".zip")
        elif p.is_file():
            yield p


def mask(text, account):
    text = re.sub(rf"\b{re.escape(account)}\b", "111122223333", text)
    for pattern, replace in RULES:
        text = pattern.sub(replace, text)
    return text


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--account", required=True)
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    left = []
    for f in files(args.paths):
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        masked = mask(text, args.account)
        if masked != text:
            f.write_text(masked, encoding="utf-8")
        left += [f"{f}: {line.strip()}" for line in masked.splitlines() if OTHER_ACCOUNT.search(line)]
    if left:
        print("these lines still have a 12-digit number:", *left, sep="\n")
        return 1
    print("only 111122223333 left; keys, e-mails and IP addresses replaced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
