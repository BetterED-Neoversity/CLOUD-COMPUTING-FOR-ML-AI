"""The ETA image's serving code: the HTTP contract of SageMaker (/ping, /invocations on one port),
and the same model through the SDK's InferenceSpec in Mode.IN_PROCESS."""
import importlib.util
import json
import socket
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import TOPIC


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_http_contract(package):
    import eta_inference
    import server
    model, meta = eta_inference.load(str(package["dir"]))
    server.STATE.update(model=model, meta=meta)
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping") as r:
            assert r.status == 200
        body = json.dumps({"instances": [{"pair_median_distance": 2.0, "pickup_hour": 8, "pu_borough": "Manhattan"}]}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/invocations", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            out = json.loads(r.read())
        assert set(out) == {"predictions", "model_sha256", "model_version", "model_package_arn"}
        bad = urllib.request.Request(f"http://127.0.0.1:{port}/invocations", data=b"{}")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad)
        assert e.value.code == 400
    finally:
        httpd.shutdown()


@pytest.mark.skipif(importlib.util.find_spec("sagemaker") is None, reason="sagemaker SDK is not installed")
def test_inference_spec_in_process(package, monkeypatch):
    def no_remote(*args, **kwargs):  # only the local FastAPI server of IN_PROCESS may be reached
        host = args[1][0] if len(args) > 1 and isinstance(args[1], tuple) else None
        if host not in ("127.0.0.1", "localhost", "0.0.0.0", "::1"):
            raise RuntimeError(f"a test tried to reach {host}")
        return real_connect(*args, **kwargs)
    real_connect = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", no_remote)
    for k, v in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                 "AWS_CONFIG_FILE": "/dev/null", "AWS_SHARED_CREDENTIALS_FILE": "/dev/null"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    sys.path.insert(0, str(TOPIC / "spec"))
    import boto3
    from steps.common import sdk_session
    from steps.inprocess import check
    session = sdk_session("tlc-models-student-12345", boto3.Session(region_name="us-east-1"))
    session._default_bucket = "tlc-models-student-12345"  # the SDK would otherwise look the bucket up in S3
    out = check(package["dir"], "arn:aws:iam::111122223333:role/tlc-sagemaker-job", session)
    assert len(out["predictions"]) == 2
    assert out["model_sha256"] == package["meta"]["sha256"]["model.skops"]
