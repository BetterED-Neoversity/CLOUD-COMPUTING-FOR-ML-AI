# Шпаргалка: CloudWatch Logs Insights

Скрипт практичного завдання пише кожен крок одним рядком JSON, наприклад:

```json
{"ts":"YYYY-MM-DDT10:00:05Z","step":"download_data","status":"ok","duration_s":2}
```

Logs Insights сам знаходить поля в JSON, тому `step`, `status` і `duration_s` можна використовувати в запитах без розбору рядка.

У консолі запити виконуються в інтерфейсі Log Analytics: перший рядок `SOURCE …` з назвою групи й проміжком часу консоль додає сама, а біля кнопки Run показує, скільки даних запит просканує.

Перед запуском запиту на великій групі логів додайте останнім рядком `| estimate`: Logs Insights покаже, скільки байтів він просканував би, і не виконає запит.

## 1. Останні помилки

```
fields @timestamp, step, status, @message
| filter status = "failed" or @message like /AccessDenied|Error/
| sort @timestamp desc
| limit 20
```

## 2. Тривалість за кроком

```
filter ispresent(duration_s)
| stats avg(duration_s) as avg_s, max(duration_s) as max_s by step
| sort max_s desc
```

## 3. Перцентилі

```
filter ispresent(duration_s)
| stats pct(duration_s, 50) as p50_s, pct(duration_s, 95) as p95_s by step
```

## 4. Динаміка в часі

```
stats count(*) as events by bin(5m)
```

## 5. Розбір рядка, який не є JSON

Відмова в доступі приходить звичайним текстом. Команда `parse` дістає з нього дію і ресурс:

```
filter @message like /AccessDenied/
| parse @message "is not authorized to perform: * on resource: * because *" as action, resource, reason
| display @timestamp, action, resource, reason
```

Документація: [синтаксис запитів Logs Insights](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax.html), [команда estimate](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax-Estimate.html).
