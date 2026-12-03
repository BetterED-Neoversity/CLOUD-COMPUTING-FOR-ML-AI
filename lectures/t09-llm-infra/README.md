# Тема 9. LLM-інфраструктура: практикум

Асистент датасету: база знань Amazon Bedrock на S3 Vectors над документами системи курсу, сервіс RAG за Function URL з IAM і метрики токенів і вартості. Кроки, пояснення і розв'язок — у блоці «Практикум» конспекту теми 9.

## Що в теці

| Файл або тека | Що це |
|---|---|
| `rag/` | стек Terraform `rag`: векторний бакет і індекс S3 Vectors, база знань і джерело даних `docs/`, правило EventBridge → SQS → функція синхронізації, функція RAG за Function URL з `AWS_IAM`, профіль інференсу застосунку, журналювання викликів моделей (лише у власному акаунті), два аларми; тести `rag/tests/rag.tftest.hcl` |
| `../t02-iac-containers/tlc-prep/src/tlc_prep/rag_api.py`, `kb_sync.py`, `rag_local.py` | код функцій: сервіс RAG, синхронізація бази знань, локальний резерв без AWS |
| `docs/` | публічний PDF TLC і довідник системи курсу з файлами метаданих; також короткий текстовий словник для локального пошуку |
| `questions.json` | 10 контрольних запитань: 5 англійською, 5 українською |
| `scripts/` | `ask.py` (підписаний запит), `eval.py` (контрольний прогін), `metrics.py`, `prices.py`, `leftovers.py`, `checkpoint.py` |
| `tests/` | самоперевірка трьох TODO без AWS |
| `checkpoint/` | еталонні блоки трьох TODO для `make restore-checkpoint` |
| `adr.md` | шаблон ADR «де тримати вектори» |
| `api-vs-selfhost.ipynb`, `prices.json` | ноутбук «API проти власного хостингу» і знімок цін |
| `evidence/` | сюди скрипти пишуть результати: `before.json`, `after.json`, `eval.csv`, `metrics.json`, `eval-local.csv`, `leftovers.txt` |

## Порядок роботи

Усі команди — з цієї теки; `make help` показує всі цілі.

1. Самоперевірка: `make check`, потім `make eval-local` для локального пошуку. За потреби `make restore-checkpoint` відновлює еталонні файли і залишає ваші копії як `*.mine`.
2. Розгортання: `make tfvars OWNER=<ваш-нік>` (у навчальному акаунті вона сама додає префікс і межу прав), `make prepare`, `make plan`, `make up`.
3. Одне запитання до завантаження, потім `make upload` і `make jobs` до статусу `COMPLETE` без помилок. Повторіть те саме запитання, перевірте цитату в документі й виконайте `make eval`.
4. За доступності збережіть `make metrics`. Перед видаленням стека збережіть `docs_uri` з `terraform -chdir=rag output -json knowledge_base`.
5. Приберіть ресурси в день роботи: `make down CONFIRM=yes`, `make clean-docs DOCS="$docs_uri"`, `make leftovers`.

Теги образів у ECR незмінні. Якщо `lambda-0.9.0` уже існує або код змінився після першого збирання, використайте вільний тег, наприклад `make prepare VERSION=0.9.1`. Для повторного розгортання з тим самим образом перевірте, що його digest ще є в ECR і вказаний у `rag/image.auto.tfvars`.

У навчальному акаунті створюйте базу за виділеним вікном. За документацією Bedrock діють ліміти 100 баз і п'ять одночасних завдань індексації на акаунт у регіоні. У локальному CSV заповнюється лише перевірка пошуку. Токени та ціна з'являються лише після хмарної перевірки. Образ ECR залишається під політикою стека `core`. Актуальні тарифи перевіряйте в [AWS Pricing Calculator](https://calculator.aws/).

## Компоненти тегу component

Усі ресурси стека мають `component = rag`, групи логів — `component = observability`.

## Що далі використовують наступні теми

| Ресурс | Назва (префікс `tlc` у власному акаунті) | Вихід стека або файл | Строк |
|---|---|---|---|
| Сервіс RAG за Function URL з `AWS_IAM` | функція `tlc-rag-api` | `terraform output api` (`function_url`, `function_name`, `role_arn`) | до кінця поточної сесії |
| База знань | `tlc-rag-kb`, джерело даних `docs` | `terraform output knowledge_base` (`id`, `arn`, `data_source_id`) | до кінця поточної сесії |
| Векторне сховище | `tlc-vectors-<нік>`, індекс `docs` | `terraform output vectors` | до кінця поточної сесії |
| Профіль інференсу застосунку з тегами | `tlc-rag-llm` | `terraform output llm` (`profile_arn`) | до кінця поточної сесії |
| Журнал викликів моделей | `/aws/bedrock/tlc-invocations` (у навчальному акаунті — група платформи) | `terraform output observability` | до кінця поточної сесії |
| Аларми | `tlc-rag-throttles`, `tlc-rag-daily-cost` | `terraform output observability` | до кінця поточної сесії |

Після практикуму стек `rag` видаляють. Для ДЗ5 оператор групи відновлює його лише в межах одного вікна лаби й видаляє після останньої перевірки; кожен студент маскує запитання на клієнті (`redact_question` у `safeguards.py`) і перевіряє три запити: власний факт, брак джерела й маскування. Офлайн перевіряйте пошук за `evidence/eval-local.csv`.
