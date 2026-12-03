# Cost allocation tags: a key appears up to 24 h after it was first used on a resource,
# and the activation takes up to 24 h more; costs are split by the tag from the activation.
# Only a standalone account or the management account of an organization can do it: in
# the course account the platform activates them (manage_account_level = false).

# TODO(B): aws_ce_cost_allocation_tag.this with for_each over course and component, empty unless both var.manage_account_level and var.activate_cost_allocation_tags are true.
