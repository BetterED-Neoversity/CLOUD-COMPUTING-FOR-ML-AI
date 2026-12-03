"""Fake AWS clients for the offline tests: the few calls the lab code makes, in memory."""
import io
import json


class ClientError(Exception):
    def __init__(self, status, code="Error"):
        super().__init__(f"{status} {code}")
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}


class _Exceptions:
    ClientError = ClientError

    class NoSuchKey(ClientError):
        def __init__(self):
            super().__init__(404, "NoSuchKey")


class FakeS3:
    exceptions = _Exceptions

    def __init__(self, objects=None):
        self.objects = {}
        self.versions = 0
        for key, body in (objects or {}).items():
            self.put_object(Bucket="b", Key=key, Body=json.dumps(body).encode())

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise _Exceptions.NoSuchKey()
        body, version = self.objects[Key]
        return {"Body": io.BytesIO(body), "VersionId": version}

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None, **kwargs):
        if IfNoneMatch == "*" and Key in self.objects:
            raise ClientError(412, "PreconditionFailed")
        self.versions += 1
        self.objects[Key] = (Body if isinstance(Body, bytes) else Body.encode(), f"v{self.versions}")
        return {"VersionId": f"v{self.versions}"}


def monthly_manifest(month, schema_version="v1"):
    year, mm = month.split("-")
    key = f"validated/green/year={year}/month={mm}/green_tripdata_{month}.parquet"
    return {"month": month, "key": key, "version_id": f"file-{month}", "sha256": f"{int(year + mm):064x}",
            "rows": 50000, "schema_version": schema_version, "rules_commit": "test"}


def lake(*months):
    """A bucket with the monthly manifests of Topic 3 for these months."""
    return FakeS3({f"validated/manifests/green/{m}.json": monthly_manifest(m, "v2" if m >= "2025-01" else "v1")
                   for m in months})
