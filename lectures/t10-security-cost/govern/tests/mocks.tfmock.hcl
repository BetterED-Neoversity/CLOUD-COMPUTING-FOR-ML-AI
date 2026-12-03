# Shared offline values: the account and the outputs of the earlier stacks (Topics 2, 3, 9).
mock_data "aws_caller_identity" {
  defaults = {
    account_id = "111122223333"
    arn        = "arn:aws:iam::111122223333:user/student"
  }
}
