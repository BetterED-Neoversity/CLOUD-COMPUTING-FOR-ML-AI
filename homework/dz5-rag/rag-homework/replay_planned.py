"""Operator tool: send the planned inputs of a group member to the group's RAG service.

    python rag-homework/replay_planned.py --planned planned.json --out evidence/replayed-<nick>.json

The member produced planned.json with `check_cloud.py --dry-run`. Only the three question
strings are used: the file is data, none of the member's code is imported or run. The result
holds the answer, the stop reason and the source names with short excerpts, without the
service URL, ARNs or account numbers. Run it with the credentials that may call the
Function URL (the operator's).
"""

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

DZ5 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DZ5 / "scripts"))

EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
NAMES = ("supported", "insufficient_context", "synthetic_email")
SECRET = re.compile(r"https?://\S+|arn:aws[\w-]*:\S+|\b\d{12}\b")


def load_planned(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, dict) or sorted(cases) != sorted(NAMES):
        raise ValueError("planned.json must hold exactly the cases " + ", ".join(NAMES))
    questions = {}
    for name in NAMES:
        question = cases[name].get("question_sent") if isinstance(cases[name], dict) else None
        if not isinstance(question, str) or not question.strip() or len(question) > 300:
            raise ValueError(f"{name}: question_sent must be a string of 1-300 characters")
        if EMAIL.search(question):
            raise ValueError(f"{name}: question_sent contains an email address; the member must finish redact_question")
        questions[name] = question.strip()
    return questions


def clean(text):
    return SECRET.sub("[removed]", text)


def check_url(raw):
    url = urlsplit(raw)
    if (url.scheme != "https" or not url.hostname or not url.hostname.endswith(".lambda-url.us-east-1.on.aws")
            or url.username or url.password or url.port or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("RAG_URL must be the Function URL of your own stack in us-east-1.")
    return url.geturl()


def replay(questions, url, caller, pause=time.sleep, tries=3):
    results = {}
    for name, question in questions.items():
        for attempt in range(tries):
            status, response = caller(question, top_k=3, url=url, region="us-east-1")
            if (status != 429 and status < 500) or attempt == tries - 1:
                break
            pause(2 ** attempt * (1 + random.random()))
        if status != 200 or "answer" not in response:
            raise ValueError(f"{name}: the service returned HTTP {status}")
        results[name] = {
            "question_sent": question,
            "answer": clean(response["answer"]),
            "stop_reason": response.get("stop_reason"),
            "sources": [{"source": Path(s.get("uri", "")).name, "excerpt": clean(s.get("excerpt", ""))[:200]}
                        for s in response.get("sources", [])],
        }
    return results


def main(argv=None, caller=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--planned", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        questions = load_planned(args.planned)
        url = check_url(os.environ.get("RAG_URL") or function_url())
        if caller is None:
            from ask import call as caller
        results = replay(questions, url, caller)
    except (KeyError, OSError, ValueError, json.JSONDecodeError, AttributeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"mode": "replayed_by_operator", "cases": results}, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(f"written: {args.out}")
    return 0


def function_url():
    from ask import function_url as read

    return read()


if __name__ == "__main__":
    raise SystemExit(main())
