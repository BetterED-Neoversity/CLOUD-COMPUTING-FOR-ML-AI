"""Cost of the course system by the tag component and the service.

    python scripts/costs.py --out evidence/cost-sample-by-component.csv cur data/cur-sample.parquet   # make backup-costs
    python scripts/costs.py explorer --start YYYY-MM-DD --end YYYY-MM-DD   # Cost Explorer API (optional)
    python scripts/costs.py cur <your CUR 2.0 files>                       # a real export (optional)

Students of the course account have no billing access: no Cost Explorer, Budgets or CUR. The cost
report of homework 5 is built from an estimate in the AWS Pricing Calculator (https://calculator.aws/),
and this script analyses the prepared CUR 2.0 sample by tag and component; its numbers are synthetic.
`explorer` and a real CUR export work only if the teacher opened a cost view for you or you use your own account.

All variants write a CSV with the columns component, service, usd (evidence/cost-by-component.csv by default).
A cost without the tag component is the line «No tag»: resources that do not support tags
or were created outside the rule (the manual steps of Topic 1, the console).

The Cost Explorer API is paid: $0.01 per request, and every page of an answer is a request.
One request here: monthly granularity, two group-bys. In the course account add --owner <nick>:
the account holds the costs of the whole group. With that filter «No tag» means your resources
that carry owner but no component; resources without any tag (data transfer, tax, manual steps)
are not in the result at all.
"""
import argparse
import os
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, aws, write_csv  # noqa: E402

OUT = EVIDENCE / "cost-by-component.csv"
NO_TAG = "No tag"


def from_explorer(answer):
    """get-cost-and-usage grouped by TAG component and SERVICE → rows summed over the periods."""
    totals = {}
    for period in answer["ResultsByTime"]:
        for group in period["Groups"]:
            tag, service = group["Keys"]
            component = tag.split("$", 1)[1] or NO_TAG
            usd = float(group["Metrics"]["UnblendedCost"]["Amount"])
            totals[(component, service)] = totals.get((component, service), 0.0) + usd
    return [{"component": c, "service": s, "usd": round(v, 6)} for (c, s), v in sorted(totals.items())]


def explorer_args(start, end, owner=None):
    args = ["ce", "get-cost-and-usage", "--time-period", f"Start={start},End={end}", "--granularity", "MONTHLY",
            "--metrics", "UnblendedCost", "--group-by", "Type=TAG,Key=component", "Type=DIMENSION,Key=SERVICE"]
    if owner:
        args += ["--filter", json.dumps({"Tags": {"Key": "owner", "Values": [owner]}})]
    return args


CUR_SQL = """
SELECT coalesce(nullif(element_at(resource_tags, 'user_component')[1], ''), '{no_tag}') AS component,
       line_item_product_code AS service,
       round(sum(line_item_unblended_cost), 6) AS usd
FROM read_parquet('{path}')
WHERE line_item_line_item_type = 'Usage'
GROUP BY ALL
ORDER BY component, service
"""


def from_cur(path):
    import duckdb
    cursor = duckdb.sql(CUR_SQL.format(path=path, no_tag=NO_TAG))
    return [{"component": c, "service": s, "usd": float(u)} for c, s, u in cursor.fetchall()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="source", required=True)
    p = sub.add_parser("explorer")
    p.add_argument("--start", required=True, help="YYYY-MM-DD, inclusive")
    p.add_argument("--end", required=True, help="YYYY-MM-DD, exclusive")
    p.add_argument("--owner", help="only the costs with this tag owner (course account)")
    p = sub.add_parser("cur")
    p.add_argument("path", help="Parquet file(s) of CUR 2.0, a glob is fine")
    parser.add_argument("--out", default=str(OUT), help="CSV to write (the prepared sample: evidence/cost-sample-by-component.csv, never the file of your own costs)")
    args = parser.parse_args(argv)
    if args.source == "explorer":
        try:
            rows = from_explorer(aws(*explorer_args(args.start, args.end, args.owner)))
        except subprocess.CalledProcessError as error:
            sys.exit("Cost Explorer refused the call. The course account gives students no billing access: "
                     "build the cost report from the AWS Pricing Calculator and analyse the prepared sample "
                     "with make backup-costs.\n" + (error.stderr or "").strip()[-300:])
    else:
        rows = from_cur(args.path)
    out = Path(args.out)
    write_csv(out, rows, ["component", "service", "usd"])
    print(f"{len(rows)} rows, total ${sum(r['usd'] for r in rows):.4f} → {os.path.relpath(out)}")
    if args.source == "cur" and Path(args.path).name == "cur-sample.parquet":
        print("SYNTHETIC SAMPLE: the numbers only show the analysis by tag; do not quote them as your costs")


if __name__ == "__main__":
    main()
