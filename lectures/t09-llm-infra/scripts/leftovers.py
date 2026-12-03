"""What of Topic 9 is still alive in the account: tagged resources, knowledge bases, vector buckets.

    python scripts/leftovers.py

Run it after `make down CONFIRM=yes`: every line it prints is a resource
that still costs or still exists. Reads TLC_OWNER and TLC_NAME_PREFIX (defaults: tag owner
from terraform.tfvars, prefix tlc).
"""
import os
import re
import sys
from pathlib import Path


def setting(name, env_name, default=None):
    if os.environ.get(env_name):
        return os.environ[env_name]
    tfvars = Path("rag/terraform.tfvars")
    text = tfvars.read_text(encoding="utf-8") if tfvars.exists() else ""
    match = re.search(rf'^{name}\s*=\s*"([^"]+)"', text, re.M)
    if match:
        return match.group(1)
    if default is not None:
        return default
    sys.exit(f"set {env_name} to your lab value")


def main():
    import boto3

    nick = setting("owner", "TLC_OWNER")
    prefix = setting("name_prefix", "TLC_NAME_PREFIX", "tlc")
    found = []
    tagging = boto3.client("resourcegroupstaggingapi")
    for page in tagging.get_paginator("get_resources").paginate(TagFilters=[
            {"Key": "owner", "Values": [nick]}, {"Key": "component", "Values": ["rag"]}]):
        found += [f"tagged: {r['ResourceARN']}" for r in page["ResourceTagMappingList"]]
    agent = boto3.client("bedrock-agent")
    for page in agent.get_paginator("list_knowledge_bases").paginate():
        found += [f"knowledge base: {kb['name']} ({kb['knowledgeBaseId']})"
                  for kb in page["knowledgeBaseSummaries"] if kb["name"] == f"{prefix}-rag-kb"]
    vectors = boto3.client("s3vectors")
    vector_bucket = f"{prefix}-vectors-{nick}"
    for page in vectors.get_paginator("list_vector_buckets").paginate(prefix=vector_bucket):
        for bucket in page.get("vectorBuckets", []):
            if bucket["vectorBucketName"] == vector_bucket:
                found.append(f"vector bucket: {vector_bucket}")
    bedrock = boto3.client("bedrock")
    for page in bedrock.get_paginator("list_inference_profiles").paginate(typeEquals="APPLICATION"):
        for profile in page.get("inferenceProfileSummaries", []):
            if profile["inferenceProfileName"] == f"{prefix}-rag-llm":
                found.append(f"inference profile: {profile['inferenceProfileName']}")
    print("\n".join(found) if found else "nothing of Topic 9 is left")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
