"""Delete every version of the group before `make down` destroys the group itself.

    python -m steps.cleanup_versions

Only at the end of the final project: the group, its versions and their packages are read by
homework 3 and Topics 6-8. The versions are deleted first, then `make down` deletes the empty group.
"""
from steps.common import boto_session, terraform_outputs


def main():
    sm = boto_session().client("sagemaker")
    group = terraform_outputs()["model_package_group"]["name"]
    pages = sm.get_paginator("list_model_packages").paginate(ModelPackageGroupName=group)
    arns = [p["ModelPackageArn"] for page in pages for p in page["ModelPackageSummaryList"]]
    for arn in arns:
        sm.delete_model_package(ModelPackageName=arn)
        print(f"deleted {arn}")
    print(f"{len(arns)} versions deleted from {group}")


if __name__ == "__main__":
    main()
