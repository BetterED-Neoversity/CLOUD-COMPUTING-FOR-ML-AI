"""cost.md and the describe-*.json evidence for every job in evidence/jobs.json.

    python -m launch.report

Training: $ = BillableTimeInSeconds x InstanceCount / 3600 x on-demand price (the Spot discount is
already in BillableTimeInSeconds), Spot saving = (1 - Billable / Training) x 100.
Processing has no BillableTimeInSeconds: $ = (ProcessingEndTime - ProcessingStartTime) x
InstanceCount / 3600 x price. ML storage is added: volume GB x seconds / (730 h x 3600) x GB-month price.
Every figure is a calculation from the price list in config/course.yaml, not a line of the bill.
"""
import argparse
import json

from launch.common import CONFIG, TOPIC, boto_session, load_jobs

HOURS_PER_MONTH = 730


def training_row(d):
    count, instance = d["ResourceConfig"]["InstanceCount"], d["ResourceConfig"]["InstanceType"]
    billable, training = d.get("BillableTimeInSeconds") or 0, d.get("TrainingTimeInSeconds") or 0
    price = CONFIG["prices_usd_per_hour"][instance]
    compute = billable * count / 3600 * price
    storage = d["ResourceConfig"]["VolumeSizeInGB"] * count * training / (HOURS_PER_MONTH * 3600) * CONFIG["ml_storage_usd_per_gb_month"]["training"]
    saving = (1 - billable / training) * 100 if training and d.get("EnableManagedSpotTraining") else 0.0
    metric = next((m["Value"] for m in d.get("FinalMetricDataList", []) if m["MetricName"] == "valid_mae"), None)
    return {"job": d["TrainingJobName"], "kind": "training", "status": d["TrainingJobStatus"], "instance": instance,
            "count": count, "seconds": training, "billable": billable, "usd": compute + storage, "spot_saving": saving,
            "metric": metric}


def processing_row(d):
    cluster = d["ProcessingResources"]["ClusterConfig"]
    count, instance = cluster["InstanceCount"], cluster["InstanceType"]
    seconds = (d["ProcessingEndTime"] - d["ProcessingStartTime"]).total_seconds() if d.get("ProcessingEndTime") else 0
    price = CONFIG["prices_usd_per_hour"][instance]
    storage = cluster["VolumeSizeInGB"] * count * seconds / (HOURS_PER_MONTH * 3600) * CONFIG["ml_storage_usd_per_gb_month"]["processing"]
    return {"job": d["ProcessingJobName"], "kind": "processing", "status": d["ProcessingJobStatus"], "instance": instance,
            "count": count, "seconds": round(seconds), "billable": None, "usd": seconds * count / 3600 * price + storage,
            "spot_saving": None, "metric": None}


def table(rows):
    lines = ["| Джоб | Інстанс | InstanceCount | TrainingTimeInSeconds / тривалість, с | BillableTimeInSeconds | $ (розрахунок) | Економія Spot, % | valid_mae |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['job']} | {r['instance']} | {r['count']} | {r['seconds']} | {r['billable'] if r['billable'] is not None else '—'} "
                     f"| {r['usd']:.5f} | {'—' if r['spot_saving'] is None else f'{r['spot_saving']:.0f}'} "
                     f"| {'—' if r['metric'] is None else f'{r['metric']:.4f}'} |")
    lines.append(f"| **Разом** | | | | | **{sum(r['usd'] for r in rows):.5f}** | | |")
    return "\n".join(lines)


def main():
    argparse.ArgumentParser(prog="python -m launch.report", description=__doc__.splitlines()[0]).parse_args()
    sm = boto_session().client("sagemaker")
    jobs, rows, seen = load_jobs(), [], set()
    evidence = TOPIC / "evidence"
    for item in jobs.get("training", []):
        if item["job_name"] in seen:
            continue
        seen.add(item["job_name"])
        d = sm.describe_training_job(TrainingJobName=item["job_name"])
        (evidence / f"describe-training-job-{item['job_name']}.json").write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
        rows.append(training_row(d))
    for kind in ("features", "evaluation"):
        for item in jobs.get(kind, []):
            d = sm.describe_processing_job(ProcessingJobName=item["job_name"])
            (evidence / f"describe-processing-job-{item['job_name']}.json").write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
            rows.append(processing_row(d))
    prices = ", ".join(f"{k} ${v}/год" for k, v in CONFIG["prices_usd_per_hour"].items())
    text = ["# Вартість домашнього завдання 2", "",
            f"Розрахунок за прайс-листом Amazon SageMaker AI, us-east-1 ({prices}; ML storage тренування "
            f"${CONFIG['ml_storage_usd_per_gb_month']['training']}/ГБ·міс, обробки ${CONFIG['ml_storage_usd_per_gb_month']['processing']}/ГБ·міс). "
            "Це не рядок рахунку. Актуальну ціну перевірте в AWS Pricing Calculator (https://calculator.aws/).", "",
            "Тренування: $ = BillableTimeInSeconds × InstanceCount / 3600 × ціна; знижку Spot уже враховано в BillableTimeInSeconds. "
            "Обробка: $ = (ProcessingEndTime − ProcessingStartTime) × InstanceCount / 3600 × ціна. До обох додано ML storage.", "",
            table(rows), "",
            "Порівняння з локальним прогоном і що зафіксовано для відтворення — у cost-notes.md (make report цей файл не переписує).", ""]
    (TOPIC / "cost.md").write_text("\n".join(text), encoding="utf-8")
    from launch.evidence import list_tags
    list_tags(boto_session())  # every level: tags of every job into evidence/list-tags-jobs.json
    print("\n".join(text))


if __name__ == "__main__":
    main()
