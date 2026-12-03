"""Offline tests of the operator tools: ops.py, replay_planned.py and the retry of check_cloud.py."""
import contextlib
import datetime
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE / "scripts"), str(HERE / "rag-homework")]

import ops  # noqa: E402
import replay_planned  # noqa: E402


def done(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


class Script:
    """A fake `run`: answers the aws calls in order and remembers them."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        return self.answers.pop(0)


class Tag(unittest.TestCase):
    def test_tag_follows_the_lambda_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib" / "tlc_prep").mkdir(parents=True)
            (root / "image").mkdir()
            (root / "lib" / "tlc_prep" / "rag_api.py").write_text("a = 1\n")
            (root / "image" / "Dockerfile").write_text("FROM x\n")
            first = ops.tag(root)
            self.assertRegex(first, r"^dev-rag-[0-9a-f]{8}$")
            self.assertEqual(first, ops.tag(root))
            (root / "lib" / "tlc_prep" / "rag_api.py").write_text("a = 2\n")
            self.assertNotEqual(first, ops.tag(root))

    def test_expiry_is_tomorrow_by_default(self):
        self.assertEqual(ops.expiry(today=datetime.date(2026, 12, 31)), "2027-01-01")
        self.assertEqual(ops.expiry(3, today=datetime.date(2026, 12, 1)), "2026-12-04")


class KnowledgeBases(unittest.TestCase):
    def test_count_and_unknown(self):
        self.assertEqual(ops.kbcount(Script(done(out="KB1\tKB2\n"))), 2)
        self.assertEqual(ops.kbcount(Script(done(out=""))), 0)
        self.assertIsNone(ops.kbcount(Script(done(1, err="AccessDenied"))))

    def test_ids_of_every_page_are_counted(self):
        self.assertEqual(ops.kbcount(Script(done(out="KB1\tKB2\nKB3\n\nKB4\n"))), 4)


class Ingest(unittest.TestCase):
    def job(self, status, scanned=0, failed=0):
        return done(out=json.dumps({"status": status, "stats": {"numberOfDocumentsScanned": scanned,
                                                                 "numberOfDocumentsFailed": failed}}))

    def test_retries_while_another_job_runs_then_completes(self):
        run = Script(done(1, err="ConflictException"), done(out="JOB1\n"), self.job("IN_PROGRESS"), self.job("COMPLETE", 1))
        result = ops.ingest("kb", "ds", run=run, sleep=lambda s: None)
        self.assertEqual(result, {"job": "JOB1", "scanned": 1, "failed": 0})
        self.assertEqual(len(run.calls), 4)

    def test_other_errors_stop_at_once(self):
        with self.assertRaisesRegex(RuntimeError, "AccessDenied"):
            ops.ingest("kb", "ds", run=Script(done(1, err="AccessDeniedException")), sleep=lambda s: None)

    def test_failed_document_or_empty_scan_fails(self):
        for stats in ((1, 1), (0, 0)):
            run = Script(done(out="J\n"), self.job("COMPLETE", *stats))
            with self.assertRaises(RuntimeError):
                ops.ingest("kb", "ds", run=run, sleep=lambda s: None)

    def test_gives_up_after_the_start_window(self):
        ticks = iter([0, 10, 2000])
        with self.assertRaises(RuntimeError):
            ops.ingest("kb", "ds", run=Script(done(1, err="ConflictException"), done(1, err="ConflictException")),
                       sleep=lambda s: None, clock=lambda: next(ticks))


class Verify(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_course_question_must_cite_the_course_document(self):
        good = {"answer": "course, component, owner", "sources": [{"uri": "s3://b/docs/course/course-system-uk.md"}]}
        mars = {"answer": "Немає даних.", "sources": []}
        self.assertTrue(ops.verify(run=Script(done(out=json.dumps(good)), done(out=json.dumps(mars)))))
        bad = {"answer": "course, component, owner", "sources": [{"uri": "s3://b/docs/tlc/x.pdf"}]}
        self.assertFalse(ops.verify(run=Script(done(out=json.dumps(bad)), done(out=json.dumps(mars)))))

    def test_a_failed_call_fails(self):
        self.assertFalse(ops.verify(run=Script(done(1, err="HTTP 403"), done(1, err="HTTP 403"))))


PLANNED = {"mode": "planned_inputs", "cases": {
    "supported": {"question_sent": "Які три теги мають усі ресурси курсу?", "redactions": 0},
    "insufficient_context": {"question_sent": "Mars?", "redactions": 0},
    "synthetic_email": {"question_sent": "Теги? Copy for [email removed].", "redactions": 1}}}


class Replay(unittest.TestCase):
    def test_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(PLANNED))
            self.assertEqual(sorted(replay_planned.load_planned(path)), sorted(replay_planned.NAMES))
            for mutate in (lambda d: d["cases"].pop("supported"),
                           lambda d: d["cases"]["supported"].update(question_sent="a@b.example"),
                           lambda d: d["cases"]["supported"].update(question_sent="x" * 301),
                           lambda d: d["cases"].update(extra={"question_sent": "x"})):
                data = json.loads(json.dumps(PLANNED))
                mutate(data)
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    replay_planned.load_planned(path)

    def test_url_check(self):
        self.assertTrue(replay_planned.check_url("https://abc.lambda-url.us-east-1.on.aws/"))
        for bad in ("http://abc.lambda-url.us-east-1.on.aws/", "https://evil.example/", "https://abc.lambda-url.us-east-1.on.aws/x"):
            with self.assertRaises(ValueError):
                replay_planned.check_url(bad)

    def test_result_is_sanitized_and_throttling_is_retried(self):
        replies = iter([(429, {}), (200, {"answer": "Дивись https://x.example arn:aws:iam::111122223333:role/r 111122223333",
                                          "stop_reason": "end_turn",
                                          "sources": [{"uri": "s3://b/docs/course/course-system-uk.md", "excerpt": "e" * 400}]})]
                        + [(200, {"answer": "ok", "sources": []})] * 2)
        calls = []

        def caller(question, **kwargs):
            calls.append(question)
            return next(replies)

        result = replay_planned.replay({"supported": "q", "insufficient_context": "m", "synthetic_email": "e"},
                                       "https://abc.lambda-url.us-east-1.on.aws/", caller, pause=lambda s: None)
        text = json.dumps(result)
        self.assertNotIn("https://", text)
        self.assertNotIn("arn:aws", text)
        self.assertNotIn("111122223333", text)
        self.assertEqual(result["supported"]["sources"], [{"source": "course-system-uk.md", "excerpt": "e" * 200}])
        self.assertEqual(len(calls), 4)

    def test_main_writes_the_file_and_never_runs_member_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            planned, out = Path(tmp) / "p.json", Path(tmp) / "evidence" / "r.json"
            planned.write_text(json.dumps(PLANNED))
            import os
            os.environ["RAG_URL"] = "https://abc.lambda-url.us-east-1.on.aws/"
            with contextlib.redirect_stdout(io.StringIO()):
                code = replay_planned.main(["--planned", str(planned), "--out", str(out)],
                                           caller=lambda q, **k: (200, {"answer": "ok", "sources": []}))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.read_text())["mode"], "replayed_by_operator")
            self.assertNotIn("safeguards", Path(replay_planned.__file__).read_text(encoding="utf-8"))


class CheckCloudRetry(unittest.TestCase):
    def test_retry_on_429_and_5xx_only(self):
        # check_cloud imports the student's safeguards: load it under a throwaway copy of the reference-free starter
        import check_cloud

        seq = iter([(503, {}), (429, {}), (200, {"answer": "ok"})])
        status, _ = check_cloud.call_with_retry(lambda *a, **k: next(seq), "q", "u", pause=lambda s: None)
        self.assertEqual(status, 200)
        seq = iter([(403, {"error": "denied"})])
        self.assertEqual(check_cloud.call_with_retry(lambda *a, **k: next(seq), "q", "u", pause=lambda s: None)[0], 403)


if __name__ == "__main__":
    unittest.main()
