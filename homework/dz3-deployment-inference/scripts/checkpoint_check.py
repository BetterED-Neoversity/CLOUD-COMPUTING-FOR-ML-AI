"""Is there something to restore a checkpoint on? A model package group with an Approved version.

    python3 scripts/checkpoint_check.py --group tlc-eta

Exits 1 when the group has no Approved version (Topics 7 and 8 take v1 from the registry, so the
checkpoint of Topic 6 cannot invent one). make start creates one.
"""
import argparse
import sys


def approved(sagemaker, group):
    """ARNs of the Approved versions of the group, newest first."""
    arns = []
    pages = sagemaker.get_paginator("list_model_packages").paginate(ModelPackageGroupName=group, ModelApprovalStatus="Approved")
    for page in pages:
        arns += [p["ModelPackageArn"] for p in page["ModelPackageSummaryList"]]
    return sorted(arns, key=lambda a: int(a.rsplit("/", 1)[-1]), reverse=True)


def main(argv=None, sagemaker=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--group", required=True)
    a = p.parse_args(argv)
    if sagemaker is None:
        import boto3

        sagemaker = boto3.client("sagemaker")
    found = approved(sagemaker, a.group)
    if not found:
        return 1
    print(f"{len(found)} Approved version(s); the newest is {found[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
