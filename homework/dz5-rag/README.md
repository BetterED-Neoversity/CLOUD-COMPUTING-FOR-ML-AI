# ДЗ5. Захищений RAG-асистент для даних NYC TLC

Ця тека містить усе для ДЗ5: перевірки вашого випадку, код сервісу, стек Terraform і команди оператора групи. Практикуми тем 9 і 10 проходити не обов'язково. Потрібен Python 3.12 або новіший.

## Що робить кожен студент

У цій теці виконайте:

```bash
make setup
cp rag-homework/my-case.example.json rag-homework/my-case.json
```

`make setup` бере спільне середовище курсу, якщо воно поруч (`../../.venv`), інакше створює `.venv` тут. Далі:

1. Відредагуйте `rag-homework/my-case.json`: власне запитання, назва документа й дослівна цитата з нього. Готовий приклад питає про теги ресурсів і цитує `course-system-uk.md`: цей документ є в корпусі завжди.
2. Доповніть `redact_question` і `verified_source` у `rag-homework/safeguards.py`: підказки лежать у самому файлі.
3. Перевірте локально, без AWS:

```bash
make check CASE=rag-homework/my-case.json
```

Команда пише `evidence/rag.json` і друкує `PASS` або `REVIEW` для кожного випадку. Якщо викладач погодив локальний маршрут, цей файл і є вашим доказом.

4. Підготуйте входи для хмарної перевірки. Вони з'являються без мережі, адреса вже замаскована:

```bash
make planned CASE=rag-homework/my-case.json
```

Файл `evidence/planned.json` передайте оператору групи. Він виконає три запити під своєю роллю й поверне `evidence/replayed-<ваш нік>.json`: його додайте до звіту. Ваша роль не може викликати чужу адресу функції, тому самі ви її не викликаєте.

У звіт не потрапляють адреса функції, ARN, облікові дані й номер облікового запису.

## Що робить оператор групи

Одна людина на групу. Потрібні Terraform, Docker, AWS CLI, застосований `core` з ДЗ1 (`../dz1-iac-containers/core` або `CORE=<тека core>`) і вхід студентською роллю. Інструкція з кроками, цінами та очищенням: `operator.md`. Коротко:

```bash
OWNER=<нік> make start
make replay MEMBER=<нік учасника> PLANNED=<planned.json учасника>
make stop CONFIRM=yes
```

## Що де лежить

| Шлях | Призначення |
|---|---|
| `rag-homework/safeguards.py` | Ваше завдання: `redact_question` і `verified_source`. |
| `rag-homework/my-case.json` | Ваше запитання, документ і цитата (копія з `my-case.example.json`). |
| `rag-homework/check_rag.py` | Локальна перевірка трьох випадків і вашого, без AWS. |
| `rag-homework/check_cloud.py` | Входи для сервісу (`--dry-run`) або виклик сервісу, якщо ваша роль його може викликати. |
| `rag-homework/replay_planned.py` | Інструмент оператора: виконує `planned.json` учасника. |
| `docs/` | Корпус: довідник курсу й словник NYC TLC у Markdown. |
| `lib/tlc_prep/` | Код сервісу: обробник запиту й локальний пошук. |
| `rag/` | Terraform сервісу: Knowledge Base, S3 Vectors, Lambda, профіль моделі, ролі IAM. |
| `image/`, `scripts/`, `Makefile` | Образ Lambda, допоміжні скрипти й команди оператора. |
| `tests/` | Модульні тести коду сервісу (`make unit`). |
| `evidence/` | Ваші докази; не потрапляють у git. |

Необов'язково: `make docs` завантажує офіційний PDF-словник NYC TLC. Оператор тоді індексує й його. Локальні перевірки завжди читають Markdown-словник із `docs/tlc/`, тому в `my-case.json` для локального маршруту джерелом буде `data_dictionary_trip_records_green.md`.
