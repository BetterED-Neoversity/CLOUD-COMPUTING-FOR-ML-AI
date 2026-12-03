"""HTTP server of the ETA image: the contract of a SageMaker inference container.

SageMaker starts the container as `docker run <image> serve`, unpacks model.tar.gz into
/opt/ml/model and sends
    GET  /ping          200 when the model is loaded
    POST /invocations   the request body, Content-Type application/json
to port 8080. Standard library only, one process: the endpoint of the course serves a few
requests per second (Topic 6 measures it).
"""
import json
import logging
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import eta_inference

logging.basicConfig(level=os.environ.get("TLC_LOG_LEVEL", "INFO"), format="%(message)s", stream=sys.stdout)
log = logging.getLogger("eta")
MODEL_DIR = os.environ.get("SM_MODEL_DIR", "/opt/ml/model")
STATE = {}


def log_json(**fields):
    log.info(json.dumps(fields, ensure_ascii=False))


class Handler(BaseHTTPRequestHandler):
    def _reply(self, status, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/ping":
            self._reply(200 if "model" in STATE else 503, {"status": "ok" if "model" in STATE else "loading"})
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/invocations":
            return self._reply(404, {"error": "not found"})
        started = time.perf_counter()
        try:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            rows = eta_inference.parse(body)
            result = eta_inference.predict(STATE["model"], STATE["meta"], rows)
        except ValueError as e:
            log_json(event="bad_request", error=str(e))
            return self._reply(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001 - the endpoint must answer, the log keeps the cause
            log_json(event="error", error=repr(e))
            return self._reply(500, {"error": "prediction failed"})
        log_json(event="invocation", instances=len(rows), ms=round((time.perf_counter() - started) * 1000, 1),
                 model_sha256=result["model_sha256"])
        self._reply(200, result)

    def log_message(self, fmt, *args):  # the access log of http.server goes to stderr; ours is JSON
        pass


def main():
    model, meta = eta_inference.load(MODEL_DIR)
    STATE.update(model=model, meta=meta)
    log_json(event="loaded", model_sha256=meta.get("model_sha256"), training_job=meta.get("training_job_name"),
             versions=meta.get("versions"))
    port = int(os.environ.get("SAGEMAKER_BIND_TO_PORT", "8080"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
