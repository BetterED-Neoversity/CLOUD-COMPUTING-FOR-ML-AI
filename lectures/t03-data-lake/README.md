# Тема 3. Дані для ML: S3 → SQS → Lambda-валідатор, Athena, manifest-и

Тека практикуму теми 3. Крок за кроком його описано в конспекті теми, блок «Практикум»; тут — що лежить у теці, порядок команд, гроші й прибирання.

## Що в теці

| Шлях | Що це |
|---|---|
| `ingest/` | стек Terraform `ingest`: черга SQS з DLQ, функція Lambda `tlc-validator` на образі `tlc-prep`, єдине сповіщення бакета `data`, топік SNS з алармом «DLQ > 0», workgroup Athena і таблиці Glue |
| `ingest/tests/` | офлайн-тести стеку (`terraform test` з імітацією провайдера) |
| `sql/ctas_curated.sql` | запит CTAS з `validated/` у `curated/`; два місця `TODO` пишете ви |
| `sql/report.sql`, `sql/stats.sql` | запити звіту «скановані байти і $» і статистик версії датасету |
| `scripts/` | `lake.py` (Athena і manifest версії), `preflight.py` (що потрібно з core), `logs_insights.py`, `checkpoint.py`, `memory_check.py`, `leftovers.py` |
| `schemas/` | схеми місячного manifest і manifest версії датасету, які читають теми 4 і 7 |
| `tests/test_rules.py` | тести правил валідації; тести своїх правил дописуєте ви |
| `data/`, `evidence/` | завантажені файли і докази (у git не потрапляють) |

Код валідатора — у бібліотеці з теми 2: `../t02-iac-containers/tlc-prep/src/tlc_prep/validator.py`, правила — `rules.py` поруч (два `TODO`), контракт — `contracts/green_v1.json`.

## Що потрібно до початку

- Стек core теми 2 у вашому акаунті і файл `../../homework/dz1-iac-containers/core/backend.hcl` з `make bootstrap`.
- `make setup` у корені репозиторію (середовище `../../.venv`), Terraform 1.15+, Docker з `buildx`, AWS CLI 2.32+.
- Вхід в AWS — як у кроці 0 практикуму теми 1 або ДЗ1: у курсовому акаунті профіль `course` з `make aws-profile` у корені репозиторію, у власному — ваш профіль `aws login`. У кожному новому терміналі: `export AWS_PROFILE=course` (або ваш профіль) і `export AWS_REGION=us-east-1`.

## Порядок роботи

```bash
make preflight
make test
make download MONTH=2024-12
make validate-local MONTH=2024-12
make memory-check MONTH=2024-12
make tfvars OWNER=<нік> ALERT_EMAIL=<адреса>
make init
make image
make plan
make up
make subscription
make download MONTH=2024-10
make download MONTH=2024-11
make upload MONTH=2024-10
make upload MONTH=2024-11
make backfill MONTH=2024-12
make watch
make manifest MONTH=2024-12
make download MONTH=2025-01
make profile MONTH=2025-01
make upload MONTH=2025-01
make poison
make watch
make csv-copy
make curate
make report
make dataset-version
make logs-insights
make clean-lab
```

`make help` показує всі цілі; цілі з позначкою `[AWS]` звертаються до акаунта.

**Курсовий акаунт.** За вашою роллю `make tfvars` бачить курсовий акаунт і дописує `name_prefix` (той самий, що в core), `permissions_boundary_arn` межі платформи і `manage_account_level = false`; у власному акаунті цих рядків немає. Інша межа: `BOUNDARY_ARN=<ARN>`. Усі назви стеку тоді починаються з вашого префікса. Групу логів функції створює core теми 2; якщо `make preflight` пише, що її немає, доробіть core (ДЗ1).

**Інша версія датасету.** `make curate` і `make dataset-version` за замовчуванням працюють з жовтнем–груднем 2024. Іншу версію задають тими самими `MONTHS` і `DATASET_VERSION` в обох командах. Січень 2025 зі схемою v2 у ДЗ2, коли його manifest уже є в `validated/manifests/green/`:

```bash
make curate MONTHS="2025-01" DATASET_VERSION=green-2025-01-v2
make dataset-version MONTHS="2025-01" DATASET_VERSION=green-2025-01-v2
```

Таблиця `curated_green` після цього вказує на нову версію; попередні версії лишаються у своїх префіксах і manifest-ах.

**Повернути повідомлення з DLQ.** Коли причину відмови усунуто, `make redrive` переносить повідомлення з DLQ назад в основну чергу і показує стан перенесення.

**Контрольна точка.** Якщо конвеєр не запрацював, `make restore-checkpoint` запускає той самий валідатор з вашими правилами локально і пише в бакет `validated/` і місячні manifest-и жовтня–грудня; далі `make curate` і `make dataset-version`. Перевірте спершу, що `make validate-local` дає на грудні 50 591 рядок. Потрібні файли в `data/` і розгорнутий стек `ingest`; якщо не вдається і `make up`, зверніться до викладача.

## Гроші й прибирання

- Практикум коштує менше за $0.02 за розрахунком від прайс-листів us-east-1 (Lambda, Athena, S3). Поки стек живе, додаються аларм (до $0.10 на місяць, якщо в акаунті вже понад 10 алармів) і опитування черги event source mapping (≈8 640 порожніх запитів на добу, ≈$0.10 на місяць понад безкоштовний мільйон запитів акаунта). Актуальну ціну перевірте в AWS Pricing Calculator (https://calculator.aws/).
- CSV-копію в `reports/csv/green/` (≈16 МБ) можна видалити після `make report`; префікси `curated/green/<версія>/` не видаляйте, доки на них посилається manifest версії.
- `make clean-lab` видаляє зламаний тестовий файл, очищає DLQ, чекає до 70 с, доки очищення стане видимим, і друкує залишки; рядки зі станом мають закінчуватися на `ok`.
- Стек `ingest` **не видаляйте**: він потрібен у ДЗ2 і до кінця фінального проєкту. `make down CONFIRM=yes` — лише наприкінці курсу.
- Теги всіх ресурсів стеку: `course = cloud-ml`, `owner = <нік>`, `component` — `ingest` (черги, функція, сповіщення, політика), `observability` (топік, аларм, група логів), `analytics` (workgroup, база і таблиці Glue).

## Що далі використовують наступні теми

| Ресурс | Назва (з префіксом) | Вихід стеку або файл | Живе до |
|---|---|---|---|
| Місячні manifest-и | `validated/manifests/green/<yyyy-mm>.json` у бакеті `data` | `terraform output manifests` → `monthly_prefix`; схема — `schemas/monthly-manifest.schema.json` цієї теки | кінця фінального проєкту |
| Manifest версії датасету | `curated/manifests/green/<dataset_version>.json` | `manifests` → `dataset_prefix`; `evidence/dataset-version.json`; схема — `schemas/dataset-manifest.schema.json` | кінця фінального проєкту |
| Дані зон | `validated/green/year=/month=/`, `curated/green/<dataset_version>/`, `quarantine/green/` | `data_bucket` | кінця фінального проєкту |
| Сповіщення бакета з EventBridge | єдине сповіщення бакета `data`, `eventbridge = true` | `manifests` → `eventbridge` | кінця фінального проєкту |
| Черга і DLQ | `<префікс>-ingest`, `<префікс>-ingest-dlq` | `queue` | кінця фінального проєкту |
| Функція-валідатор | `<префікс>-validator`, логи `/aws/lambda/<префікс>-validator` | `validator` | кінця фінального проєкту |
| Топік і аларм | `<префікс>-ingest-alerts`, `<префікс>-ingest-dlq-not-empty` | `alerts` | кінця фінального проєкту |
| Athena і Glue | workgroup `<префікс>-lake`, база `<префікс з _>_lake`, таблиці `validated_green` і `green_csv`; `curated_green` створює CTAS і вказує на останню версію | `athena` (без `curated_green`); `evidence/ctas-<версія>.json` | кінця фінального проєкту |
| Січень 2025 у карантині | `quarantine/green/year=2025/month=01/` | — | до ДЗ2 (схема v2) |
