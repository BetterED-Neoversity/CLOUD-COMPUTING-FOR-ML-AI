"""Run the control questions against the RAG service and score them.

    python scripts/eval.py                 # the deployed service (signed calls, costs tokens)
    python scripts/eval.py --local         # tlc_prep.rag_local over docs/: retrieval only, no AWS

For every question: did the expected document come back among the top_k sources (hit@k),
does the answer contain every expected fragment (case-insensitive), tokens and $ of the
request. Writes evidence/eval.csv and prints hit@k and the answer score per language.
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

FIELDS = ["id", "language", "hit", "answer_ok", "input_tokens", "output_tokens", "cost_usd",
          "first_token_ms", "total_ms", "top_source", "answer"]


def score(question, status, body, *, local=False):
    sources = [s.get("uri", "") for s in body.get("sources", [])]
    answer = body.get("answer", "")
    expected_source = Path(question["source"]).name
    if local and expected_source.endswith(".pdf"):
        expected_source = Path(expected_source).with_suffix(".md").name
    hit = status == 200 and any(uri.rsplit("/", 1)[-1] == expected_source for uri in sources)
    answer_ok = status == 200 and all(fragment.lower() in answer.lower() for fragment in question["expect"])
    usage, latency = body.get("usage", {}), body.get("latency_ms", {})
    return {
        "id": question["id"], "language": question["language"], "hit": int(hit),
        "answer_ok": None if local else int(answer_ok),
        "input_tokens": None if local else usage.get("input_tokens", 0),
        "output_tokens": None if local else usage.get("output_tokens", 0),
        "cost_usd": None if local else body.get("cost_usd", 0),
        "first_token_ms": None if local else latency.get("first_token"),
        "total_ms": latency.get("total"), "top_source": sources[0] if sources else "",
        "answer": answer.replace("\n", " ")[:300] if status == 200 else f"HTTP {status}: {body.get('error')}",
    }


def summary(rows, *, local=False):
    lines = []
    for language in sorted({r["language"] for r in rows}):
        part = [r for r in rows if r["language"] == language]
        hits = f"{language}: hit@k {sum(r['hit'] for r in part)}/{len(part)}"
        lines.append(hits if local else f"{hits}, keyword matches {sum(r['answer_ok'] for r in part)}/{len(part)}")
    if local:
        return lines + ["Local BM25 retrieval only; no model, token usage or AWS cost measured."]
    total_cost = sum(float(r["cost_usd"] or 0) for r in rows)
    lines.append(f"calculated cost of the run: ${total_cost:.6f} for {len(rows)} requests "
                 f"(${total_cost / max(len(rows), 1):.6f} per request)")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", default="questions.json")
    parser.add_argument("--out", default="evidence/eval.csv")
    parser.add_argument("--local", action="store_true", help="tlc_prep.rag_local over docs/, no AWS")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args(argv)

    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    rows, failed = [], 0
    for question in questions:
        if args.local:
            from tlc_prep import rag_local

            started = time.monotonic()
            matches = rag_local.retrieve(question["question"], args.top_k)
            body = {
                "sources": [{"uri": match["location"]["s3Location"]["uri"]} for match in matches],
                "latency_ms": {"total": round((time.monotonic() - started) * 1000)},
            }
            status = 200
        else:
            from ask import call

            status, body = call(question["question"], args.top_k)
        failed += status != 200
        rows.append(score(question, status, body, local=args.local))

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for line in summary(rows, local=args.local):
        print(line)
    print(f"written: {args.out}")
    if failed:
        print(f"{failed} requests returned a non-200 status; see the CSV.", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
