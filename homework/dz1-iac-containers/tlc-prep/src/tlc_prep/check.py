"""Second step of the pipeline: fail when the profile report has too few rows.

    python -m tlc_prep.check --report report.md --min-rows 1000
"""
import argparse
import re
import sys

from tlc_prep.profile import log


def rows_in(report_text):
    found = re.search(r"Рядків: (\d+)", report_text)
    if not found:
        raise ValueError("the report has no line with the row count")
    return int(found.group(1))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tlc_prep.check")
    parser.add_argument("--report", required=True)
    parser.add_argument("--min-rows", type=int, required=True)
    args = parser.parse_args(argv)

    with open(args.report, encoding="utf-8") as f:
        rows = rows_in(f.read())
    ok = rows >= args.min_rows
    log("check", "ok" if ok else "failed", rows=rows, min_rows=args.min_rows)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
