# Сервіси поруч

Сервіси AWS, яких немає ні в практиці, ні в оглядах тем 7–8. Для розділу «Сервіси поруч» у README оберіть два з них і для кожного напишіть 3–4 речення: де в ETA-системі, за якого сигналу чи числа ви б його додали і що зміниться у вартості, IAM і логах.

## Amazon Quick Sight (колишній QuickSight, тепер у складі Amazon Quick)

**Що це.** BI-дашборди і звіти для стейкхолдерів поверх Athena та S3; офіційна заміна Model Monitor від AWS використовує його для governance-дашбордів.

**Коли згадати.** Звіт з кроку 6 (v1 / v2 / v3 на лютому) і monitoring_report.csv треба щотижня показувати продакт-менеджеру: дашборд поверх Athena замість CSV у zip.

**У Google Cloud:** Looker Studio.

Документація: <https://docs.aws.amazon.com/quick/latest/userguide/what-is.html>

## AWS Fault Injection Service (FIS)

**Що це.** Керовані chaos-експерименти зі збоями (затримка чи помилки викликів Lambda, зупинка інстансів, мережеві збої) і зупинкою за CloudWatch-алармом.

**Коли згадати.** Замість ручного «зламаного пакета» з кроку 8 — відтворюваний експеримент на Lambda-фронті, який регулярно перевіряє, що аларми, композитний аларм і runbook спрацьовують ще до справжнього інциденту.

**У Google Cloud:** Керованого відповідника немає (chaos-інструменти з відкритим кодом).

Документація: <https://docs.aws.amazon.com/fis/latest/userguide/what-is.html>

## Amazon Timestream for InfluxDB

**Що це.** Керований InfluxDB для часових рядів метрик (Timestream for LiveAnalytics закритий для нових клієнтів з 20.06.2025).

**Коли згадати.** MAE і Bias треба тримати за кожною з ≈260 зон TLC: у CloudWatch це ≈520 метрик × $0.30 ≈ $156 на місяць, а InfluxDB + Grafana розраховані на таку кардинальність.

**У Google Cloud:** Керованого InfluxDB немає: InfluxDB Cloud з Google Cloud Marketplace або Bigtable / BigQuery.

Документація: <https://docs.aws.amazon.com/timestream/latest/developerguide/timestream-for-influxdb.html>

## AWS Resilience Hub

**Що це.** Задає цілі стійкості (RTO / RPO), оцінює застосунок щодо них і дає рекомендації за Well-Architected; запускає експерименти FIS.

**Коли згадати.** Після ДЗ4 є аларми й runbook, але немає формальних цілей відновлення для сервісу ETA; Resilience Hub покаже, чи стек serve їх витримує.

**У Google Cloud:** Прямого відповідника немає.

Документація: <https://docs.aws.amazon.com/resilience-hub/latest/userguide/what-is.html>

## Amazon OpenSearch Service

**Що це.** Керовані кластери OpenSearch для пошуку й аналітики логів з OpenSearch Dashboards, PPL і SQL.

**Коли згадати.** Розслідування з кроку 8 вимагає пошуку за request_id у логах за кілька місяців: індексований пошук тоді швидший і дешевший за повторні скани Logs Insights.

**У Google Cloud:** Керованого відповідника немає: Elastic Cloud з Marketplace або Cloud Logging Log Analytics.

Документація: <https://docs.aws.amazon.com/opensearch-service/latest/developerguide/what-is.html>

## AWS Systems Manager OpsCenter

**Що це.** OpsItems інцидентів, що створюються автоматично з CloudWatch-алармів чи подій EventBridge, з контекстом (історія аларму, CloudTrail, AWS Config) і запуском Automation runbooks.

**Коли згадати.** Runbook з кроку 8 перетворюється на трекінг: композитний аларм «сервіс деградував» сам відкриває OpsItem, а відкат запускається як Automation runbook.

**У Google Cloud:** Прямого відповідника немає (найближче — incidents у Cloud Monitoring).

Документація: <https://docs.aws.amazon.com/systems-manager/latest/userguide/OpsCenter.html>

## AWS DevOps Agent

**Що це.** AI-агент чергового (GA 31.03.2026, є в us-east-1): за алармом чи тікетом сам розслідує інцидент, корелює метрики, логи, код і розгортання, пропонує план усунення й відкату і веде комунікацію в Slack, ServiceNow чи PagerDuty.

**Коли згадати.** Розслідування з кроку 8 (request_id → лог → CloudTrail → відкат) стартує автоматично на перехід композитного аларму в ALARM, а runbook.md стає навичкою агента. Ціна — $0.0083 за агент-секунду (≈$30 за годину роботи агента); новим клієнтам — 2 місяці пробного періоду.

**У Google Cloud:** Gemini Cloud Assist investigations.

Документація: <https://docs.aws.amazon.com/devopsagent/latest/userguide/about-aws-devops-agent.html>

## Distributed Load Testing on AWS (рішення з AWS Solutions Library)

**Що це.** Розгортає у вашому акаунті навантажувальне тестування на ECS on Fargate: тисячі віртуальних користувачів з кількох регіонів, сценарії JMeter, k6 чи Locust або простий HTTP-ендпоінт, запуск одразу, у заданий час чи за розкладом.

**Коли згадати.** Перед ФП перевірити під справжнім піком, що аларми з кроку 3 і композитний аларм спрацьовують, а serverless-ендпоінт упирається в сумарну паралельність 10 саме там, де показує розрахунок; запит до Function URL з IAM підписують SigV4 у скрипті Locust чи k6.

**У Google Cloud:** немає прямого (референсна архітектура розподіленого навантажувального тестування на GKE з Locust).

Документація: <https://docs.aws.amazon.com/solutions/latest/distributed-load-testing-on-aws/solution-overview.html>

## AWS Console Mobile Application

**Що це.** Мобільний застосунок консолі AWS: стан акаунта, аларми й дашборди CloudWatch, події AWS Health, деталі ресурсів і push-сповіщення, з входом через облікові дані користувача або федеративну роль.

**Коли згадати.** Черговому з runbook кроку 8 треба за хвилину побачити, який аларм спрацював і як виглядає графік, коли ноутбука поруч немає; відкат через CD-контур однаково запускають з робочого місця.

**У Google Cloud:** Google Cloud app (мобільний застосунок Google Cloud).

Документація: <https://docs.aws.amazon.com/consolemobileapp/latest/userguide/what-is-consolemobileapp.html>
