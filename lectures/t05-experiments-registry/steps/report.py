"""Lab step 7: cost.md of the lab — every trial and the evaluation job, from Describe*.

    python -m steps.report

The formulas are Topic 4's (imported from its launch/report.py): training = BillableTimeInSeconds
x InstanceCount / 3600 x on-demand price (the Spot discount is inside BillableTimeInSeconds) +
ML storage; processing = (end - start) x InstanceCount / 3600 x price + ML storage. The MLflow App
has no hourly price; S3 for the artifacts is counted separately. A calculation, not a bill line.
"""
import json
import sys

from steps.common import EVIDENCE, T04, TOPIC, boto_session, load_jobs


def main():
    sys.path.insert(0, str(T04))
    from launch.report import processing_row, training_row
    jobs, sm = load_jobs(), boto_session().client("sagemaker")
    rows = []
    for tuning in jobs.get("tuning", []):
        for t in tuning["trials"]:
            rows.append(training_row(sm.describe_training_job(TrainingJobName=t["job_name"])))
    for e in jobs.get("evaluation", []):
        rows.append(processing_row(sm.describe_processing_job(ProcessingJobName=e["job_name"])))
    total = sum(r["usd"] for r in rows)
    lines = ["# Вартість лаби теми 5 (розрахунок за прайс-листом, не рядок рахунку)", "",
             "| Джоб | Тип | Статус | Інстанс | Секунд | Billable | Spot-економія | valid_mae | $ |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        saving = f"{r['spot_saving']:.0f} %" if r["spot_saving"] is not None else "—"
        lines.append(f"| {r['job']} | {r['kind']} | {r['status']} | {r['instance']} x{r['count']} | {r['seconds']} | "
                     f"{r['billable'] if r['billable'] is not None else '—'} | {saving} | {r['metric'] or '—'} | {r['usd']:.4f} |")
    lines += ["", f"Разом: ≈${total:.4f} (us-east-1). MLflow App: без погодинної плати. S3: артефакти MLflow, "
              "tuning/ і registry/ — рахуйте за розміром префіксів (aws s3 ls --summarize --recursive)."]
    (TOPIC / "cost.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / "cost-rows.json").write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
