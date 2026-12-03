#!/bin/bash
# Topic 1 practice. Runs once, as root, on the first boot of an Amazon Linux 2023 instance.
# The launch command of the lesson fills in two values for you: the bucket and the name prefix of the log group.
set -Eeuo pipefail

BUCKET="BUCKET_NAME"
REGION="us-east-1"
RAW_KEY="raw/green_tripdata_2024-12.parquet"
ZONES_KEY="raw/taxi_zone_lookup.csv"
REPORT_KEY="reports/profile-green-2024-12.md"

WORKDIR=/opt/tlc
LOG_FILE=/var/log/tlc-profile.log
CURRENT_STEP=boot
mkdir -p "$WORKDIR"
touch "$LOG_FILE"

# One copy of the output goes to the log file (the CloudWatch agent ships it to the log group),
# another to the system console (readable with `aws ec2 get-console-output --latest`).
exec > >(tee -a "$LOG_FILE" /dev/console) 2>&1

log_step() {  # log_step <step> <status> [seconds]
  printf '{"ts":"%s","step":"%s","status":"%s"%s}\n' "$(date -u +%FT%TZ)" "$1" "$2" "${3:+,\"duration_s\":$3}"
}

on_error() {
  log_step "$CURRENT_STEP" failed
  tail -n 40 "$LOG_FILE" > "$WORKDIR/_FAILED" || true
  aws s3 cp "$WORKDIR/_FAILED" "s3://$BUCKET/reports/_FAILED" --region "$REGION" --only-show-errors || true
}
trap on_error ERR

run_step() {  # run_step <function>
  CURRENT_STEP="$1"
  local started=$SECONDS
  log_step "$CURRENT_STEP" started
  "$1"
  log_step "$CURRENT_STEP" ok $((SECONDS - started))
}

install_tools() {
  dnf install -y -q amazon-cloudwatch-agent python3.12 python3.12-pip
  python3.12 -m pip install --quiet duckdb==1.5.6
}

start_agent() {
  cat > "$WORKDIR/cloudwatch-agent.json" <<'AGENT_JSON'
{
  "agent": {
    "metrics_collection_interval": 60,
    "run_as_user": "root"
  },
  "logs": {
    "logs_collected": {
      "files": {
        "collect_list": [
          {
            "file_path": "/var/log/tlc-profile.log",
            "log_group_name": "/NAME_PREFIX/profile",
            "log_stream_name": "{instance_id}",
            "timezone": "UTC"
          }
        ]
      }
    }
  },
  "metrics": {
    "namespace": "CWAgent",
    "append_dimensions": { "InstanceId": "${aws:InstanceId}" },
    "metrics_collected": {
      "mem": { "measurement": ["mem_used_percent"] }
    }
  }
}
AGENT_JSON
  /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
    -a fetch-config -m ec2 -s -c "file:$WORKDIR/cloudwatch-agent.json"
}

download_data() {
  aws s3 cp "s3://$BUCKET/$RAW_KEY" "$WORKDIR/trips.parquet" --region "$REGION" --only-show-errors
  aws s3 cp "s3://$BUCKET/$ZONES_KEY" "$WORKDIR/zones.csv" --region "$REGION" --only-show-errors
}

profile_data() {
  cat > "$WORKDIR/profile_data.py" <<'PROFILE_PY'
"""Profile one month of NYC TLC Green taxi trips and write a Markdown report.

Runs on the practice instance (see user-data.sh) and locally:
    python3 profile_data.py --trips green_tripdata_2024-12.parquet \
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trips", required=True, help="Parquet file with Green taxi trips")
    parser.add_argument("--zones", required=True, help="taxi_zone_lookup.csv")
    parser.add_argument("--out", required=True, help="where to write the Markdown report")
    args = parser.parse_args()

    con = duckdb.connect()

    t = time.monotonic()
    con.read_parquet(args.trips).create_view("trips")
    con.read_csv(args.zones, header=True).create_view("zones")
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

    t = time.monotonic()
    report = [
        "# Профіль даних: Green taxi",
        "",
        f"- Файл: `{args.trips}`",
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
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(report))
    log("report", "ok", t, out=args.out)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # the caller needs a JSON line and a non-zero exit code
        log("profile_data", "failed", error=f"{type(exc).__name__}: {exc}")
        sys.exit(1)
PROFILE_PY
  python3.12 "$WORKDIR/profile_data.py" \
    --trips "$WORKDIR/trips.parquet" --zones "$WORKDIR/zones.csv" --out "$WORKDIR/report.md"
}

upload_report() {
  aws s3 cp "$WORKDIR/report.md" "s3://$BUCKET/$REPORT_KEY" --region "$REGION" --only-show-errors
}

# Two calls the role must NOT be allowed to make. Each sits inside `if`,
# so the refusal is logged and the script goes on.
denied_calls() {
  if aws s3 cp "$WORKDIR/report.md" "s3://$BUCKET/raw/should-not-be-here.md" --region "$REGION"; then
    echo "UNEXPECTED: the role could write to raw/"
  else
    echo "EXPECTED: writing to raw/ was denied (a data event)"
  fi
  if aws s3api put-bucket-versioning --bucket "$BUCKET" \
      --versioning-configuration Status=Enabled --region "$REGION"; then
    echo "UNEXPECTED: the role could change bucket versioning"
  else
    echo "EXPECTED: changing bucket versioning was denied (a management event)"
  fi
}

write_success() {
  date -u +%FT%TZ > "$WORKDIR/_SUCCESS"
  aws s3 cp "$WORKDIR/_SUCCESS" "s3://$BUCKET/reports/_SUCCESS" --region "$REGION" --only-show-errors
}

run_step install_tools
run_step start_agent
run_step download_data
run_step profile_data
run_step upload_report
run_step denied_calls
run_step write_success

# Give the agent a minute to ship the last lines before anyone terminates the instance.
sleep 60
