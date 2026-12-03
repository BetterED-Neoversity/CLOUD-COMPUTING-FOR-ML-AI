# Тема 4. Домашнє завдання 2: ознаки, тренування на Spot і оцінювання в SageMaker AI

Скелет домашнього завдання 2. Умова, кроки і критерії прийняття — на сторінці домашнього завдання в LMS; тут — що лежить у теці і як нею користуватися. Усі команди виконуються з цієї теки.

## Що в теці

| Шлях | Що це |
|---|---|
| `Makefile` | усі команди завдання; `make help` показує список, цілі з позначкою [AWS] звертаються до акаунта |
| `config/course.yaml` | вікна даних, інстанси, ціни, гіперпараметри двох запусків, пороги гейтів |
| `jobs/features.py` | Processing-джоб ознак: часове розбиття, агрегати пари зон з минулих місяців («медіанна швидкість пари зон за годину» і «медіанна відстань пари зон»), `train_stats.json` |
| `jobs/train.py` | тренувальний скрипт: `HistGradientBoostingRegressor`, чекпоінти кожні 50 дерев, відновлення з чекпоінта |
| `jobs/evaluate.py` | оцінювальний джоб: базова лінія, бутстреп-інтервал, зрізи, гейти, `evaluation.json` і `predictions.parquet` |
| `launch/` | запуск джобів через SageMaker Python SDK v3 (`ScriptProcessor`, `ModelTrainer`), звіт про вартість, докази |
| `train/` | стек `train` у Terraform: політика для ролі джобів з ДЗ1 і два збережені запити Logs Insights |
| `ingest-hw2/lighter/`, `ingest-hw2/basic/` | `queue.tf` і `lambda.tf` стеку ingest теми 3, з яких прибрано налаштування черги для ДЗ2: у `lighter/` (обов'язковий рівень) два, у `basic/` (додатковий рівень*) п'ять; `make ingest-hw2-start LEVEL=lighter` або `LEVEL=basic` кладе їх у `ingest/` |
| `ingest/` | стек ingest теми 3 з усіма п'ятьма налаштуваннями черги: `make start` створює його або впізнає той, що вже є (стан `ingest/terraform.tfstate` у S3 один). Стан спільний із практикою теми 3, тож `terraform apply` запускайте лише з цієї теки |
| `tlc-prep/` | бібліотека курсу (правила рядків, валідатор, контракти): з неї `make start` будує образ Lambda, а `make image` — образ Processing; крок 2.4 домашнього завдання додає в неї контракт `green_v2` |
| `sql/`, `scripts/lake.py` | CTAS в Athena і команди `make curate`, `make dataset-version` |
| `scripts/start.py` | `make start`: крок за кроком створює стан, з якого починається ДЗ2, і друкує `do:` або `skip:` для кожного кроку |
| `tests/` | pytest: point-in-time, часове розбиття, гейти, правило рівня датасету |
| `checks/dataset_rule.sql` | правило рівня датасету для Athena (у тестах його виконує DuckDB); додатковий рівень* пише запит сам, обов'язковий копіює готовий з `ready/` |
| `adr/cbd-congestion-fee.md` | шаблон ADR щодо нової колонки січня 2025 |
| `ddp/train_ddp.py` | завдання із зірочкою: DDP невеликої моделі PyTorch на 1 і 2 вузлах |
| `scripts/` | `local_curated.py` (локальна заміна контрольної точки теми 3), `idempotency.sh`, `leftovers.sh` |
| `ready/` | готові файли для обов'язкового рівня: скопіюйте кожен на той самий шлях без `ready/` |
| `docs/related-services.md` | список сервісів для розділу «Сервіси поруч» |
| `data/` | локальні дані, моделі й чекпоінти; `data/raw/` — файли Green taxi жовтня 2024 – січня 2025; у git не потрапляють |
| `evidence/` | сюди команди пишуть докази для здачі; `evidence/jobs.json` пам'ятає імена ваших джобів, `evidence/start-state.json` — що створив `make start` |

## Порядок роботи

0. Старт: `make start OWNER=<нік> ALERT_EMAIL=<адреса, яку читаєте>`. Потрібне лише завершене ДЗ1 (стек core). Команда створює стек ingest або впізнає наявний, кладе в `raw/` жовтень–грудень 2024, будує версію датасету жовтня–грудня і кладе в `raw/` січень 2025 (валідатор відхилить його за контрактом v1). Її можна повторювати: готове вона пропускає. Вартість — близько $0,2 на місяць, розрахунок.
1. Налаштування черги: `make ingest-hw2-start LEVEL=lighter` (обов'язковий рівень) або `LEVEL=basic` (додатковий рівень*), допишіть TODO в `ingest/queue.tf` і `ingest/lambda.tf`, `make ingest-hw2` (тест стеку і план без змін).
2. Локально: `make local-data`, `make local-curated`, образ (`docker buildx build --platform linux/amd64 --provenance=false --target processing -t tlc-prep:processing-0.2.0 --load tlc-prep`), `make local-features`, `make local-train RUN=run1`, `make local-evaluate RUN=run1`, `make test`. Нічого не коштує.
3. Стек: `make preflight`, `make init OWNER=<нік>`, `make plan`, `make up`, `make image`, `make zones`; додатковий рівень* — `make idempotency`.
4. Ознаки: `make features MANIFESTS="<ключ маніфесту версії датасету>"` (ключ — у `evidence/start-state.json`, поле `dataset_manifest_key`).
5. Тренування: `make train RUN=run1`; додатковий рівень* — ще `make train RUN=run2` і `make interrupt`.
6. Оцінювання: `make evaluate`; додатковий рівень* — `make evaluate RUN_DIR=<папка run2> PREVIOUS=<папка run1>`.
7. Докази: `make report` (вартість і теги джобів), `make evidence` (додатковий рівень*).
8. README, `make down`, `make zip` (архів з копією доказів, де номер акаунта замінено на `111122223333`).

Обов'язковий рівень копіює файли з `ready/` поверх відповідних файлів і пише лише завдання з позначкою `TODO(A)`. Додатковий рівень* пише й `TODO(B)`.

## Гроші й прибирання

Розрахунок за прайс-листом Amazon SageMaker AI (us-east-1): Processing на `ml.t3.large` — $0.10 за годину, на `ml.t3.medium` — $0.05, тренування на `ml.m5.large` — $0.115 за годину до знижки Spot, ML storage тренування — $0.14 за ГБ·міс. Актуальну ціну перевірте в AWS Pricing Calculator (https://calculator.aws/). Джоби завершуються самі: платите лише за хвилини, коли вони працюють. У курсовому акаунті кожен із трьох джобів працює менше хвилини (ознаки 54 с, навчання 73 с, з яких оплачено 28, оцінювання 49 с), а разом з підготовкою інстансу команда чекає 2–3 хв.

Стек `train` безкоштовний: політика IAM і збережені запити не тарифікуються. `make down` видаляє лише його; core (ДЗ1) та ingest живуть до кінця фінального проєкту; ingest знімає лише `make down-ingest CONFIRM=yes`. Після `make down` команди `aws sagemaker list-training-jobs --status-equals InProgress --name-contains "$TLC_NAME_PREFIX-"` і `aws sagemaker list-processing-jobs --status-equals InProgress --name-contains "$TLC_NAME_PREFIX-"` мають повернути порожні списки (без `--name-contains` у курсовому акаунті ви побачите джоби інших студентів), а `evidence/leftovers.txt` — рядки, що закінчуються на `0` або `gone`.

## Курсовий акаунт і власний акаунт

У курсовому акаунті задайте перед `make init` префікс, який дав викладач: `export TLC_NAME_PREFIX=tlc-<нік>` і `export TLC_OWNER=<нік>`. З префікса будуються назви політики, запитів і джобів. Роль джобів і журнали джобів належать платформі або core: стек `train` їх лише читає. У власному акаунті префікс за замовчуванням `tlc`, і назви збігаються з назвами в лонгріді.

Компоненти тегів цієї теми: `train` (ресурси стеку), `prep` (джоб ознак), `train` (джоби тренування), `eval` (оцінювальний джоб).

## Що далі використовують наступні теми

| Ресурс | Назва | Звідки взяти | Скільки живе |
|---|---|---|---|
| Ознаки й статистики | `s3://<data>/features/<features_version>/` (`train/`, `valid/`, `test/`, `train_stats.json`, `features_manifest.json`) | `evidence/jobs.json` → `features[-1].features_uri` | до кінця фінального проєкту |
| Моделі двох запусків | `s3://<models>/<run>/<job>/output/model.tar.gz` | `evidence/jobs.json` → `training[].model_uri` | до кінця фінального проєкту |
| Чекпоінти | `s3://<models>/<run>/checkpoints/` | `evidence/jobs.json` → `training[].checkpoints` | до кінця ДЗ2; далі їх можна видалити |
| `evaluation.json` і `predictions.parquet` | `s3://<models>/<run>/evaluation.json`, `.../predictions.parquet` | `evidence/jobs.json` → `evaluation[]` | до кінця фінального проєкту |
| Скрипти джобів | `jobs/features.py`, `jobs/train.py`, `jobs/evaluate.py` | ця тека | теми 5 і 7 запускають ті самі файли |
| Образ | `tlc-prep:processing-0.2.0` за digest | `evidence/ecr-image.json` | до кінця фінального проєкту |
| Стек `train` | вбудована (inline) політика `<prefix>-sagemaker-job-hw2` на ролі джобів | `make up` у цій теці | до `make down` ДЗ2; теми 5 і 7 застосовують його знову (`make up`, ≈1 хв, безкоштовно) |
| `cost.md` | вартість джобів за `BillableTimeInSeconds` | ця тека | у вашому репозиторії |
