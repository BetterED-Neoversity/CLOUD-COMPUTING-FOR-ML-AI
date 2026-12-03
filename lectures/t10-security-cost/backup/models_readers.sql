-- Backup path without AWS: who read the bucket models or asked the knowledge base.
WITH records AS (
  SELECT unnest(json_extract(json, '$.Records[*]')) AS r
  FROM read_json_objects('{logs}', format = 'auto')
),
resources AS (
  SELECT r, unnest(json_extract(r, '$.resources[*]')) AS res FROM records
)
SELECT json_extract_string(r, '$.eventTime') AS eventtime,
       json_extract_string(r, '$.eventName') AS eventname,
       json_extract_string(r, '$.userIdentity.sessionContext.sessionIssuer.arn') AS role_arn,
       json_extract_string(r, '$.userIdentity.arn') AS caller_arn,
       json_extract_string(res, '$.ARN') AS resource_arn,
       json_extract_string(r, '$.errorCode') AS errorcode
FROM resources
WHERE json_extract_string(r, '$.eventCategory') = 'Data'
  AND json_extract_string(r, '$.eventTime') >= '{since_iso}'
  AND ((json_extract_string(r, '$.eventName') IN ('GetObject', 'HeadObject')
        AND json_extract_string(res, '$.ARN') LIKE 'arn:aws:s3:::{models_bucket}/%')
    OR (json_extract_string(r, '$.eventName') IN ('Retrieve', 'RetrieveAndGenerate')
        AND json_extract_string(res, '$.ARN') LIKE '%knowledge-base/{kb_id}'))
ORDER BY eventtime
