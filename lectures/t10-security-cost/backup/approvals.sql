-- Backup path without AWS: the same question as athena/approvals.sql, in DuckDB over the
-- CloudTrail sample (scripts/make_trail_sample.py). The student interprets the result. scripts/audit.py --backup fills the placeholders:
--   {logs}      the glob of the sample files (JSON records, read with json_extract_string)
--   {since_iso} the first day as 2026-10-01T00:00:00Z (eventTime is an ISO string)
--   {prefix}    the name prefix of the sample, tlc
WITH records AS (
  SELECT unnest(json_extract(json, '$.Records[*]')) AS r
  FROM read_json_objects('{logs}', format = 'auto')
)
SELECT json_extract_string(r, '$.eventTime') AS eventtime,
       json_extract_string(r, '$.userIdentity.sessionContext.sessionIssuer.arn') AS role_arn,
       json_extract_string(r, '$.userIdentity.arn') AS caller_arn,
       json_extract_string(r, '$.requestParameters.modelPackageArn') AS model_package_arn,
       json_extract_string(r, '$.requestParameters.modelApprovalStatus') AS new_status,
       json_extract_string(r, '$.errorCode') AS errorcode
FROM records
WHERE json_extract_string(r, '$.eventSource') = 'sagemaker.amazonaws.com'
  AND json_extract_string(r, '$.eventName') = 'UpdateModelPackage'
  AND json_extract_string(r, '$.eventTime') >= '{since_iso}'
  AND json_extract_string(r, '$.userIdentity.sessionContext.sessionIssuer.arn') LIKE '%:role/{prefix}-%'
ORDER BY eventtime
