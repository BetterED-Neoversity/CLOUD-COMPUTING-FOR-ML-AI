"""The dataset-level rule runs in DuckDB on the same Parquet that Athena reads."""
from pathlib import Path

import duckdb

SQL = (Path(__file__).resolve().parent.parent / "checks" / "dataset_rule.sql").read_text()


def run_rule(processing_input):
    if not any(l.strip() and not l.strip().startswith("--") for l in SQL.splitlines()):
        raise NotImplementedError("TODO(B): checks/dataset_rule.sql has no query yet")
    con = duckdb.connect()
    files = str(processing_input / "curated" / "*" / "*" / "*" / "*.parquet")
    con.execute(f"CREATE VIEW trips AS SELECT * FROM read_parquet('{files}', hive_partitioning = true, union_by_name = true)")
    # approx_percentile is the Athena (Trino) name; DuckDB calls it quantile_cont
    sql = SQL.replace("{table}", "trips").replace("approx_percentile(rows, 0.5)", "quantile_cont(rows, 0.5)")
    return con.execute(sql).fetchall()


def test_clean_months_pass(processing_input):
    rows = run_rule(processing_input)
    assert len(rows) == 4
    assert not any(r[-1] for r in rows)


def test_a_truncated_month_fails(processing_input, tmp_path):
    import shutil
    import pandas as pd
    copy = tmp_path / "input"
    shutil.copytree(processing_input, copy)
    part = next((copy / "curated").rglob("month=11/part-0.parquet"))
    pd.read_parquet(part).head(100).to_parquet(part, index=False)
    failed = [r for r in run_rule(copy) if r[-1]]
    assert [(r[0], r[1]) for r in failed] == [(2024, 11)]
