SELECT message, model_version, error, count(*) AS records
FROM `logGroups(logGroupIdentifier: ['${log_group}'])`
WHERE message IN ('prediction', 'endpoint_error', 'bad_request')
GROUP BY message, model_version, error
ORDER BY records DESC
