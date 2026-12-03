"""Names and tags of course resources, shared by every topic.

TLC_NAME_PREFIX starts every account-unique name: «tlc» in your own account (the default,
so the names are the ones in the lessons), «tlc-<owner>» in the shared course account. TLC_OWNER is your nick, the value of the tag owner.

    from tlc_prep.naming import name, course_tags
    name("eta")            # "tlc-eta"
    course_tags("train")   # tags for SageMaker jobs, models and endpoints
"""
import os

COURSE = "cloud-ml"


def name_prefix():
    return os.environ.get("TLC_NAME_PREFIX", "tlc")


def name(suffix):
    return f"{name_prefix()}-{suffix}"


def course_tags(component):
    owner = os.environ.get("TLC_OWNER")
    if not owner:
        raise RuntimeError("set TLC_OWNER to your nick, the value of the tag owner")
    return [
        {"Key": "course", "Value": COURSE},
        {"Key": "component", "Value": component},
        {"Key": "owner", "Value": owner},
    ]
