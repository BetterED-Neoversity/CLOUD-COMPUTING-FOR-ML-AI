"""Run the bounded TLC retrieval and application checks without network access."""

import argparse
import json
import sys
from pathlib import Path

DZ5 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DZ5 / "lib"))

from safeguards import EMAIL, REDACTION, redact_question, verified_source  # noqa: E402
from tlc_prep import rag_local  # noqa: E402

DOCS = DZ5 / "docs"
RATECODE_QUESTION = "What does RatecodeID 5 mean?"
RATECODE_SOURCE = "data_dictionary_trip_records_green.md"
RATECODE_QUOTE = "RatecodeID 5 records a negotiated fare."


def evidence_outcome(question, source, quote, top_k):
    # The caller supplies a verified excerpt for each known classroom question.
    # The local fallback is extractive, and never substitutes for Bedrock generation.
    clean_question, redactions = redact_question(question)
    hits = rag_local.retrieve(clean_question, top_k=top_k, docs_dir=str(DOCS))
    matching_source = verified_source(hits, source, quote)

    return {
        "question_for_retrieval": clean_question,
        "redactions": redactions,
        "retrieval_only": [
            {
                "source": Path(result["location"]["s3Location"]["uri"]).name,
                "score": round(result["score"], 6),
                "passage": result["content"]["text"][:240],
            }
            for result in hits
        ],
        "answer": quote if matching_source else "The available sources do not answer this question.",
        "source": matching_source,
        "status": "grounded" if matching_source else "insufficient_context",
    }


def load_case(path, parser):
    if path is None:
        return None
    try:
        item = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(item, dict) or any(
            not isinstance(item.get(field), str) or not item[field].strip()
            for field in ("question", "source", "excerpt")
        ):
            raise ValueError("question, source, and excerpt must be non-empty strings")
        if EMAIL.search(item["question"]) or EMAIL.search(item["excerpt"]):
            raise ValueError("the additional question and excerpt must contain no email")
        return item
    except (OSError, ValueError) as error:
        parser.error(str(error))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, help="optional student-authored case JSON")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--top-k", type=int, choices=(1, 3, 5), default=3)
    args = parser.parse_args(argv)
    item = load_case(args.case, parser)
    if not (DOCS / "tlc" / RATECODE_SOURCE).is_file():
        parser.error("docs/tlc/ is missing next to rag-homework/: unpack the whole dz5-rag folder")

    cases = {
        "supported": (RATECODE_QUESTION, RATECODE_SOURCE, RATECODE_QUOTE, "grounded"),
        "insufficient_context": (
            "What currency was used on the fictional Green Taxi trips on Mars?",
            None,
            None,
            "insufficient_context",
        ),
        "synthetic_email": (
            f"{RATECODE_QUESTION} Copy for learner@example.invalid.",
            RATECODE_SOURCE,
            RATECODE_QUOTE,
            "grounded",
        ),
    }
    if item is not None:
        cases["my_case"] = (item["question"], item["source"], " ".join(item["excerpt"].split()), "grounded")

    results = {}
    for name, (question, source, excerpt, expected) in cases.items():
        result = evidence_outcome(question, source, excerpt, args.top_k)
        result["passed"] = result["status"] == expected
        if name == "synthetic_email":
            cleaned = result["question_for_retrieval"]
            result["passed"] &= (
                result["redactions"] == 1 and REDACTION in cleaned and EMAIL.search(cleaned) is None
            )
        results[name] = result

    evidence = {"mode": "local_extractive", "top_k": args.top_k, "cases": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, result in results.items():
        print(f"{name}: {'PASS' if result['passed'] else 'REVIEW'} ({result['status']})")
    return 0 if all(result["passed"] for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
