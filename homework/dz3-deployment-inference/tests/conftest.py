"""Paths and a closed network for the offline checks of make start (no AWS call, no credentials needed)."""
import os
import socket
import sys
from pathlib import Path

TOPIC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOPIC))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")

_connect = socket.socket.connect


def _local_only(self, address):
    if isinstance(address, tuple) and address[0] in ("127.0.0.1", "localhost", "::1"):
        return _connect(self, address)
    raise OSError(f"network blocked in tests: {address}")


socket.socket.connect = _local_only
