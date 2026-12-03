"""Delete the models and endpoint configurations of the incident (<prefix>-eta-broken-*).

    python3 incident/cleanup.py --prefix tlc

Run it after the rollback: a configuration the endpoint still uses cannot be deleted, and the
command says so instead of failing.
"""
import os
import argparse


def cleanup(sm, prefix):
    marker = f"{prefix}-eta-broken-"
    in_use = {e["EndpointName"]: sm.describe_endpoint(EndpointName=e["EndpointName"])["EndpointConfigName"]
              for e in sm.list_endpoints(NameContains=f"{prefix}-eta").get("Endpoints", [])}
    deleted = []
    for c in sm.list_endpoint_configs(NameContains=marker).get("EndpointConfigs", []):
        name = c["EndpointConfigName"]
        if name in in_use.values():
            print(f"{name}: still used by an endpoint, roll back first")
            continue
        sm.delete_endpoint_config(EndpointConfigName=name)
        deleted.append(name)
    for m in sm.list_models(NameContains=marker).get("Models", []):
        if m["ModelName"] in in_use.values():
            continue
        sm.delete_model(ModelName=m["ModelName"])
        deleted.append(m["ModelName"])
    return deleted


def main(argv=None, sm=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prefix", default=os.environ.get("TLC_NAME_PREFIX", "tlc"))
    a = p.parse_args(argv)
    if sm is None:
        import boto3

        sm = boto3.client("sagemaker")
    for name in cleanup(sm, a.prefix):
        print(f"deleted {name}")


if __name__ == "__main__":
    main()
