# Cost allocation tags: a key appears up to 24 h after it was first used on a resource,
# and the activation takes up to 24 h more; costs are split by the tag from the activation.
# Only a standalone account or the management account of an organization can do it: in
# the course account the platform activates them (manage_account_level = false).

resource "aws_ce_cost_allocation_tag" "this" {
  for_each = var.manage_account_level && var.activate_cost_allocation_tags ? toset(["course", "component"]) : toset([])
  tag_key  = each.value
  status   = "Active"
}
