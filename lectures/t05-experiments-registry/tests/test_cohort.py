"""What keeps the lab working when the whole group shares one account: the start retry, the long prefix."""
import os
import subprocess

import pytest
from botocore.exceptions import ClientError

from conftest import TOPIC


def limit_error():
    return ClientError({"Error": {"Code": "ResourceLimitExceeded", "Message": "quota"}}, "CreateHyperParameterTuningJob")


def test_start_is_tried_again_while_the_quota_is_busy():
    from steps.tune import start_with_retry
    calls, pauses = [], []

    def start():
        calls.append(1)
        if len(calls) < 3:
            raise limit_error()
        return "started"

    assert start_with_retry(start, attempts=5, pause_s=60, sleep=pauses.append) == "started"
    assert len(calls) == 3 and pauses == [60, 60]


def test_other_errors_and_the_last_attempt_are_not_hidden():
    from steps.tune import start_with_retry
    denied = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"}}, "CreateHyperParameterTuningJob")
    with pytest.raises(ClientError, match="AccessDenied"):
        start_with_retry(lambda: (_ for _ in ()).throw(denied), attempts=5, pause_s=1, sleep=lambda s: None)
    with pytest.raises(ClientError, match="ResourceLimitExceeded"):
        start_with_retry(lambda: (_ for _ in ()).throw(limit_error()), attempts=2, pause_s=1, sleep=lambda s: None)


@pytest.mark.parametrize("prefix,jobs", [("tlc", "tlc-"), ("tlc-studentdemo", "tlc-studentdemo-"),
                                         ("tlc-verylongnick", "tlc-verylongnic")])
def test_leftovers_find_tuning_jobs_of_a_long_prefix(tmp_path, prefix, jobs):
    """The tuning job keeps 15 characters of the prefix; leftovers.sh must look for those."""
    fake = tmp_path / "aws"
    fake.write_text('#!/usr/bin/env bash\necho "$@" >> "$AWS_CALLS"\n')
    fake.chmod(0o755)
    calls = tmp_path / "calls.txt"
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "AWS_CALLS": str(calls), "TLC_NAME_PREFIX": prefix}
    subprocess.run(["bash", str(TOPIC / "scripts" / "leftovers.sh")], env=env, check=True, capture_output=True)
    tuning = [l for l in calls.read_text().splitlines() if l.startswith("sagemaker list-hyper-parameter-tuning-jobs")]
    assert tuning and all(f"--name-contains {jobs} " in l for l in tuning)


def test_on_demand_trials_have_no_spot_wait(tmp_path):
    from steps import tune
    (tmp_path / "train_tracked.py").write_text("")
    trainer = tune.build_trainer("arn:aws:iam::111122223333:role/r", "img", None, "models", {}, tmp_path, spot=False)
    assert trainer.compute.enable_managed_spot_training is False
    assert trainer.stopping_condition.max_wait_time_in_seconds is None
