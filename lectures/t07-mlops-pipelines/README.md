# Тема 7. MLOps I: пайплайн eta-train, тригер на новий місяць, CD після схвалення, CI

Тека практикуму теми 7. Усі команди запускайте з неї; повний опис кроків — у блоці «Практикум» конспекту теми.

`make test` працює без акаунта. `make definition` теж не звертається до AWS, але читає `out/config.json`, який пише `make config` на кроці 0.

## Що в теці

| Файл чи тека | Що це |
|---|---|
| `steps/build_trainset.py` | перший крок пайплайна: правило вікна і гард від дублів (два TODO) |
| `eta_train/pipeline.py` | визначення пайплайна `eta-train` на SageMaker Python SDK 3.25.0 (три TODO) |
| `eta_train/` | командний рядок `python -m eta_train`: `definition`, `upsert`, `start`, `v1-config`, `compare-v1` |
| `pipeline/` | стек Terraform `pipeline`: ролі, правила EventBridge, SNS, CD-функція, Parameter Store, роль CI (один TODO в `ci.tf`) |
| `ci/github-actions.yml` | шаблон CI з OIDC |
| `scripts/` | `why_failed.py`, `who_started.py`, `replay_check.py`, `leftovers.py`, `checkpoint.py` |
| `tests/` | тести; стають зеленими, коли всі TODO зроблено |
| `ready/` | робочий розв'язок TODO; його використовує `make restore-checkpoint` |
| `events/` | приклади подій EventBridge для тестів |

CD-функція — модуль `tlc_prep/cd_deploy.py` бібліотеки `tlc-prep` з теми 2 (`../t02-iac-containers/tlc-prep/`); `make image` збирає образи з ним.

## Порядок роботи

1. `make preflight` — тести джобів теми 4, які запускає пайплайн, і стан тем 2–6. Якщо він пише `finish Topic 4 jobs first`, допишіть `features.py` (файл з `ready/` теми 4) і `TODO(A)` в `evaluate.py`. Якщо ДЗ3 теми 6 не зроблене, виконайте `make restore-checkpoint` у теці теми 6 (він потребує групи `tlc-eta` з версією `Approved`: найкоротший шлях є в README теми 5). Якщо `preflight` каже, що довідника зон `raw/taxi_zone_lookup.csv` немає (свіжий бакет курсового акаунта), виконайте `make zones`: крок Features читає цей файл роллю завдань, і доступ до нього тепер дає політика цієї теми, а не ДЗ2.
2. Сесія, як у темі 6 (`AWS_PROFILE`, `TLC_OWNER`, `TLC_NAME_PREFIX`), потім `make tfvars ALERT_EMAIL=<email>`: нік, префікс і межу прав платформи команда записує сама.
3. `make init`, `make image`, `make plan`, `make up`, `make config`, `make v1-config`.
4. TODO → `make test` і `make definition`, потім `make upsert`, `make start-january`, `make steps`, `make compare-v1 PACKAGE=…`. Якщо Train довго стоїть у `Starting` з `Insufficient capacity`, дочекайтеся ємності або розберіть записаний прогін викладача. `make upsert SPOT=0` доступний для власного акаунта з підтвердженою квотою on-demand. Після цього поверніть Spot командою `make upsert`.
5. `make approve PACKAGE=…`, `make cd-logs`, `make params`.
6. `make trigger-on`, `make reupload-january`, `make upload-february`, `make pending` — лютневу версію не схвалювати.
7. CI: умова `sub`, `make test`, `make definition`. Необов'язково: `github_repository` у tfvars, `make plan`, `make up`, `make ci-config` і workflow на GitHub.
8. `make replay-check`, `make break`, `make why-failed`, `make who-started`, `make leftovers`.

Усі цілі: `make help`. Цілі з позначкою [AWS] звертаються до акаунта.

## Гроші і прибирання

Платять лише джоби кроків під час виконань: Processing `ml.t3.medium` $0.05 за годину, Training `ml.m5.large` на Spot $0.115 за годину оплачених секунд (прайс-лист SageMaker, us-east-1; актуальну ціну перевірте в AWS Pricing Calculator, https://calculator.aws/). Пайплайн, правила, функція і параметри в простої не тарифікуються. Нічого не видаляйте: усе потрібне в ДЗ4; стек і пайплайн видаляє `make down CONFIRM=yes` наприкінці ДЗ4.

Теги: ресурси стека — `component = pipeline` (SNS і група логів — `observability`); джоби — `prep`, `train`, `eval`; пайплайн — `pipeline`; модель і конфігурація ендпоінта від CD — `serve`.

## Що далі використовують наступні теми

| Ресурс | Назва (`<префікс>` = `tlc-<нік>`) | Вихід стека або файл | Живе до |
|---|---|---|---|
| Пайплайн | `<префікс>-eta-train` | `pipeline = { name, arn }` | кінця ДЗ4 (ФП використовує той самий) |
| Параметри виконання | `NewMonthManifest`, `WindowMonths`, `TrainFrom`, `TestTo`, `MaeThreshold`, `TrainInstanceType` | визначення пайплайна | кінця ДЗ4 |
| Роль запуску пайплайна з EventBridge | `<префікс>-eta-trigger` | `roles.trigger` | кінця ДЗ4 |
| CD-функція і відкат | `<префікс>-eta-deploy`, `/<префікс>/eta/previous-model-package-arn` | `cd = { function_name, rollback_parameter }` | кінця ДЗ4 |
| Поточна версія на ендпоінті | `/<префікс>/eta/current-model-package-arn` | `parameters.current_model_package_arn` | кінця ДЗ4 |
| Правила EventBridge | `<префікс>-eta-new-month`, `-eta-approved`, `-eta-pipeline-failed` | `rules` | кінця ДЗ4 |
| SNS-топік пайплайна | `<префікс>-pipeline-alerts` | `alerts.topic_arn` | кінця ДЗ4 |
| Manifest-и тренувальних наборів | `training-sets/green/<trainset_id>.json` у бакеті data | схема `training-set-manifest` | кінця курсу |
| Січнева версія у продакшні, лютнева у PendingManualApproval | група `<префікс>-eta` | реєстр моделей | рішення про лютневу — у ДЗ4 |

## Контрольна точка

`make restore-checkpoint` відновлює стан теми для теми 8: оновлює пайплайн з `ready/`, проганяє січень (і схвалює його версію, тож CD розгортає її) та лютий (його версія лишається на схваленні). Потребує `make up`, `make config`, `make v1-config`. Коштує два виконання.
