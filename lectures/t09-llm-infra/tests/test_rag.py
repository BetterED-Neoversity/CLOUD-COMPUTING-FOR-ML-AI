"""Offline tests of the RAG modules: stubbed AWS clients, local documents, no network.

    PYTHONPATH=../t02-iac-containers/tlc-prep/src python -m unittest discover -s tests -v

They pass only when the three TODOs of the lab are done: run them as the self-check.
"""
import io
import json
import logging
import os
import sys
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

import boto3
from botocore.stub import ANY, Stubber

HERE = Path(__file__).resolve().parent.parent
logging.disable(logging.CRITICAL)
PRICES = {"input_per_1k": 0.00006, "output_per_1k": 0.00024, "query_embed_per_1k": 0.00002, "vector_query": 0.0000025}
ENV = {
    "KB_ID": "KBTEST1234", "DATA_SOURCE_ID": "DSTEST1234",
    "MODEL_ARN": "arn:aws:bedrock:us-east-1:111122223333:application-inference-profile/proftest1234",
    "MAX_TOKENS": "512", "TOP_K": "5", "METRIC_NAMESPACE": "TLC/RAG", "AWS_LAMBDA_FUNCTION_NAME": "tlc-rag-api",
    "PRICE_INPUT_PER_1K": "0.00006", "PRICE_OUTPUT_PER_1K": "0.00024",
    "PRICE_QUERY_EMBED_PER_1K": "0.00002", "PRICE_VECTOR_QUERY": "0.0000025",
    "AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
}


class Context:
    aws_request_id = "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"


class Cost(unittest.TestCase):
    """TODO(3): the cost formula."""

    def test_formula(self):
        from tlc_prep import rag_api

        usage = {"inputTokens": 2000, "outputTokens": 300}
        # 2000 × 0.00006/1000 + 300 × 0.00024/1000 + 10 × 0.00002/1000 + 0.0000025
        #   = 0.00012 + 0.000072 + 0.0000002 + 0.0000025
        self.assertAlmostEqual(rag_api.request_cost(usage, PRICES, 10), 0.0001947, places=10)

    def test_no_tokens_still_costs_the_vector_query(self):
        from tlc_prep import rag_api

        self.assertAlmostEqual(rag_api.request_cost({}, PRICES, 0), 0.0000025, places=10)

    def test_output_tokens_cost_more(self):
        from tlc_prep import rag_api

        self.assertGreater(rag_api.request_cost({"outputTokens": 100}, PRICES, 0),
                           rag_api.request_cost({"inputTokens": 100}, PRICES, 0))


class Requests(unittest.TestCase):
    def setUp(self):
        from tlc_prep import rag_api

        self.api = rag_api
        self.cfg = {"top_k": 5, "max_tokens": 512}

    def test_valid_request(self):
        request = self.api.parse_request({"body": json.dumps({"question": " Що таке docs/? ", "language": "uk"})}, self.cfg)
        self.assertEqual(request, {"question": "Що таке docs/?", "top_k": 5, "language": "uk", "max_tokens": 512})

    def test_base64_body(self):
        import base64

        body = base64.b64encode(json.dumps({"question": "q"}).encode()).decode()
        self.assertEqual(self.api.parse_request({"body": body, "isBase64Encoded": True}, self.cfg)["question"], "q")

    def test_caller_cannot_raise_max_tokens(self):
        request = self.api.parse_request({"body": json.dumps({"question": "q", "max_tokens": 1024})}, self.cfg)
        self.assertEqual(request["max_tokens"], 512)

    def test_bad_requests(self):
        for body in ['{}', '{"question": ""}', 'not json', '[1]', '{"question": "q", "top_k": 50}',
                     '{"question": "q", "language": "de"}']:
            with self.subTest(body=body), self.assertRaises(self.api.BadRequest):
                self.api.parse_request({"body": body}, self.cfg)


def stream_events(text_parts, usage, stop="end_turn"):
    events = [{"messageStart": {"role": "assistant"}}]
    events += [{"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": t}}} for t in text_parts]
    events += [{"messageStop": {"stopReason": stop}},
               {"metadata": {"usage": usage, "metrics": {"latencyMs": 420}}}]
    return events


class Handler(unittest.TestCase):
    """Retrieve + ConverseStream with stubbed clients: the request Bedrock receives and the response."""

    def setUp(self):
        patcher = unittest.mock.patch.dict(os.environ, ENV, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        from tlc_prep import rag_api

        self.api = rag_api
        self.runtime = boto3.client("bedrock-runtime", region_name="us-east-1")
        self.agent = boto3.client("bedrock-agent-runtime", region_name="us-east-1")
        self.ssm = boto3.client("ssm", region_name="us-east-1")
        rag_api._clients.clear()
        rag_api._guardrail.clear()
        rag_api._clients.update({"bedrock-runtime": self.runtime, "bedrock-agent-runtime": self.agent, "ssm": self.ssm})
        self.addCleanup(rag_api._clients.clear)
        self.addCleanup(rag_api._guardrail.clear)

    def test_answer_with_sources_cost_and_emf(self):
        retrieved = {"retrievalResults": [{
            "content": {"text": "RatecodeID 5 = Negotiated fare"},
            "location": {"type": "S3", "s3Location": {"uri": "s3://tlc-data-x/docs/tlc/data_dictionary_trip_records_green.pdf"}},
            "score": 0.71, "metadata": {"language": "en"}}]}
        with Stubber(self.agent) as agent, unittest.mock.patch.object(
                self.runtime, "converse_stream",
                return_value={"stream": stream_events(["Negotiated ", "fare [1]."], {"inputTokens": 400, "outputTokens": 8})}
        ) as converse:
            agent.add_response("retrieve", retrieved, {
                "knowledgeBaseId": "KBTEST1234",
                "retrievalQuery": {"text": "What does RatecodeID 5 mean?"},
                "retrievalConfiguration": {"vectorSearchConfiguration": {
                    "numberOfResults": 5, "filter": {"equals": {"key": "language", "value": "en"}}}},
            })
            out = io.StringIO()
            with redirect_stdout(out):
                response = self.api.handler(
                    {"body": json.dumps({"question": "What does RatecodeID 5 mean?", "language": "en"})}, Context())
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["answer"], "Negotiated fare [1].")
        self.assertEqual(body["stop_reason"], "end_turn")
        self.assertEqual(body["usage"]["input_tokens"], 400)
        self.assertTrue(body["sources"][0]["uri"].endswith("data_dictionary_trip_records_green.pdf"))
        self.assertEqual(body["model"], ENV["MODEL_ARN"])
        self.assertIsNotNone(body["latency_ms"]["first_token"])

        kwargs = converse.call_args.kwargs
        self.assertEqual(kwargs["modelId"], ENV["MODEL_ARN"], "the profile ARN, not a model ID")
        self.assertEqual(kwargs["inferenceConfig"]["maxTokens"], 512)
        self.assertIn("[1] (s3://tlc-data-x/docs/tlc/data_dictionary_trip_records_green.pdf)",
                      kwargs["messages"][0]["content"][0]["text"])

        emf = json.loads(out.getvalue().strip().splitlines()[-1])
        directive = emf["_aws"]["CloudWatchMetrics"][0]
        self.assertEqual((directive["Namespace"], directive["Dimensions"]), ("TLC/RAG", [["Function"]]))
        self.assertEqual(emf["Function"], "tlc-rag-api")
        self.assertEqual(emf["CostUSD"], body["cost_usd"])
        self.assertGreater(body["cost_usd"], 0)

    def test_causal_answer_keeps_only_verbatim_cited_evidence(self):
        cause = "За самим записом із нулем причину встановити неможливо."
        handling = "Рядки з нульовою відстанню потрапляють у карантин."
        retrieved = {"retrievalResults": [{"content": {"text": f"{cause} {handling}"}}]}
        selection = f"[1] {cause} [1] Несправність таксометра.\n[2] {handling} [1] {handling}"
        with Stubber(self.agent) as agent, unittest.mock.patch.object(
                self.runtime, "converse_stream",
                return_value={"stream": stream_events([selection], {"inputTokens": 30, "outputTokens": 60})}
        ) as converse, redirect_stdout(io.StringIO()):
            agent.add_response("retrieve", retrieved)
            response = self.api.handler(
                {"body": json.dumps({"question": "Чому відстань нульова і як обробити запис?"})}, Context())
        self.assertEqual(converse.call_args.kwargs["system"], [{"text": self.api.CAUSAL_PROMPT}])
        self.assertEqual(json.loads(response["body"])["answer"], f"{cause} [1]\n{handling} [1]")

    def converse_kwargs(self, guardrail_response):
        """One request with GUARDRAIL_PARAM set; returns the kwargs ConverseStream received."""
        retrieved = {"retrievalResults": []}
        with unittest.mock.patch.dict(os.environ, {"GUARDRAIL_PARAM": "/tlc/rag/guardrail"}), \
                Stubber(self.agent) as agent, Stubber(self.ssm) as ssm, unittest.mock.patch.object(
                self.runtime, "converse_stream",
                return_value={"stream": stream_events(["ok"], {"inputTokens": 10, "outputTokens": 1})}) as converse:
            agent.add_response("retrieve", retrieved)
            guardrail_response(ssm)
            with redirect_stdout(io.StringIO()):
                response = self.api.handler({"body": json.dumps({"question": "q"})}, Context())
        self.assertEqual(response["statusCode"], 200)
        return converse.call_args.kwargs

    def test_guardrail_of_topic_10_is_applied_when_the_parameter_exists(self):
        kwargs = self.converse_kwargs(lambda ssm: ssm.add_response(
            "get_parameter", {"Parameter": {"Name": "/tlc/rag/guardrail", "Type": "String", "Value": '{"id": "gr123abc", "version": 2}'}},
            {"Name": "/tlc/rag/guardrail"}))
        self.assertEqual(kwargs["guardrailConfig"], {"guardrailIdentifier": "gr123abc", "guardrailVersion": "2"})
        self.assertEqual(kwargs["system"], [{"text": self.api.SYSTEM_PROMPT}])
        self.assertEqual(kwargs["messages"][0]["content"], [
            {"guardContent": {"text": {"text": "Sources:\n\n\n\nQuestion: q"}}},
        ])

    def test_guardrail_config_errors_prevent_model_invocation_and_are_retried(self):
        parameter = "/tlc/rag/guardrail"
        with unittest.mock.patch.dict(os.environ, {"GUARDRAIL_PARAM": parameter}), \
                Stubber(self.agent) as agent, Stubber(self.ssm) as ssm, unittest.mock.patch.object(
                    self.runtime, "converse_stream") as converse:
            for _ in range(2):
                agent.add_response("retrieve", {"retrievalResults": []})
            ssm.add_client_error("get_parameter", service_error_code="AccessDeniedException")
            ssm.add_response("get_parameter", {"Parameter": {"Value": '{"id": "", "version": 2}'}})
            for expected in ("AccessDeniedException", "ValueError"):
                with self.subTest(expected=expected):
                    response = self.api.handler({"body": '{"question": "q"}'}, Context())
                    self.assertEqual(response["statusCode"], 502)
                    self.assertEqual(json.loads(response["body"])["error"], expected)
            ssm.assert_no_pending_responses()
            converse.assert_not_called()

    def test_guardrail_intervention_omits_source_excerpts(self):
        retrieved = {"retrievalResults": [{
            "content": {"text": "Internal excerpt"},
            "location": {"type": "S3", "s3Location": {"uri": "s3://test/docs/context.md"}},
        }]}
        with Stubber(self.agent) as agent, unittest.mock.patch.object(
                self.runtime, "converse_stream",
                return_value={"stream": stream_events(["Blocked."], {}, stop="guardrail_intervened")}):
            agent.add_response("retrieve", retrieved)
            with redirect_stdout(io.StringIO()):
                response = self.api.handler({"body": '{"question": "q"}'}, Context())
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"])["sources"], [])

    def test_guardrail_is_reread_after_the_cache_expires(self):
        """A guardrail created after the last read applies within GUARDRAIL_CACHE_S, without a cold start."""
        self.converse_kwargs(lambda ssm: ssm.add_client_error(
            "get_parameter", service_error_code="ParameterNotFound", http_status_code=400))
        self.api._guardrail["read_at"] -= self.api.GUARDRAIL_CACHE_S
        kwargs = self.converse_kwargs(lambda ssm: ssm.add_response(
            "get_parameter", {"Parameter": {"Name": "/tlc/rag/guardrail", "Type": "String", "Value": '{"id": "gr123abc", "version": 3}'}},
            {"Name": "/tlc/rag/guardrail"}))
        self.assertEqual(kwargs["guardrailConfig"]["guardrailVersion"], "3")

    def test_guardrail_is_cached_within_a_minute(self):
        self.converse_kwargs(lambda ssm: ssm.add_client_error(
            "get_parameter", service_error_code="ParameterNotFound", http_status_code=400))
        kwargs = self.converse_kwargs(lambda ssm: None)
        self.assertNotIn("guardrailConfig", kwargs)

    def test_no_parameter_means_no_guardrail(self):
        kwargs = self.converse_kwargs(lambda ssm: ssm.add_client_error(
            "get_parameter", service_error_code="ParameterNotFound", http_status_code=400))
        self.assertNotIn("guardrailConfig", kwargs)
        self.assertEqual(kwargs["messages"][0]["content"], [{"text": "Sources:\n\n\n\nQuestion: q"}])

    def test_throttling_is_429(self):
        with Stubber(self.agent) as agent:
            agent.add_client_error("retrieve", service_error_code="ThrottlingException", http_status_code=429)
            response = self.api.handler({"body": json.dumps({"question": "q"})}, Context())
        self.assertEqual(response["statusCode"], 429)
        self.assertEqual(json.loads(response["body"])["error"], "ThrottlingException")

    def test_bad_request_is_400(self):
        response = self.api.handler({"body": "{}"}, Context())
        self.assertEqual(response["statusCode"], 400)


class Sync(unittest.TestCase):
    def setUp(self):
        patcher = unittest.mock.patch.dict(os.environ, ENV, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        from tlc_prep import kb_sync

        self.sync = kb_sync
        self.client = boto3.client("bedrock-agent", region_name="us-east-1")
        self.records = [{"messageId": f"m{n}", "body": json.dumps({
            "detail-type": "Object Created", "detail": {"object": {"key": f"docs/course/f{n}.md"}}})} for n in range(3)]

    def list_params(self):
        return {"knowledgeBaseId": "KBTEST1234", "dataSourceId": "DSTEST1234", "maxResults": 1,
                "filters": [{"attribute": "STATUS", "operator": "EQ", "values": ["STARTING", "IN_PROGRESS", "STOPPING"]}]}

    def test_one_job_for_the_whole_batch(self):
        with Stubber(self.client) as stub:
            stub.add_response("list_ingestion_jobs", {"ingestionJobSummaries": []}, self.list_params())
            stub.add_response("start_ingestion_job", {"ingestionJob": {
                "knowledgeBaseId": "KBTEST1234", "dataSourceId": "DSTEST1234", "ingestionJobId": "JOB1",
                "status": "STARTING", "startedAt": "2000-01-01T00:00:00Z", "updatedAt": "2000-01-01T00:00:00Z"}},
                {"knowledgeBaseId": "KBTEST1234", "dataSourceId": "DSTEST1234", "description": ANY, "clientToken": ANY})
            result = self.sync.handler({"Records": self.records}, Context(), client=self.client)
            stub.assert_no_pending_responses()
        self.assertEqual(result, {"batchItemFailures": []})

    def test_running_job_returns_the_batch_to_the_queue(self):
        with Stubber(self.client) as stub:
            stub.add_response("list_ingestion_jobs", {"ingestionJobSummaries": [{
                "knowledgeBaseId": "KBTEST1234", "dataSourceId": "DSTEST1234", "ingestionJobId": "JOB0",
                "status": "IN_PROGRESS", "startedAt": "2000-01-01T00:00:00Z", "updatedAt": "2000-01-01T00:00:00Z"}]},
                self.list_params())
            result = self.sync.handler({"Records": self.records}, Context(), client=self.client)
        self.assertEqual([f["itemIdentifier"] for f in result["batchItemFailures"]], ["m0", "m1", "m2"])

    def test_conflict_on_start_returns_the_batch(self):
        with Stubber(self.client) as stub:
            stub.add_response("list_ingestion_jobs", {"ingestionJobSummaries": []}, self.list_params())
            stub.add_client_error("start_ingestion_job", service_error_code="ConflictException", http_status_code=409)
            result = self.sync.handler({"Records": self.records}, Context(), client=self.client)
        self.assertEqual(len(result["batchItemFailures"]), 3)


class LocalFallback(unittest.TestCase):
    """The local backend over the documents of the lab: retrieval with sidecar metadata."""

    def setUp(self):
        from tlc_prep import rag_local

        self.local = rag_local
        self.docs = str(HERE / "docs")
        rag_local._index.clear()

    def test_ukrainian_question_finds_the_course_reference(self):
        results = self.local.retrieve("Які три теги мають усі ресурси курсу?", 3, None, self.docs)
        self.assertTrue(results)
        self.assertEqual(results[0]["location"]["s3Location"]["uri"], "file://course/course-system-uk.md")
        self.assertEqual(results[0]["metadata"]["language"], "uk")

    def test_language_filter(self):
        self.assertEqual(self.local.retrieve("docs", 3, "en", self.docs), [])

    def test_handler_in_local_mode(self):
        with unittest.mock.patch.dict(os.environ, {"RAG_BACKEND": "local", "RAG_DOCS_DIR": self.docs}):
            with redirect_stdout(io.StringIO()):
                response = __import__("tlc_prep.rag_api", fromlist=["handler"]).handler(
                    {"body": json.dumps({"question": "Де лежить місячний manifest валідованих даних?"})}, Context())
        body = json.loads(response["body"])
        self.assertEqual(response["statusCode"], 200)
        self.assertTrue(body["answer"].startswith("LOCAL MODE"))
        self.assertIn("course-system-uk.md", body["sources"][0]["uri"])


class Questions(unittest.TestCase):
    def test_ten_questions_five_per_language(self):
        questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
        self.assertEqual(len(questions), 10)
        self.assertEqual(sorted(q["language"] for q in questions), ["en"] * 5 + ["uk"] * 5)
        self.assertEqual(len({q["id"] for q in questions}), 10)

    def test_ukrainian_answers_are_in_the_reference(self):
        text = (HERE / "docs" / "course" / "course-system-uk.md").read_text(encoding="utf-8").lower()
        for q in json.loads((HERE / "questions.json").read_text(encoding="utf-8")):
            if q["language"] == "uk":
                for fragment in q["expect"]:
                    with self.subTest(id=q["id"], fragment=fragment):
                        self.assertIn(fragment.lower(), text)

    def test_eval_scoring(self):
        sys.path.insert(0, str(HERE / "scripts"))
        import eval as evaluation

        q = {"id": "uk-3", "language": "uk", "source": "course-system-uk.md", "expect": ["course", "owner"]}
        row = evaluation.score(q, 200, {"answer": "Теги course, component і owner [1].",
                                        "sources": [{"uri": "s3://b/docs/course/course-system-uk.md"}]})
        self.assertEqual((row["hit"], row["answer_ok"]), (1, 1))
        row = evaluation.score(q, 502, {"error": "AccessDeniedException"})
        self.assertEqual((row["hit"], row["answer_ok"]), (0, 0))


class Metadata(unittest.TestCase):
    def test_sidecars_parse_and_stay_small(self):
        for path in (HERE / "docs").rglob("*.metadata.json"):
            with self.subTest(path=path.name):
                attributes = json.loads(path.read_text(encoding="utf-8"))["metadataAttributes"]
                self.assertIn(attributes["language"], ("uk", "en"))
                # S3 Vectors in a knowledge base: at most 1 KB of custom metadata and 35 keys per vector
                self.assertLess(len(json.dumps(attributes).encode()), 1024)
                self.assertLessEqual(len(attributes), 35)


if __name__ == "__main__":
    unittest.main()
