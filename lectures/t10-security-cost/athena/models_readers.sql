-- Who read objects of the bucket models or asked the knowledge base in the last days?
-- Data events of the trail of govern. {database}, {since} and {models_bucket} are filled
-- by scripts/audit.py; {kb_id} is your knowledge base of Topic 9. One event can name several
-- resources (the object and the bucket): UNNEST gives one row each.
SELECT eventtime,
       eventname,
       useridentity.sessioncontext.sessionissuer.arn AS role_arn,
       useridentity.arn AS caller_arn,
       r.arn AS resource_arn,
       errorcode
FROM {database}.cloudtrail_logs
CROSS JOIN UNNEST(resources) AS t(r)
WHERE "timestamp" >= '{since}'
  AND eventcategory = 'Data'
  AND ((eventname IN ('GetObject', 'HeadObject') AND r.arn LIKE 'arn:aws:s3:::{models_bucket}/%')
    OR (eventname IN ('Retrieve', 'RetrieveAndGenerate') AND r.arn LIKE '%knowledge-base/{kb_id}'))
ORDER BY eventtime
