"""A one-time link to the MLflow UI of your MLflow App (no Studio domain needed).

    python -m steps.mlflow_ui

The link works once and only for --expires seconds (5-300); the browser session it opens lasts
--session seconds (1800-43200). Open it at once; run the step again for a new link.
"""
import argparse

from steps.common import CONFIG, boto_session, terraform_outputs


def main():
    p = argparse.ArgumentParser(prog="python -m steps.mlflow_ui")
    p.add_argument("--expires", type=int, default=CONFIG["mlflow"]["url_expires_s"])
    p.add_argument("--session", type=int, default=CONFIG["mlflow"]["session_s"])
    a = p.parse_args()
    arn = terraform_outputs()["mlflow_app_arn"]
    url = boto_session().client("sagemaker").create_presigned_mlflow_app_url(
        Arn=arn, ExpiresInSeconds=a.expires, SessionExpirationDurationInSeconds=a.session)["AuthorizedUrl"]
    print(url)


if __name__ == "__main__":
    main()
