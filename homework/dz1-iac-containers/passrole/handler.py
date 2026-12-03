"""The smallest Lambda handler: the PassRole exercise only creates and deletes the function."""


def handler(event, context):
    return {"ok": True}
