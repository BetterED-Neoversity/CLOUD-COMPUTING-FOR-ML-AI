"""Sync of the knowledge base of Topic 9: SQS batch of document events -> StartIngestionJob.

EventBridge puts every Object Created / Object Deleted under docs/ into the queue; the event
source mapping waits up to a minute and hands the whole batch to this function, so a batch
of files costs one ingestion job, not one per file.

A knowledge base runs one ingestion job at a time. When a job is already running, this
function reports every message of the batch as failed: SQS returns them after the
visibility timeout and the next attempt starts a job that sees the new files. The job
itself is incremental: it embeds only new and changed files and removes deleted ones.
"""
import json
import logging
import os
import uuid

logger = logging.getLogger()
logger.setLevel(logging.INFO)

RUNNING = ("STARTING", "IN_PROGRESS", "STOPPING")
_clients = {}


def _client():
    if "agent" not in _clients:
        import boto3

        _clients["agent"] = boto3.client("bedrock-agent")
    return _clients["agent"]


def document_keys(records):
    """S3 keys of the EventBridge events in an SQS batch; unreadable bodies are skipped."""
    keys = []
    for record in records:
        try:
            event = json.loads(record["body"])
            keys.append(f'{event["detail-type"]}: {event["detail"]["object"]["key"]}')
        except (KeyError, TypeError, json.JSONDecodeError):
            logger.warning("not_a_document_event", extra={"message_id": record.get("messageId")})
    return keys


def running_job(client, kb_id, data_source_id):
    response = client.list_ingestion_jobs(
        knowledgeBaseId=kb_id,
        dataSourceId=data_source_id,
        filters=[{"attribute": "STATUS", "operator": "EQ", "values": list(RUNNING)}],
        maxResults=1,
    )
    jobs = response.get("ingestionJobSummaries", [])
    return jobs[0]["ingestionJobId"] if jobs else None


def handler(event, context, client=None):
    client = client or _client()
    kb_id, data_source_id = os.environ["KB_ID"], os.environ["DATA_SOURCE_ID"]
    records = event.get("Records", [])
    keys = document_keys(records)
    all_failed = {"batchItemFailures": [{"itemIdentifier": r["messageId"]} for r in records]}

    busy = running_job(client, kb_id, data_source_id)
    if busy:
        logger.info("ingestion_busy_retry_later", extra={"running_job": busy, "documents": keys})
        return all_failed
    try:
        job = client.start_ingestion_job(
            knowledgeBaseId=kb_id,
            dataSourceId=data_source_id,
            description=f"{len(keys)} document event(s) from docs/"[:200],
            # 33-256 characters; a redelivered batch gets a new invocation and a new token.
            clientToken=getattr(context, "aws_request_id", None) or str(uuid.uuid4()),
        )["ingestionJob"]
    except Exception as error:  # noqa: BLE001 - a job that started in between is the usual case
        code = getattr(error, "response", {}).get("Error", {}).get("Code", type(error).__name__)
        logger.warning("ingestion_not_started_retry_later", extra={"error_code": code, "documents": keys})
        return all_failed
    logger.info("ingestion_started", extra={"ingestion_job_id": job["ingestionJobId"],
                                            "status": job["status"], "documents": keys})
    return {"batchItemFailures": []}
