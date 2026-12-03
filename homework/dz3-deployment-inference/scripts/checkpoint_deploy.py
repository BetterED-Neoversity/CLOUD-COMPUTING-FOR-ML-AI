"""The deploy step of make restore-checkpoint: the newest Approved version, without your homework 3 code.

    python scripts/checkpoint_deploy.py --group tlc-eta --endpoint tlc-eta --role <execution role ARN>

It runs ready/deploy/deploy.py, the given code of homework 3, with the same steps and evidence files
as make deploy. That file still waits for your check_approved (TODO(A)); the checkpoint does not
need it, because it takes the version from the list of Approved versions only, so --arn is refused.
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# tlc_prep (naming), as in deploy/deploy.py
sys.path.insert(0, str(HERE.parent / "tlc-prep" / "src"))
_spec = importlib.util.spec_from_file_location("ready_deploy", HERE.parent / "ready" / "deploy" / "deploy.py")
ready = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ready)
ready.check_approved = lambda package: None  # find_version without --arn lists Approved versions only


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--arn" in argv:
        raise SystemExit("the checkpoint deploys the newest Approved version only; a given ARN goes through make deploy ARN=...")
    ready.main(argv)


if __name__ == "__main__":
    main()
