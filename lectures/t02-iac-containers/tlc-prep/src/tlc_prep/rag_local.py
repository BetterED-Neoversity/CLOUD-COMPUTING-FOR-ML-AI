"""Local fallback of the RAG service: BM25 over the text documents of docs/, no AWS, no tokens.

It returns what Bedrock Retrieve returns (content.text, location.s3Location.uri, score,
metadata from the .metadata.json sidecars), and a canned «answer» that lists the chunks, so
the handler, the evaluation script and the cost formula can be debugged before the first
paid call. It reads .md, .txt and .csv files; a PDF needs the parser of the knowledge base.

    RAG_BACKEND=local RAG_DOCS_DIR=docs python -m tlc_prep.rag_api "Що лежить у зоні docs/?"
"""
import json
import math
import os
import re
from collections import Counter
from pathlib import Path

CHUNK_CHARS = 1200   # ≈ 300 tokens, the chunk size of the knowledge base
OVERLAP_CHARS = 240  # 20 % overlap
TEXT_SUFFIXES = (".md", ".txt", ".csv")
_WORD = re.compile(r"\w+", re.UNICODE)
_index = {}


def tokens(text):
    return [w.lower() for w in _WORD.findall(text)]


def chunks(text):
    if len(text) <= CHUNK_CHARS:
        return [text]
    out, start = [], 0
    while start < len(text):
        out.append(text[start:start + CHUNK_CHARS])
        start += CHUNK_CHARS - OVERLAP_CHARS
    return out


def sidecar(path):
    meta = path.with_name(path.name + ".metadata.json")
    if meta.exists():
        return json.loads(meta.read_text(encoding="utf-8")).get("metadataAttributes", {})
    return {}


def load(docs_dir):
    docs_dir = Path(docs_dir)
    items = []
    for path in sorted(docs_dir.rglob("*")):
        if path.suffix not in TEXT_SUFFIXES or path.name.endswith(".metadata.json"):
            continue
        metadata = sidecar(path)
        uri = "file://" + path.relative_to(docs_dir).as_posix()
        for text in chunks(path.read_text(encoding="utf-8")):
            items.append({"text": text, "uri": uri, "metadata": metadata, "tf": Counter(tokens(text))})
    return items


def bm25(query, items, k1=1.5, b=0.75):
    n = len(items)
    avg = sum(sum(i["tf"].values()) for i in items) / max(n, 1)
    df = Counter(term for i in items for term in i["tf"])
    scores = []
    for item in items:
        length = sum(item["tf"].values())
        score = 0.0
        for term in set(tokens(query)):
            if term not in item["tf"]:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            tf = item["tf"][term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avg))
        scores.append(score)
    return scores


def retrieve(question, top_k=5, language=None, docs_dir=None):
    docs_dir = docs_dir or os.environ.get("RAG_DOCS_DIR", "docs")
    if docs_dir not in _index:
        _index[docs_dir] = load(docs_dir)
    items = [i for i in _index[docs_dir] if language is None or i["metadata"].get("language") == language]
    ranked = sorted(zip(bm25(question, items), items), key=lambda pair: -pair[0])[:top_k]
    return [{
        "content": {"text": item["text"]},
        "location": {"type": "S3", "s3Location": {"uri": item["uri"]}},
        "score": round(score, 4),
        "metadata": item["metadata"],
    } for score, item in ranked if score > 0]


def generate(prompt):
    sources = re.findall(r"^\[(\d+)\] \((.+?)\)$", prompt, flags=re.M)
    listed = "; ".join(f"[{n}] {uri}" for n, uri in sources) or "none"
    return {
        "text": f"LOCAL MODE: no model was called. Retrieved sources: {listed}.",
        "stop_reason": "end_turn",
        # The prompt the model would get, ≈ 4 bytes per token: enough to exercise the cost formula.
        "usage": {"inputTokens": max(1, len(prompt.encode("utf-8")) // 4), "outputTokens": 0},
        "first_token_ms": None,
        "model_ms": None,
    }
