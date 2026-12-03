"""Profile one month of NYC TLC Green taxi trips and write a Markdown report.

The profiler of Topic 1 (a copy of it is start/profile_data.py in homework 1), moved into the
library unchanged in what it computes. Both images run it:

    python -m tlc_prep.profile --trips green_tripdata_2024-12.parquet \
        --zones taxi_zone_lookup.csv --out report.md

Every step prints one JSON line, so CloudWatch Logs Insights sees the fields
`step`, `status` and `duration_s` without any parsing.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone

import duckdb


def log(step, status, started=None, **extra):
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "step": step, "status": status}
    if started is not None:
        record["duration_s"] = round(time.monotonic() - started, 3)
    record.update(extra)
    print(json.dumps(record, ensure_ascii=False), flush=True)


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def build_report(trips, zones):
    """Return the Markdown report and the row count for one Parquet file of trips."""
    con = duckdb.connect()

    t = time.monotonic()
    con.read_parquet(trips).create_view("trips")
    con.read_csv(zones, header=True).create_view("zones")
    rows = con.execute("SELECT count(*) FROM trips").fetchone()[0]
    columns = con.execute("DESCRIBE trips").fetchall()
    log("load", "ok", t, rows=rows, columns=len(columns))

    t = time.monotonic()
    null_share = []
    for name, dtype, *_ in columns:
        nulls = con.execute(f'SELECT count(*) FILTER (WHERE "{name}" IS NULL) FROM trips').fetchone()[0]
        null_share.append((name, dtype, f"{100 * nulls / rows:.1f}%" if rows else "n/a"))
    log("schema", "ok", t)

    t = time.monotonic()
    period = con.execute("SELECT min(lpep_pickup_datetime), max(lpep_pickup_datetime) FROM trips").fetchone()
    duration = con.execute(
        """
        WITH d AS (
            SELECT date_diff('second', lpep_pickup_datetime, lpep_dropoff_datetime) / 60.0 AS minutes
            FROM trips
        )
        SELECT round(median(minutes), 1), round(quantile_cont(minutes, 0.95), 1), round(max(minutes), 1),
               count(*) FILTER (WHERE minutes <= 0), count(*) FILTER (WHERE minutes > 180)
        FROM d
        """
    ).fetchone()
    distance = con.execute(
        "SELECT round(median(trip_distance), 2), round(quantile_cont(trip_distance, 0.95), 2), "
        "count(*) FILTER (WHERE trip_distance <= 0) FROM trips"
    ).fetchone()
    top_zones = con.execute(
        """
        SELECT z.Borough, z.Zone, count(*) AS trips
        FROM trips t LEFT JOIN zones z ON t.PULocationID = z.LocationID
        GROUP BY 1, 2 ORDER BY trips DESC LIMIT 5
        """
    ).fetchall()
    log("profile", "ok", t)

    report = [
        "# Профіль даних: Green taxi",
        "",
        f"- Файл: `{trips}`",
        f"- Рядків: {rows}; колонок: {len(columns)}",
        f"- Період посадок: {period[0]} — {period[1]}",
        "",
        "## Тривалість поїздки, хв",
        "",
        table(["Медіана", "95-й перцентиль", "Максимум", "Не більше нуля", "Понад 180 хв"], [duration]),
        "",
        "## Відстань, милі",
        "",
        table(["Медіана", "95-й перцентиль", "Не більше нуля"], [distance]),
        "",
        "## П'ять зон з найбільшою кількістю посадок",
        "",
        table(["Район", "Зона", "Поїздок"], top_zones),
        "",
        "## Колонки",
        "",
        table(["Колонка", "Тип", "Частка порожніх"], null_share),
        "",
    ]
    return "\n".join(report), rows


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tlc_prep.profile")
    parser.add_argument("--trips", required=True, help="Parquet file with Green taxi trips")
    parser.add_argument("--zones", required=True, help="taxi_zone_lookup.csv")
    parser.add_argument("--out", required=True, help="where to write the Markdown report")
    args = parser.parse_args(argv)

    report, _ = build_report(args.trips, args.zones)
    t = time.monotonic()
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report)
    log("report", "ok", t, out=args.out)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # the caller needs a JSON line and a non-zero exit code
        log("profile_data", "failed", error=f"{type(exc).__name__}: {exc}")
        sys.exit(1)
