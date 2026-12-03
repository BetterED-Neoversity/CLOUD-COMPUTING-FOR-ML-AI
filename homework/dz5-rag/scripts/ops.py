"""Helpers of the Makefile: the image tag, the expiry date, ingestion with retries, the first questions.

    python scripts/ops.py tag                 # dev-rag-<sha8> of the Lambda code and the Dockerfile
    python scripts/ops.py expiry [days]       # today (UTC) + days, default 1
    python scripts/ops.py kbcount             # knowledge bases in the account (soft guard of make preflight)
    python scripts/ops.py ingest KB_ID DS_ID  # start an ingestion job, wait for it, fail on a failed document
    python scripts/ops.py verify [--pdf]      # control questions through scripts/ask.py

Everything that reaches AWS goes through the `aws` command, so a missing session or a missing
permission shows its own message.
"""
import argparse
import datetime
import hashlib
import json
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RETRY_ERRORS = ("ConflictException", "ThrottlingException", "TooManyRequestsException", "ServiceQuotaExceededException")
KB_SOFT_LIMIT = 90  # a hard quota of 100 knowledge bases is shared by the whole course account
START_RETRY_S = 20 * 60
POLL_S = 15
POLL_LIMIT_S = 15 * 60


def tag(root=ROOT):
    digest = hashlib.sha256()
    files = sorted(Path(root, "lib", "tlc_prep").glob("*.py")) + [Path(root, "image", "Dockerfile")]
    for path in files:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return "dev-rag-" + digest.hexdigest()[:8]


def expiry(days=1, today=None):
    return ((today or datetime.datetime.now(datetime.timezone.utc).date()) + datetime.timedelta(days=days)).isoformat()


def aws(*args, run=subprocess.run):
    """Run `aws <args>`; return (exit code, stdout, stderr)."""
    done = run(["aws", *args], capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def kbcount(run=subprocess.run):
    """Number of knowledge bases, or None when the caller may not list them (then the guard is skipped)."""
    # the CLI reads every page and applies --query to each one: count the IDs, not the pages
    code, out, _ = aws("bedrock-agent", "list-knowledge-bases", "--query", "knowledgeBaseSummaries[].knowledgeBaseId",
                       "--output", "text", run=run)
    if code != 0:
        return None
    return len(out.split())


def ingest(kb, ds, run=subprocess.run, sleep=time.sleep, clock=time.monotonic):
    """Start a job, retrying while the account runs its concurrent jobs; poll to COMPLETE."""
    started = clock()
    while True:
        code, out, err = aws("bedrock-agent", "start-ingestion-job", "--knowledge-base-id", kb, "--data-source-id", ds,
                             "--query", "ingestionJob.ingestionJobId", "--output", "text", run=run)
        if code == 0:
            job = out.strip()
            break
        if not any(name in err for name in RETRY_ERRORS) or clock() - started > START_RETRY_S:
            raise RuntimeError(f"start-ingestion-job failed: {err.strip()[:300]}")
        sleep(random.uniform(20, 40))
    polled = clock()
    while True:
        code, out, err = aws("bedrock-agent", "get-ingestion-job", "--knowledge-base-id", kb, "--data-source-id", ds,
                             "--ingestion-job-id", job, "--query", "ingestionJob.{status:status,stats:statistics}",
                             "--output", "json", run=run)
        if code != 0:
            raise RuntimeError(f"get-ingestion-job failed: {err.strip()[:300]}")
        info = json.loads(out)
        stats = info.get("stats") or {}
        if info["status"] == "COMPLETE":
            scanned, failed = stats.get("numberOfDocumentsScanned", 0), stats.get("numberOfDocumentsFailed", 0)
            if failed or scanned < 1:
                raise RuntimeError(f"ingestion finished with {scanned} scanned and {failed} failed documents: make jobs")
            return {"job": job, "scanned": scanned, "failed": failed}
        if info["status"] == "FAILED":
            raise RuntimeError("ingestion job FAILED: make jobs shows the reason")
        if clock() - polled > POLL_LIMIT_S:
            raise RuntimeError("the ingestion job did not finish in 15 minutes: make jobs")
        sleep(POLL_S)


QUESTIONS = [
    # (question, document that must be among the sources, fragments of the answer, must it pass)
    ("Які три теги мають усі ресурси курсу?", "course-system-uk.md", ("course", "component", "owner"), True),
    ("What currency was used on the fictional Green Taxi trips on Mars?", None, (), False),
]
PDF_QUESTION = ("What does RatecodeID 5 mean?", "data_dictionary_trip_records_green.pdf", ("negotiated",), True)


def verify(with_pdf=False, python=sys.executable, run=subprocess.run):
    questions = QUESTIONS + ([PDF_QUESTION] if with_pdf else [])
    ok = True
    for question, source, fragments, must in questions:
        done = run([python, str(ROOT / "scripts" / "ask.py"), question, "--top-k", "5"], capture_output=True, text=True,
                   cwd=ROOT)
        if done.returncode != 0:
            print(f"? {question}\n  FAIL: the service did not answer ({done.stderr.strip()[:200] or 'HTTP error'})")
            ok = False
            continue
        body = json.loads(done.stdout)
        names = sorted({Path(s.get("uri", "")).name for s in body.get("sources", [])})
        answer = body.get("answer", "")
        passed = (source is None or source in names) and all(f in answer.lower() for f in fragments)
        print(f"? {question}\n  {'PASS' if passed or not must else 'FAIL'}: {' '.join(answer.split())[:300]}\n  documents: {', '.join(names) or '-'}")
        ok = ok and (passed or not must)
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("tag")
    sub.add_parser("kbcount")
    e = sub.add_parser("expiry")
    e.add_argument("days", nargs="?", type=int, default=1)
    i = sub.add_parser("ingest")
    i.add_argument("kb")
    i.add_argument("ds")
    v = sub.add_parser("verify")
    v.add_argument("--pdf", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "tag":
            print(tag())
        elif args.command == "expiry":
            print(expiry(args.days))
        elif args.command == "kbcount":
            count = kbcount()
            print("unknown" if count is None else count)
            return 1 if count is not None and count >= KB_SOFT_LIMIT else 0
        elif args.command == "ingest":
            print(json.dumps(ingest(args.kb, args.ds)))
        else:
            return 0 if verify(args.pdf) else 1
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
