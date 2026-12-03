# Тема 5. Практикум: MLflow App, тюнінг на Spot і SageMaker Model Registry

Файли практикуму теми 5. Покроковий опис і розв'язок — у лонгріді, блок «Практикум»; тут — що лежить у теці і як нею користуватися. Усі команди виконуються з цієї теки (`lectures/t05-experiments-registry/`).

## Що в теці

| Шлях | Що це |
|---|---|
| `Makefile` | усі команди практикуму; `make help` показує список, цілі з позначкою [AWS] звертаються до акаунта |
| `config/registry.yaml` | експеримент MLflow, діапазони гіперпараметрів, 4 випробування по одному, ціни |
| `registry/` | стек `registry` у Terraform: група пакетів моделей `<prefix>-eta`, ролі `trainer` і `approver`, політика для ролі джобів; MLflow App спільний, його веде платформа курсу |
| `image/` | образ ETA: на ньому працюють випробування тюнінгу (`train`) і ендпоінти теми 6 (`serve`) |
| `image/eta_inference.py` | безпечне завантаження моделі (skops, SHA256, довірені типи) і прогноз; той самий код у контейнері й у перевірці |
| `jobs/train_tracked.py` | `train.py` з ДЗ2 без змін плюс run у MLflow після тренування |
| `spec/eta_spec.py`, `spec/sample.json` | InferenceSpec і SchemaBuilder SDK v3; зразок запиту |
| `steps/` | кроки практикуму через SageMaker Python SDK v3: `mlflow_ui`, `log_current`, `tune`, `evaluate_best`, `package`, `register`, `approve`, `trail`, `inprocess`, `report`, `cleanup_versions` (лише перед `make down`) |
| `docs/model-package.md` | схема версії в реєстрі |
| `scripts/` | `leftovers.sh` (що лишилося запущеним), `restore_checkpoint.sh` (контрольна точка, якщо ДЗ2 не вдалося) |
| `tests/` | pytest без AWS: пакет без pickle, підроблений файл, HTTP-контракт, IN_PROCESS, запити тюнінгу й реєстрації |
| `data/` | локальні пакети моделей; у git не потрапляють |
| `evidence/` | докази й `evidence/jobs.json`, який пам'ятає ваші джоби й версії; ДЗ3 і теми 6–8 читають з нього ARN |
| `evidence-masked/`, `cost.md` | з'являються після `make mask` і `make report`: копія доказів без номера акаунта і розрахунок вартості |
| `build/` | тимчасова тека з кодом випробувань, яку збирає `make tune`; у git не потрапляє |

Лаба читає стан ДЗ2 з `../../homework/dz2-sagemaker-training/evidence/jobs.json` (ознаки, запуск `run2`, а якщо його немає — `run1`, і його `evaluation.json`) і запускає скрипти ДЗ2 `jobs/train.py` та `jobs/evaluate.py` без змін.

## Порядок роботи

0. До заняття (≈10 хв): вхід в AWS, `export TLC_OWNER=<нік>` і `export TLC_NAME_PREFIX=tlc-$TLC_OWNER`, `make init OWNER=$TLC_OWNER`, `make preflight`, `make plan`, `make up`, `make image`. Хто не завершив ДЗ2: після `make up` — `make restore-checkpoint`.
1. `make ui` — посилання на MLflow UI; `make log-current` — модель ДЗ2 як run «current».
2. `make tune` — 4 випробування на Spot по одному, кожне як дочірній run; якщо квоту зайнято — `TRIALS=2` або `ON_DEMAND=1`.
3. `make evaluate` — оцінювальний джоб теми 4 для найкращого випробування.
4. `make package WHICH=current`, `make register WHICH=current`, `make approve`; `make package WHICH=candidate`, `make register WHICH=candidate`, `make approve-as-trainer` (очікувано AccessDenied).
5. `make trail` — хто і з якої ролі схвалив.
6. `make inprocess WHICH=candidate`, `make serve-local WHICH=candidate`.
7. `make report`, `make leftovers`, `make mask`.

TODO для вас (розв'язок — у лонгріді): `steps/tune.py` (тюнер) і `steps/register.py` (метадані версії). Список довірених типів у `image/eta_inference.py` уже заповнено, бо образ збирається в кроці 0; у кроці 4 ви його перевіряєте.

У ДЗ3 після порівняння: розгортати — `make approve APPROVE=candidate STAGE=staging` (роль approver, статус `Approved`, `ModelLifeCycle` = staging); не розгортати — нічого не змінюйте, кандидат лишається `PendingManualApproval`, а рішення записують у `comparison_report.md`. `STATUS=Rejected` потрібен лише для кандидата, якого вже схвалили зі стадією staging для A/B. Список версій і статусів — `make versions`.

**Найкоротший шлях до групи з двома версіями** (якщо ви пропустили частину кроків, а ДЗ3 вже чекає): крок 0 (або 0б з контрольною точкою ДЗ2), `make package WHICH=current`, `make register WHICH=current`, `make approve`, `make tune TRIALS=2`, `make evaluate`, `make package WHICH=candidate`, `make register WHICH=candidate`. Окремої контрольної точки самого реєстру немає: версії мусять посилатися на пакети у вашому бакеті.

## Гроші й прибирання

Розрахунок за прайс-листом Amazon SageMaker AI (us-east-1): тренування на `ml.m5.large` — $0.115 за годину до знижки Spot, Processing на `ml.t3.medium` — $0.05 за годину. MLflow App погодинно не тарифікується. Актуальну ціну перевірте в AWS Pricing Calculator (https://calculator.aws/). Чотири випробування й оцінювальний джоб завершуються самі. У навчальному акаунті тюнінг з чотирьох випробувань по одному триває ≈10 хвилин і коштує ≈$0.0040 (4 × ≈31,5 оплачених секунд Spot), оцінювальний джоб — ≈64 с і ≈$0.0009 (розрахунок).

Нічого з практикуму не видаляйте: група `<prefix>-eta` і пакети потрібні в ДЗ3 і темах 6–8. Перед тим як закрити ноутбук, `make leftovers` має показати `0` у рядках тюнінгу, тренування, Processing і tracking servers. `make down` — лише після фінального проєкту.

## Навчальний акаунт і префікс

Перед `make init` задайте префікс, який дав викладач: `export TLC_NAME_PREFIX=tlc-<нік>` і `export TLC_OWNER=<нік>`; `make init` сам запише в `registry/terraform.tfvars` межу прав платформи (`permissions_boundary_arn`) і ARN спільного MLflow App курсу. З префікса будуються назви групи, ролей і джобів. Імена в лонгріді подано з префіксом за замовчуванням `tlc` (`tlc-eta`); у навчальному акаунті вони починаються з вашого префікса, наприклад `tlc-student-eta`.

Компоненти тегів цієї теми: `registry` (ресурси стеку і, через групу, версії пакетів), `tune` (тюнінг і всі його випробування), `eval` (оцінювальний джоб).

## Що далі використовують наступні теми

| Ресурс | Назва | Звідки взяти | Скільки живе |
|---|---|---|---|
| Група пакетів моделей | `<prefix>-eta` (за замовчуванням `tlc-eta`) | `terraform -chdir=registry output -json model_package_group` | до кінця фінального проєкту |
| Версія «current» | Approved, модель ДЗ2 | `evidence/jobs.json` → `registry[]`, `evidence/model_package-current.json` | до кінця фінального проєкту; тема 6 розгортає її ARN |
| Версія «candidate» | PendingManualApproval, найкраще випробування AMT | `evidence/jobs.json` → `registry[]`, `evidence/model_package-candidate.json` | рішення щодо неї — у ДЗ3 |
| Метадані версії | `CustomerMetadataProperties`: `hyperparameters`, `dataset_manifest`, `model_sha256`, … | `aws sagemaker describe-model-package` | теми 6, 7, 8 |
| Образ ETA | `tlc-prep:eta-0.2.0` за digest | `evidence/ecr-eta-image.json`, `InferenceSpecification` версії | до кінця фінального проєкту |
| MLflow App | спільний App курсу `tlc-platform-mlflow` | `terraform -chdir=registry output -raw mlflow_app_arn` | його веде платформа курсу |
| Ролі | `<prefix>-trainer`, `<prefix>-approver` | `terraform -chdir=registry output -json roles` | до кінця фінального проєкту |
| Подія схвалення | «SageMaker Model Package State Change» | EventBridge, шина default | правило створює тема 7 |
| `cost.md` | вартість випробувань і оцінювального джоба | ця тека | у вашому репозиторії |
