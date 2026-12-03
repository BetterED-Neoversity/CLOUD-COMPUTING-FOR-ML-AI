"""Send three classroom cases to a signed, course-provided RAG endpoint."""

import argparse
import json
import os
from pathlib import Path
import random
import sys
import time
from urllib.parse import urlsplit

from safeguards import EMAIL, REDACTION, redact_question

DZ5 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DZ5 / "scripts"))

from ask import call  # noqa: E402


def build_cases(question):
    synthetic_email = "learner@example.invalid"
    inputs = {
        "supported": question,
        "insufficient_context": "What currency was used on the fictional Green Taxi trips on Mars?",
        "synthetic_email": f"{question} Copy for {synthetic_email}.",
    }
    cases = {}
    for name, raw in inputs.items():
        cleaned, count = redact_question(raw)
        expected = int(name == "synthetic_email")
        if count != expected or EMAIL.search(cleaned) or (expected and REDACTION not in cleaned):
            raise ValueError("Finish redact_question before sending a request.")
        cases[name] = {"question_sent": cleaned, "redactions": count}
    return cases


def call_with_retry(caller, question, url, tries=3, pause=lambda seconds: time.sleep(seconds)):
    """Throttling (429) and server errors (5xx) are retried with a jittered pause: many students share the model quota."""
    for attempt in range(tries):
        status, response = caller(question, top_k=3, url=url, region="us-east-1")
        if status != 429 and status < 500 or attempt == tries - 1:
            return status, response
        pause(2 ** attempt * (1 + random.random()))


def cloud_cases(cases, url, caller=call, pause=lambda seconds: time.sleep(seconds)):
    for result in cases.values():
        status, response = call_with_retry(caller, result["question_sent"], url, pause=pause)
        if status != 200 or "answer" not in response:
            raise ValueError(f"The course RAG endpoint returned HTTP {status}. Ask your group operator.")
        result.update(
            answer=response["answer"],
            stop_reason=response.get("stop_reason"),
            sources=[
                {"source": Path(source.get("uri", "")).name, "excerpt": source.get("excerpt", "")}
                for source in response.get("sources", [])
            ],
        )
    return cases


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", help="show masked inputs without network calls")
    args = parser.parse_args(argv)
    try:
        question = json.loads(args.case.read_text(encoding="utf-8"))["question"]
        if not isinstance(question, str) or not question.strip() or len(question) > 300 or EMAIL.search(question):
            raise ValueError("Use a short question without an email address.")
        cases = build_cases(question.strip())
        mode = "planned_inputs"
        if not args.dry_run:
            url = urlsplit(os.environ.get("RAG_URL", ""))
            if (
                url.scheme != "https"
                or not url.hostname
                or not url.hostname.endswith(".lambda-url.us-east-1.on.aws")
                or url.username
                or url.password
                or url.port
                or url.path not in ("", "/")
                or url.query
                or url.fragment
            ):
                raise ValueError("Set RAG_URL to the approved course Function URL in us-east-1.")
            cases = cloud_cases(cases, url.geturl())
            mode = "bedrock_course_endpoint"
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"mode": mode, "cases": cases}, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
