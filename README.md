# Cloud computing for ML/AI and data preprocessing — репозиторій курсу

Тут лежить усе, що в курсі запускають: готові файли до практикумів і домашніх завдань, ноутбуки, скрипти самоперевірки. Конспекти, квізи й умови домашніх завдань — у LMS.

Упродовж курсу ви будуєте одну ML-систему: вона прогнозує тривалість поїздки таксі на відкритих даних NYC TLC. Система працює в AWS, у регіоні `us-east-1`, і росте від теми до теми.

## Лекції і домашні завдання

У курсі два види практичної роботи:

- **Практикум** — практична частина конспекту теми (блок «Практикум»). Його кроки ви виконуєте, коли читаєте тему, або разом з викладачем на живому занятті. Практикум не оцінюється, розв'язок наведено в конспекті.
- **Домашнє завдання (ДЗ)** оцінюється, одне ДЗ охоплює дві теми. Умова, критерії й формат здачі наведені на сторінці ДЗ у LMS, а в теці ДЗ лежать стартові файли.

Файли тем лежать у `lectures/`, домашні завдання — у `homework/`. У темах 2, 4 і 6 окремого практикуму немає: практика цих тем — домашнє завдання.

Домашні завдання не залежать від практикумів: у теці ДЗ є все, що для нього потрібно, а `make start` у цій теці створює те, що лишили б попередні теми. Наступні ДЗ і практикуми спираються на стек `core` з ДЗ1, тому ДЗ1 виконайте першим.

| Тема | Лекція | Домашнє завдання |
|---|---|---|
| 1. Хмарна база під ML: S3, EC2 Spot, IAM, CloudWatch Logs | [`lectures/t01-cloud-base/`](lectures/t01-cloud-base/) | — |
| 2. Інфраструктура як код і контейнери: Terraform, ролі IAM для Lambda і SageMaker, образ в ECR | [`lectures/t02-iac-containers/`](lectures/t02-iac-containers/) | ДЗ1 (теми 1–2): [`homework/dz1-iac-containers/`](homework/dz1-iac-containers/) |
| 3. Дані для ML: data lake на S3, надходження через SQS і Lambda, валідація, Athena | [`lectures/t03-data-lake/`](lectures/t03-data-lake/) | — |
| 4. Препроцесинг і тренування в SageMaker AI: Processing-джоби, Training на Spot, гейти допуску | [`lectures/t04-sagemaker-training/`](lectures/t04-sagemaker-training/) | ДЗ2 (теми 3–4): [`homework/dz2-sagemaker-training/`](homework/dz2-sagemaker-training/) |
| 5. Експерименти і реєстр: MLflow на SageMaker AI, Automatic Model Tuning, SageMaker Model Registry | [`lectures/t05-experiments-registry/`](lectures/t05-experiments-registry/) | — |
| 6. Розгортання та інференс у SageMaker AI: serverless і real-time ендпоінти, пакетний скоринг, A/B і shadow, балансування і CDN | [`lectures/t06-deployment-inference/`](lectures/t06-deployment-inference/) | ДЗ3 (теми 5–6): [`homework/dz3-deployment-inference/`](homework/dz3-deployment-inference/) |
| 7. MLOps I: SageMaker Pipelines, тригери перенавчання в EventBridge, CD після схвалення, CI | [`lectures/t07-mlops-pipelines/`](lectures/t07-mlops-pipelines/) | — |
| 8. MLOps II: моніторинг і дрейф — CloudWatch, моніторинг-джоб у SageMaker Processing, якість в Athena | [`lectures/t08-monitoring-drift/`](lectures/t08-monitoring-drift/) | ДЗ4 (теми 7–8): [`homework/dz4-monitoring/`](homework/dz4-monitoring/) |
| 9. LLM-інфраструктура: Amazon Bedrock, Knowledge Bases, S3 Vectors | [`lectures/t09-llm-infra/`](lectures/t09-llm-infra/) | — |
| 10. Безпека, Responsible AI і вартість: Bedrock Guardrails, CloudTrail з Athena, Cost Explorer | [`lectures/t10-security-cost/`](lectures/t10-security-cost/) | ДЗ5 (теми 9–10): [`homework/dz5-rag/`](homework/dz5-rag/) |

## Як влаштований репозиторій

Основа системи — стек `core` з ДЗ1: бакети, ролі IAM, репозиторій образів. Його читають наступні теми й домашні завдання, тому ДЗ1 роблять першим.

Домашнє завдання не залежить від практикумів. Що з практикумів потрібно для ДЗ, уже лежить у теці ДЗ, а команда `make start` у цій теці створює в акаунті те, що мали створити практикуми попередніх тем. Якщо практикум ви виконали, `make start` нічого не змінює.

Не перейменовуйте й не переносьте теки: код шукає їх за цими шляхами.

```text
CLOUD-COMPUTING-FOR-ML-AI/
├── README.md                       цей файл
├── Makefile                        make setup, make test, make lab, make aws-profile
├── requirements.txt                Python-залежності всього курсу; ставить їх make setup
├── scripts/                        профілі AWS CLI і значення платформи, які читає make tfvars
├── tests/                          перевірка, що в репозиторії немає ключів і номерів акаунтів (make test)
├── lectures/                       теми курсу
│   ├── t01-cloud-base/             практикум теми 1
│   ├── t02-iac-containers/         бібліотека tlc_prep, з якої збирають образи практикумів
│   ├── t03-data-lake/              практикум теми 3
│   ├── t04-sagemaker-training/     практики немає: див. ДЗ2
│   ├── t05-experiments-registry/   практикум теми 5
│   ├── t06-deployment-inference/   практики немає: див. ДЗ3
│   ├── t07-mlops-pipelines/        практикум теми 7
│   ├── t08-monitoring-drift/       практикум теми 8
│   ├── t09-llm-infra/              практикум теми 9
│   └── t10-security-cost/          практикум теми 10
└── homework/                       домашні завдання
    ├── dz1-iac-containers/         ДЗ1, теми 1–2
    ├── dz2-sagemaker-training/     ДЗ2, теми 3–4
    ├── dz3-deployment-inference/   ДЗ3, теми 5–6
    ├── dz4-monitoring/             ДЗ4, теми 7–8
    └── dz5-rag/                    ДЗ5, теми 9–10
```

У кожній теці є `README.md`: що в ній лежить, порядок команд, гроші й прибирання.

## Як почати

Файли курсу лежать у репозиторії [BetterED-Neoversity/CLOUD-COMPUTING-FOR-ML-AI](https://github.com/BetterED-Neoversity/CLOUD-COMPUTING-FOR-ML-AI), копія: `git clone https://github.com/BetterED-Neoversity/CLOUD-COMPUTING-FOR-ML-AI.git`. Роботи здають гілкою вашого власного приватного репозиторію на GitHub, у який може писати ментор: як його створити і наповнити файлами курсу, описує крок 0 домашнього завдання 1, тому далі працюйте в ньому, а не в клоні репозиторію курсу. Потрібні AWS CLI версії 2.32 або новішої, Python 3.12 або новіший (перевірено на 3.12) і `make`. На Windows працюйте у WSL. Як увійти в навчальний акаунт курсу і створити профіль CLI командою `make aws-profile OWNER=<нік>`, описує крок 0 ДЗ1.

```bash
make setup
```

Команда створює теку `.venv` і ставить у неї залежності з `requirements.txt`. Якщо `python3` у вашій системі старіший, вкажіть потрібну версію явно: `make setup PYTHON=python3.12`. Якщо в Ubuntu або WSL команда скаже, що немає `ensurepip`, встановіть пакет `python3-venv`.

Перевірити, що у ваших файлах немає номерів акаунтів, ключів доступу і шляхів до домашньої теки, можна без акаунта AWS і без мережі:

```bash
make test
```

Самоперевірка — `make test` у теці теми або ДЗ (у темі 9 — `make check`): вона також працює без акаунта AWS, а що саме перевіряє, написано в README теки.

JupyterLab з ноутбуками курсу відкриває `make lab`. Запускайте його з кореня репозиторію в окремому вікні термінала; зупиняє його Ctrl+C.

## Як працювати з темою

1. Прочитайте конспект теми в LMS.
2. Перейдіть у теку теми (`lectures/tNN-…`) або домашнього завдання (`homework/dzN-…`). Команди в конспекті й на сторінці ДЗ посилаються на файли відносними шляхами (`lab/…`, `core/…`), тому їх виконують саме з цієї теки.
3. Виконайте практикум або домашнє завдання і самоперевірку.
4. Видаліть платні ресурси. Що видалити одразу, а що лишити для наступної теми, написано в README теки.

## Правила

- Не додавайте в репозиторій ключі доступу, номери акаунтів і файли з обліковими даними. У прикладах номер акаунта завжди `111122223333`. `make test` шукає номери акаунтів, ідентифікатори ключів і шляхи до домашньої теки в усіх текстових файлах.
- Не змінюйте імена ресурсів: наступні теми шукають бакет, ролі й групи логів за іменами з попередніх.
- Ставте теги `course=cloud-ml`, `component` і `owner` на все, що їх підтримує. За ними в темі 10 ви розкладете рахунок курсу на частини.
- Скільки коштує завдання, написано в README теми. Суми там — розрахунок за прайс-листами AWS і виміряним використанням, з датою.
