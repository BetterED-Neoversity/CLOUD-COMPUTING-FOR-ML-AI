# Домашнє завдання 4. Моніторинг і дрейф

Ця тека — повне ДЗ4: нічого з `lectures/` вона не читає. Практикуми Т7 і Т8 виконувати не обов’язково, `make start` готує все, що вони лишили б. Задачу й критерії оцінювання дивіться в завданні в LMS.

## Що в теці

| Шлях | Що це |
|---|---|
| `observe/` | стек Terraform `observe`: дашборд, аларми, розклад і правило «аларм → перенавчання» (його ви розгортаєте) |
| `observe/calibration.csv` | пороги алармів; рядок без порогу не створює аларму |
| `monitor/` | моніторинг-джоб `monitor.py`, пайплайн `eta-monitor` (SageMaker Python SDK v3), калібрування, зони CBD |
| `events/` | зразки події «CloudWatch Alarm State Change» (`ALARM` і `OK`) для перевірки правила |
| `pipeline/` | стек Terraform Т7: правила EventBridge, CD-функція, сповіщення. Його створює `make start`, якщо його ще немає |
| `eta_train/`, `steps/`, `pipeline_jobs/` | код пайплайна `eta-train`. У `pipeline_jobs/` лежать заглушки: ДЗ4 нічого не тренує |
| `scripts/` | `start.py` (`make start`), `make_env.py` (`monitor.env`), `teardown.py`, `local_monitor.py`, `leftovers.py`, `mask.py`, `exclusions.py` |
| `checkpoint/` | готове визначення пайплайна `eta-monitor` для локального маршруту |
| `incident/`, `logs/` | прибирання аларму-детектора й запити до логів (додатковий рівень) |
| `tests/` | перевірки `make start` без AWS |
| `evidence/` | ваші докази: їх додають до гілки `hw4` |

## Швидкий старт

З кореня репозиторію курсу:

```bash
make setup
git switch -c hw4
cd homework/dz4-monitoring
make local-monitor
make test
```

Два перші кроки працюють без AWS. Для хмарного маршруту:

```bash
export AWS_PROFILE=course AWS_REGION=us-east-1
make start
source monitor.env
```

Далі кроки з завдання: `make tfvars`, `make init`, `make pipeline-definition`, `make plan`, `make up`, `make pipeline`, `make run-monitor DAY=<дата>`, `make report DAY=<дата>`, `make test-rule`.

## Що робить `make start`

Він лише створює відсутнє мінімальне й нічого не перезаписує. `make start-check` показує, що він зробив би, нічого не змінюючи.

| Що перевіряє | Якщо відсутнє |
|---|---|
| `core`, `ingest` (ДЗ1, ДЗ2), стек `serve` і ендпоінт `InService` (ДЗ3) | друкує точну команду (`make -C ../dz2-sagemaker-training start`, `make -C ../dz3-deployment-inference start` або «Контрольна точка» ДЗ3) і зупиняється. `make start CHAIN=1` виконує цю команду сам |
| стек `pipeline` Т7 | створює його разом із образами з `../dz1-iac-containers/tlc-prep` (теги `lambda-0.3.0` і `processing-0.3.0`, наявні образи не будуються знову) |
| пайплайн `eta-train` | створює чернетку з описом `dz4-stub`. Справжнього пайплайна в ній немає: ні схвалених пакетів, ні запусків перенавчання. Справжній пайплайн Т7 лишається недоторканим |
| `train_stats.json` базового набору фіч | бере його з `../dz2-sagemaker-training/evidence/jobs.json`, а далі з еталонного набору курсу, і копіює в ваш бакет даних |

Нік, префікс і межу прав команда читає з `../dz1-iac-containers/core/terraform.tfvars`, а межу прав за відсутності ще й зі стану платформи. Експортувати нічого не потрібно. Історія replay із ДЗ3 не відновлюється: ДЗ4 працює зі звітами за дні, які є, або з локальним маршрутом. `make start` не запускає жодного джоба SageMaker, тож не вперається в квоти на одночасні запуски.

## Два маршрути й докази

| Маршрут | Команди | Що лягає в `evidence/` |
|---|---|---|
| Хмарний | `make start`, кроки з завдання, `make test-rule`, `make down`, `make leftovers` | `plan.txt`, звіт, ARN запуску, `rule-check.txt`, `leftovers.txt` |
| Локальний (без AWS) | `make local-monitor`, `make test`, `cp checkpoint/monitor-pipeline.json evidence/local/` | `evidence/local/terraform-test.txt`, `evidence/local/monitor-pipeline.json`, `evidence/local/day=2025-01-05/monitoring_report.csv` |

## Здача

Заповніть цей README у розділах «Запуск», «Що видно зі звіту» і «Сигнал і дія» (нижче) перед `make mask` і `make zip`. Запишіть, який маршрут ви виконали, звідки взято звіт (хмарний чи синтетичний) і що саме заблокувало хмарний маршрут, якщо ви перейшли на локальний.

| Що | Куди |
|---|---|
| README і файли з `evidence/` після `make mask` | гілка `hw4` у вашому репозиторії, тека `homework/dz4-monitoring/` |
| `hw4-evidence.zip` (`make zip`) | LMS разом із посиланням на гілку |

Не додавайте до гілки: `hw4-evidence.zip`, `monitor.env`, `observe/terraform.tfvars`, `pipeline/terraform.tfvars`, `backend.hcl`, `out/`, `data/`. Файли блокування провайдерів (`.terraform.lock.hcl`) у гілці лишаються.

## Прибирання

Порядок: `make down`, `make -C ../dz3-deployment-inference down`, `make leftovers`, `make mask`, `make zip`.

`make down` видаляє пайплайн `eta-monitor`, залишки інциденту, стек `observe` і, якщо його створив `make start`, стек `pipeline` разом із чернеткою `eta-train`. Стек із вашого практикуму Т7 він не чіпає: якщо ви виконували практикум, до `make leftovers` приберіть його командою `make -C ../../lectures/t07-mlops-pipelines down CONFIRM=yes`. У `evidence/leftovers.txt` не має бути рядків `EXISTS`. Core, ingest і реєстр моделей лишаються для наступних тем.

## Ваша здача

### Запуск

(що показав `make start`; ARN ручного виконання і його день, або причина переходу на локальний маршрут)

### Що видно зі звіту

(джерело звіту, версія моделі, кількість поїздок, що кажуть PSI і MAE та які є обмеження)

### Сигнал і дія

(результати перевірки `ALARM` і `OK`, яке правило запустило б `eta-train`, хто схвалює пакет, підтвердження прибирання)
