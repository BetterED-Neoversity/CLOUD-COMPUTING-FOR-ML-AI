"""RAG service of Topic 9: Lambda behind a Function URL with AWS_IAM.

One request: Retrieve from the knowledge base -> ConverseStream through the application
inference profile -> the answer collected in the function -> one EMF record with the
calculated $ of the request -> JSON response.

Configuration comes from the environment (stack rag sets it):
    KB_ID, MODEL_ARN, MAX_TOKENS, TOP_K, METRIC_NAMESPACE, GUARDRAIL_PARAM,
    PRICE_INPUT_PER_1K, PRICE_OUTPUT_PER_1K, PRICE_QUERY_EMBED_PER_1K, PRICE_VECTOR_QUERY.
RAG_BACKEND=local swaps Bedrock for tlc_prep.rag_local (no tokens, no AWS): the same
request and response, a canned answer, for debugging the handler on your machine.

Run locally:
    RAG_BACKEND=local RAG_DOCS_DIR=docs python -m tlc_prep.rag_api "What does RatecodeID 5 mean?"
"""
import base64
import json
import logging
import math
import os
import re
import sys
import time

logger = logging.getLogger()
logger.setLevel(logging.INFO)

SYSTEM_PROMPT = (
    "You are the dataset assistant of a course about NYC TLC taxi trips. "
    "Answer only from the numbered sources below. If they do not contain the answer, say so. "
    "Cite the sources you used as [1], [2]. "
    "Answer in the language of the question, in at most five sentences."
)

CAUSAL_PROMPT = (
    "Answer by selecting evidence from the numbered sources only. "
    "For the cause, copy the exact sentence that establishes the cause or says it cannot be determined. "
    "Then copy the exact sentences that answer any other part, including a validation rule and its outcome if asked. "
    "Start each line with the citation number in brackets followed by a space and the verbatim quote. "
    "For example: [1] The cause cannot be established from the available records. "
    "Keep the source wording, punctuation, and code intact. Omit claims the sources do not support. "
    "Return only the cited lines, with no labels or paraphrasing."
)
CAUSAL_QUESTION = re.compile(r"^(?:why|чому)\b", re.IGNORECASE)
CITED_QUOTE = re.compile(r"(?:^|\s)\[([1-9][0-9]?)\]\s+")

_clients = {}
_guardrail = {}
GUARDRAIL_CACHE_S = 60


def _client(service):
    """boto3 clients are created once per execution environment, not per request."""
    if service not in _clients:
        import boto3
        from botocore.config import Config

        # Standard retry mode: exponential backoff with jitter on throttling.
        _clients[service] = boto3.client(service, config=Config(retries={"mode": "standard", "max_attempts": 4}))
    return _clients[service]


class BadRequest(ValueError):
    pass


def settings():
    env = os.environ
    return {
        "kb_id": env.get("KB_ID", ""),
        "model_arn": env.get("MODEL_ARN", ""),
        "max_tokens": int(env.get("MAX_TOKENS", "512")),
        "top_k": int(env.get("TOP_K", "5")),
        "namespace": env.get("METRIC_NAMESPACE", "TLC/RAG"),
        "function": env.get("AWS_LAMBDA_FUNCTION_NAME", "local"),
        "backend": env.get("RAG_BACKEND", "bedrock"),
        "guardrail_param": env.get("GUARDRAIL_PARAM", ""),
        "prices": {
            "input_per_1k": float(env.get("PRICE_INPUT_PER_1K", "0")),
            "output_per_1k": float(env.get("PRICE_OUTPUT_PER_1K", "0")),
            "query_embed_per_1k": float(env.get("PRICE_QUERY_EMBED_PER_1K", "0")),
            "vector_query": float(env.get("PRICE_VECTOR_QUERY", "0")),
        },
    }


def parse_request(event, cfg):
    """Body of a Function URL event (possibly base64) -> validated request."""
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        request = json.loads(body)
    except json.JSONDecodeError as error:
        raise BadRequest(f"body is not JSON: {error.msg}") from None
    if not isinstance(request, dict):
        raise BadRequest("body must be a JSON object")
    question = request.get("question")
    if not isinstance(question, str) or not question.strip():
        raise BadRequest("question is required")
    if len(question) > 2000:
        raise BadRequest("question is longer than 2000 characters")
    top_k = int(request.get("top_k", cfg["top_k"]))
    if not 1 <= top_k <= 10:
        raise BadRequest("top_k must be 1-10")
    language = request.get("language")
    if language not in (None, "uk", "en"):
        raise BadRequest("language must be uk or en")
    # The caller may ask for less, never for more than the configuration reserves.
    max_tokens = min(int(request.get("max_tokens", cfg["max_tokens"])), cfg["max_tokens"])
    return {"question": question.strip(), "top_k": top_k, "language": language, "max_tokens": max_tokens}


def estimate_tokens(text):
    """Rough token count of the question for the embedding price: ≈ 4 bytes of UTF-8 per token.
    Bedrock does not return the token count of the query embedding, so this part is an estimate."""
    return max(1, math.ceil(len(text.encode("utf-8")) / 4))


def request_cost(usage, prices, query_tokens):
    """Calculated $ of one RAG request (not a bill line).

    usage: inputTokens / outputTokens of the ConverseStream metadata event;
    prices: USD per 1 000 tokens and per vector query, as in settings();
    query_tokens: tokens of the question that Retrieve embeds.
    """
    # >>> TODO(3): input and output tokens at their prices per 1 000, plus the embedding of the question, plus one vector query.
    # starter: return 0.0
    generation = (usage.get("inputTokens", 0) * prices["input_per_1k"]
                  + usage.get("outputTokens", 0) * prices["output_per_1k"]) / 1000
    retrieval = query_tokens * prices["query_embed_per_1k"] / 1000 + prices["vector_query"]
    return round(generation + retrieval, 8)
    # <<< TODO


def guardrail_config(cfg):
    """The guardrail of Topic 10, if it exists.

    The stack govern writes the SSM parameter /<prefix>/rag/guardrail with
    {"id": ..., "version": ...}; this stack never changes. The value is cached for at most
    GUARDRAIL_CACHE_S seconds, so a new guardrail version applies within a minute, and a
    missing parameter (no guardrail yet) is cached the same way.
    """
    name = cfg["guardrail_param"]
    if not name or cfg["backend"] == "local":
        return None

    now = time.monotonic()
    if _guardrail.get("name") == name and now - _guardrail["read_at"] < GUARDRAIL_CACHE_S:
        return _guardrail["value"]

    from botocore.exceptions import ClientError

    value = None
    try:
        parameter = _client("ssm").get_parameter(Name=name)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ParameterNotFound":
            raise
    else:
        try:
            spec = json.loads(parameter["Parameter"]["Value"])
            identifier = spec["id"]
            version = str(spec["version"])
        except (ValueError, TypeError, KeyError):
            raise ValueError("Invalid guardrail parameter") from None
        if (not isinstance(identifier, str) or not identifier.strip()
                or not version.isascii() or not version.isdigit() or version.startswith("0")):
            raise ValueError("Invalid guardrail parameter")
        value = {"guardrailIdentifier": identifier, "guardrailVersion": version}

    _guardrail.update(name=name, value=value, read_at=now)
    return value


def retrieve(request, cfg):
    if cfg["backend"] == "local":
        from tlc_prep import rag_local

        return rag_local.retrieve(request["question"], request["top_k"], request["language"])
    vector_search = {"numberOfResults": request["top_k"]}
    if request["language"]:
        vector_search["filter"] = {"equals": {"key": "language", "value": request["language"]}}
    response = _client("bedrock-agent-runtime").retrieve(
        knowledgeBaseId=cfg["kb_id"],
        retrievalQuery={"text": request["question"]},
        retrievalConfiguration={"vectorSearchConfiguration": vector_search},
    )
    return response["retrievalResults"]


def build_prompt(question, results, *, include_locations=True):
    lines = []
    for number, result in enumerate(results, start=1):
        label = f"[{number}]"
        if include_locations:
            uri = result.get("location", {}).get("s3Location", {}).get("uri", "unknown")
            label = f"{label} ({uri})"
        lines.append(f"{label}\n{result['content']['text']}")
    return "Sources:\n\n" + "\n\n".join(lines) + f"\n\nQuestion: {question}"


def cited_quotes(selection, results):
    """Keep only text that the model copied from the cited source."""
    passages = [" ".join(result["content"]["text"].split()) for result in results]
    quotes = []
    parts = CITED_QUOTE.split(selection)
    for citation, text in zip(parts[1::2], parts[2::2], strict=True):
        number = int(citation)
        quote = " ".join(text.strip().strip('"“”«»').split())
        if quote and number <= len(passages) and quote in passages[number - 1]:
            quotes.append(f"{quote} [{number}]")
    return "\n".join(dict.fromkeys(quotes))


def generate(prompt, max_tokens, cfg, *, system_prompt=SYSTEM_PROMPT):
    """ConverseStream: the answer is collected here; the stream gives the time to first token."""
    if cfg["backend"] == "local":
        from tlc_prep import rag_local

        return rag_local.generate(prompt)
    started = time.monotonic()
    kwargs = {}
    guardrail = guardrail_config(cfg)
    content = {"text": prompt}
    if guardrail:
        kwargs["guardrailConfig"] = guardrail
        content = {"guardContent": {"text": content}}
    response = _client("bedrock-runtime").converse_stream(
        modelId=cfg["model_arn"],
        system=[{"text": system_prompt}],
        messages=[{"role": "user", "content": [content]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2},
        **kwargs,
    )
    parts, first_token_ms, stop_reason, usage, model_ms = [], None, None, {}, None
    for event in response["stream"]:
        if "contentBlockDelta" in event:
            text = event["contentBlockDelta"]["delta"].get("text", "")
            if text and first_token_ms is None:
                first_token_ms = round((time.monotonic() - started) * 1000)
            parts.append(text)
        elif "messageStop" in event:
            stop_reason = event["messageStop"].get("stopReason")
        elif "metadata" in event:
            usage = event["metadata"].get("usage", {})
            model_ms = event["metadata"].get("metrics", {}).get("latencyMs")
    return {"text": "".join(parts), "stop_reason": stop_reason, "usage": usage,
            "first_token_ms": first_token_ms, "model_ms": model_ms}


def emf_record(cfg, request_id, cost, usage):
    """One CloudWatch embedded metric format record: metric CostUSD, dimension Function.
    Printed as one JSON line; Lambda passes JSON lines through unchanged."""
    return {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": cfg["namespace"],
                "Dimensions": [["Function"]],
                "Metrics": [{"Name": "CostUSD", "Unit": "None"}],
            }],
        },
        "Function": cfg["function"],
        "CostUSD": cost,
        "request_id": request_id,
        "input_tokens": usage.get("inputTokens", 0),
        "output_tokens": usage.get("outputTokens", 0),
    }


def answer(event, request_id, cfg=None):
    cfg = cfg or settings()
    started = time.monotonic()
    request = parse_request(event, cfg)

    t0 = time.monotonic()
    results = retrieve(request, cfg)
    retrieve_ms = round((time.monotonic() - t0) * 1000)

    question = request["question"]
    causal = CAUSAL_QUESTION.match(question) if cfg["backend"] == "bedrock" else None
    prompt = build_prompt(question, results, include_locations=not causal)
    generated = generate(prompt, request["max_tokens"], cfg,
                         system_prompt=CAUSAL_PROMPT if causal else SYSTEM_PROMPT)
    usage = generated["usage"]
    cost = request_cost(usage, cfg["prices"], estimate_tokens(request["question"]))
    print(json.dumps(emf_record(cfg, request_id, cost, usage)), flush=True)

    sources = []
    blocked = generated["stop_reason"] in {"guardrail_intervened", "content_filtered"}
    visible_results = [] if blocked else results
    text = generated["text"]
    if causal and not blocked:
        unavailable = ("Причину неможливо встановити з наданих джерел." if causal[0].casefold() == "чому"
                       else "The cause cannot be determined from the provided sources.")
        text = cited_quotes(text, visible_results) or unavailable
    for result in visible_results:
        metadata = result.get("metadata", {})
        sources.append({
            "uri": result.get("location", {}).get("s3Location", {}).get("uri", ""),
            "score": result.get("score", 0.0),
            "language": metadata.get("language"),
            "excerpt": result["content"]["text"][:200],
        })
    return {
        "request_id": request_id,
        "answer": text,
        "stop_reason": generated["stop_reason"],
        "sources": sources,
        "usage": {
            "input_tokens": usage.get("inputTokens", 0),
            "output_tokens": usage.get("outputTokens", 0),
            "cache_read_input_tokens": usage.get("cacheReadInputTokens", 0),
            "cache_write_input_tokens": usage.get("cacheWriteInputTokens", 0),
        },
        "latency_ms": {
            "retrieve": retrieve_ms,
            "first_token": generated["first_token_ms"],
            "model": generated["model_ms"],
            "total": round((time.monotonic() - started) * 1000),
        },
        "cost_usd": cost,
        "model": cfg["model_arn"] or cfg["backend"],
    }


def _response(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body, ensure_ascii=False)}


def handler(event, context):
    request_id = getattr(context, "aws_request_id", "local")
    try:
        body = answer(event, request_id)
    except BadRequest as error:
        logger.warning("bad_request", extra={"request_id": request_id, "reason": str(error)})
        return _response(400, {"error": "bad_request", "message": str(error), "request_id": request_id})
    except Exception as error:  # noqa: BLE001 - every failure is logged and returned as JSON
        code = getattr(error, "response", {}).get("Error", {}).get("Code", type(error).__name__)
        status = 429 if code == "ThrottlingException" else 502
        logger.exception("rag_failed", extra={"request_id": request_id, "error_code": code})
        return _response(status, {"error": code, "message": str(error), "request_id": request_id})
    logger.info("rag_answered", extra={
        "request_id": request_id, "input_tokens": body["usage"]["input_tokens"],
        "output_tokens": body["usage"]["output_tokens"], "cost_usd": body["cost_usd"],
        "stop_reason": body["stop_reason"], "latency_ms": body["latency_ms"]})
    return _response(200, body)


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What does RatecodeID 5 mean?"
    result = handler({"body": json.dumps({"question": question})}, None)
    print(json.dumps(json.loads(result["body"]), ensure_ascii=False, indent=2))
