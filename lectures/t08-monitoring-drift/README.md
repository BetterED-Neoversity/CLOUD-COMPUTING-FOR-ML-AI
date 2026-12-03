# Тема 8. Моніторинг і дрейф: практикум

Тека практикуму теми 8. Усі команди виконуються з неї: `cd lectures/t08-monitoring-drift`. Домашнє завдання 4 має власну теку [`homework/dz4-monitoring/`](../../homework/dz4-monitoring/): для нього цей практикум виконувати не обов'язково.

## Що в теці

| Шлях | Що це |
|---|---|
| `observe/` | стек Terraform `observe`: SNS-топік, дашборд, звичайні аларми, правило EventBridge «аларм → перенавчання», розклад моніторингу, політика для ролі джобів; композитні аларми для демонстрації викладача; тести з `mock_provider` у `observe/tests/` |
| `observe/calibration.csv` | пороги алармів моніторингу; рядок без порогу не створює аларму |
| `monitor/monitor.py` | моніторинг-джоб: PSI, MAE і зсув за зрізами, частка поїздок з платою CBD, п'ять метрик у CloudWatch |
| `monitor/calibrate.py` | калібрування порогів на добових вікнах жовтня–грудня 2024 і тест потужності |
| `monitor/pipeline.py` | пайплайн `eta-monitor` на SageMaker Python SDK v3 |
| `monitor/config/` | `cbd_zones.json` (зони CBD з даних січня 2025) і файли, які `make config-up` кладе в S3 |
| `front/metrics_fragment.py` | фрагмент Powertools для Lambda-фронту теми 6: EMF-метрики і JSON-лог |
| `quality/` | офлайн-скоринг (`score.py`, `launch.py`), SQL якості для Athena, порівняння версій парним бутстрепом |
| `logs/` | запити Logs Insights (SQL і мова запитів Logs Insights) і скрипт, що зберігає їх у CSV |
| `incident/` | підготовлений інцидент (`break_endpoint.py`), відкат через CD теми 7, прибирання |
| `scripts/` | вилучені доби смуги anomaly detection, перемикання replay, докази, маскування номера акаунта, `leftovers` |
| `events/` | зразки події «CloudWatch Alarm State Change» для перевірки правила EventBridge |
| `docs/related-services.md` | список сервісів для розділу «Сервіси поруч» |
| `drift-january.ipynb` | ноутбук: дрейф січня 2025 на даних TLC, локально |

## Порядок роботи

1. Після `make setup` у корені репозиторію виконайте `make local-monitor` і `make test` у цій теці. Перший запуск дає звіт на чотирьох синтетичних поїздках. Другий перевіряє готовий стек без AWS.
2. Пройдіть блок «Практикум» конспекту. Виконайте один ручний моніторинг-джоб на день, для якого є дані, і `make test-rule` на двох зразках подій. Тримайте щоденний розклад і автоматичне перенавчання вимкненими.
3. Приберіть ресурси в порядку Т8 → Т7 → Т6, потім виконайте `make leftovers` у цій теці. Докази, які знадобляться для ДЗ4, скопіюйте з `evidence/` у `homework/dz4-monitoring/evidence/`.

## Вартість і прибирання

Оцініть один запуск Processing, дашборд та аларми в AWS Pricing Calculator для `us-east-1`. Ресурси стека приберіть того ж дня після збирання доказів. Для додаткових сценаріїв запишіть окремі припущення про час replay, скоринг і перенавчання.

## Що далі використовують наступні теми

| Ресурс | Назва | Звідки взяти | Скільки живе |
|---|---|---|---|
| підхід «сигнал → дія» (EMF, Logs Insights, композитний аларм → EventBridge) | — | цей конспект і код `observe/` | тема 9 застосовує його до LLM |
| звіт моніторингу | `reports/monitoring/day=<доба>/monitoring_report.csv` у бакеті data | `make report` | до кінця курсу (тема 10, фінальний проєкт) |
| пороги і зони CBD | `observe/calibration.csv`, `monitor/config/cbd_zones.json` | ця тека | фінальний проєкт проганяє моніторинг на березні 2025 |
| стек `observe` | `<префікс>-eta*`, `<префікс>-observe-alerts` | `terraform -chdir=observe output` | до кінця практикуму: `make down` |

## Передача у фінальний проєкт

Фінальний проєкт проганяє той самий контур на березні 2025 року. Що лишається після ДЗ4 і що доведеться підняти знову:

| Що | Після ДЗ4 | Як повернути для фінального проєкту |
|---|---|---|
| core, ingest, registry (з рішенням щодо версії) | лишаються | — |
| `reports/monitoring/`, `observe/calibration.csv`, `monitor/config/cbd_zones.json` | лишаються (S3 і ваш репозиторій) | — |
| ендпоінт, фронт, журнал передбачень, replay (тема 6) | прибрано | `make up` у `homework/dz3-deployment-inference`, replay на березень |
| пайплайн `eta-train` і CD (тема 7) | прибрано | `make up` у `lectures/t07-mlops-pipelines` або `make restore-checkpoint` там |
| стек `observe`, пайплайн `eta-monitor` | прибрано | `make tfvars FORCE=yes`, `make up`, `make pipeline` у `homework/dz4-monitoring` |
