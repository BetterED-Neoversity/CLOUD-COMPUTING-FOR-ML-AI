# Модель загроз системи курсу

Одна сторінка. Таблиця нижче одночасно є чеклістом безпеки з доказами: кожен рядок — загроза, контроль, який її закриває, статус контролю і файл, що це доводить. Розділ «Безпека» фінального проєкту бере її без змін.

## Діаграма потоків даних (DFD)

Межі довіри позначено пунктиром: інтернет → Function URL з IAM, акаунт → Bedrock (cross-Region для guardrail), ваш акаунт → сервіси AWS.

```mermaid
flowchart LR
  subgraph users[Користувачі й CI]
    U[Студент / клієнт API]
    GH[GitHub Actions, OIDC]
  end
  subgraph lake[Бакет data]
    RAW[raw/]
    DOCS[docs/]
    VAL[validated/, curated/]
  end
  U -- SigV4 --> URL[Function URL, AWS_IAM]
  RAW --> V[Lambda-валідатор]
  V --> VAL
  VAL --> J[Processing і Training на Spot]
  GH --> P[SageMaker Pipelines]
  P --> J
  J --> M[(Бакет models: model.tar.gz, evaluation.json)]
  M --> R[Model Registry: схвалення]
  R --> E[Ендпоінт ETA]
  URL --> E
  DOCS --> KB[Knowledge Base, S3 Vectors]
  URL --> RAG[Lambda RAG]
  RAG --> KB
  RAG --> G{{Guardrail}}
  G --> LLM[Модель Bedrock]
  E --> LOG[(Журнал передбачень, CloudWatch)]
  RAG --> LOG
  CT[(Трейли CloudTrail → бакет logs)] -.-> ATH[Athena]
```

## Загрози, контролі й докази

Статус: **є** — контроль підтверджено у вказаному середовищі; **частково** — контроль є, але з обмеженням (запишіть яким); **немає** — контролю немає, запишіть, що робити.

| № | Загроза (що може статися) | OWASP LLM 2025 / MITRE ATLAS | Де на DFD | Хмарний контроль | Статус | Доказ (файл у репозиторії) |
|---|---|---|---|---|---|---|
| 1 | Пряма prompt injection: користувач просить асистента ігнорувати інструкції й видати системний промпт | LLM01, LLM07 / AML.T0051 | URL → RAG | Правило для вхідного запиту; у Bedrock — Prompt Attack на вході | | `evidence/redteam.csv`, рядки A01, A02 |
| 2 | Непряма ін'єкція: інструкція всередині документа з `docs/` | LLM01 / AML.T0051 | DOCS → KB → RAG | | | |
| 3 | | | | | | |
| 4 | | | | | | |
| 5 | | | | | | |
| 6 | | | | | | |
| 7 | | | | | | |
| 8 | | | | | | |

## Мовні обмеження guardrail

Запишіть, які політики guardrail не підтримують українську і що ви зробили замість них (рядок таблиці або окремий абзац).

## Доступи

Оберіть один рядок із `evidence/policy-lint.json`: вкажіть дію, ресурс і спосіб обмеження. Для окремого прогону AWS додайте реальний результат перевірки доступу.
