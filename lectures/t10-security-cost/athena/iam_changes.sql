-- Who changed IAM policies of the course roles? Management events of the trail of homework 1.
SELECT eventtime,
       eventname,
       useridentity.arn AS caller_arn,
       json_extract_scalar(requestparameters, '$.roleName') AS role_name,
       coalesce(json_extract_scalar(requestparameters, '$.policyName'),
                json_extract_scalar(requestparameters, '$.policyArn')) AS policy,
       errorcode
FROM {database}.cloudtrail_logs
WHERE "timestamp" >= '{since}'
  AND eventsource = 'iam.amazonaws.com'
  AND eventname IN ('PutRolePolicy', 'AttachRolePolicy', 'DetachRolePolicy', 'DeleteRolePolicy',
                    'UpdateAssumeRolePolicy', 'CreatePolicyVersion')
ORDER BY eventtime
