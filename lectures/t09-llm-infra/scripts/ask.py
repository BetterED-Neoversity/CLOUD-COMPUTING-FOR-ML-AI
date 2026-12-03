"""Ask the RAG service one question through its Function URL, signed with SigV4.

    python scripts/ask.py "What does RatecodeID 5 mean?"
    python scripts/ask.py --language uk "Які три теги мають усі ресурси курсу?"

The URL comes from `terraform output` of the stack rag (or RAG_URL). The request is signed
with your current AWS credentials for the service «lambda»: an unsigned request gets 403.
"""
import argparse
import json
import os
import subprocess
import sys


def function_url():
    if os.environ.get("RAG_URL"):
        return os.environ["RAG_URL"]
    out = subprocess.run(["terraform", "-chdir=rag", "output", "-json", "api"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)["function_url"]


def call(question, top_k=None, language=None, url=None, region=None):
    """POST the question; return (HTTP status, parsed JSON body)."""
    import urllib.error
    import urllib.request

    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    url = url or function_url()
    body = {"question": question}
    if top_k:
        body["top_k"] = top_k
    if language:
        body["language"] = language
    data = json.dumps(body).encode("utf-8")
    session = boto3.Session()
    request = AWSRequest(method="POST", url=url, data=data, headers={"Content-Type": "application/json"})
    SigV4Auth(session.get_credentials(), "lambda", region or session.region_name or "us-east-1").add_auth(request)
    prepared = urllib.request.Request(url, data=data, headers=dict(request.headers), method="POST")
    try:
        with urllib.request.urlopen(prepared, timeout=90) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(text)
        except json.JSONDecodeError:
            return error.code, {"error": "http", "message": text}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--language", choices=["uk", "en"])
    args = parser.parse_args(argv)
    status, body = call(args.question, args.top_k, args.language)
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
