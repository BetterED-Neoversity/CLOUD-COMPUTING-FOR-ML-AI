"""launch/evidence.py keeps only the student's own CreateTrainingJob events: the course account is shared."""
import datetime as dt
import json

from launch.evidence import own_events

ROLE = "arn:aws:iam::111122223333:role/tlc-ann-sagemaker-training"


def event(body):
    return {"EventTime": dt.datetime(2026, 12, 2, 12, 15, tzinfo=dt.timezone.utc), "CloudTrailEvent": json.dumps(body)}


def call(job, error=None):
    body = {"userIdentity": {"arn": "arn:aws:sts::111122223333:assumed-role/tlc-platform-student-ann/ann"},
            "requestParameters": {"trainingJobName": job, "roleArn": ROLE}}
    if error:
        body["errorCode"] = error
    return event(body)


def test_own_jobs_only_and_null_parameters_skipped():
    events = [
        event({"userIdentity": {"arn": "x"}, "requestParameters": None, "errorCode": "AccessDenied"}),
        call("tlc-bob-train-1"),
        call("tlc-ann-train-2"),
        call("tlc-ann-train-1"),
    ]
    slim = own_events(events, {"tlc-ann-train-1", "tlc-ann-train-2"})
    assert [e["job"] for e in slim] == ["tlc-ann-train-2", "tlc-ann-train-1"]
    assert {e["role"] for e in slim} == {ROLE}
    assert all(e["error"] is None for e in slim)


def test_stops_reading_once_every_own_job_is_found():
    def events():
        yield call("tlc-ann-train-1")
        raise AssertionError("read a page after every own job was found")

    assert len(own_events(events(), {"tlc-ann-train-1"})) == 1
