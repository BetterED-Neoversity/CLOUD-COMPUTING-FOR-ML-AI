"""The IAM role behind your current session, for client_principal_arns of the stack serve.

    python3 scripts/whoami.py      ->  arn:aws:iam::<account>:role/<role name>

A session of IAM Identity Center or an assumed role has an ARN of the form
arn:aws:sts::<account>:assumed-role/<role name>/<session>; a resource policy names the role, with
its path, which GetRole returns. An IAM user ARN is printed as it is.
"""
import boto3


def role_arn(sts, iam):
    arn = sts.get_caller_identity()["Arn"]
    if ":assumed-role/" not in arn:
        return arn
    role_name = arn.split(":assumed-role/", 1)[1].split("/", 1)[0]
    return iam.get_role(RoleName=role_name)["Role"]["Arn"]


if __name__ == "__main__":
    print(role_arn(boto3.client("sts"), boto3.client("iam")))
