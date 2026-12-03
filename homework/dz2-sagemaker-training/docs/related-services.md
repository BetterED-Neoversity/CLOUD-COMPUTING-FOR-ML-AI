# Сервіси поруч

Сервіси AWS, яких немає ні в практиці, ні в оглядах тем 3 і 4. Для розділу «Сервіси поруч» у README оберіть два з них і для кожного напишіть 3–4 речення: де в ETA-системі він став би в пригоді, за якого сигналу чи числа ви б його додали і що зміниться у вартості, IAM і логах.

## AWS Database Migration Service (AWS DMS)

**Що це.** Переносить таблиці з операційних баз у S3: повне завантаження плюс безперервний CDC, у CSV за замовчуванням або в Parquet.

**Коли згадати.** Коли джерело даних для ML — production-база (PostgreSQL, MySQL, Oracle), а не файли, і потрібна свіжа копія змін без навантаження на базу запитами аналітиків.

**У Google Cloud:** Datastream.

Документація: <https://docs.aws.amazon.com/dms/latest/userguide/CHAP_Target.S3.html>

## Amazon AppFlow

**Що це.** Керована інтеграція SaaS-застосунків (Salesforce, Zendesk та інших) з S3 і Redshift без власного коду.

**Коли згадати.** Коли ознаки потрібні з CRM чи системи підтримки, а писати й підтримувати власні клієнти їхніх API невигідно.

**У Google Cloud:** BigQuery Data Transfer Service.

Документація: <https://docs.aws.amazon.com/appflow/latest/userguide/what-is-appflow.html>

## AWS Data Exchange

**Що це.** Каталог сторонніх датасетів за підпискою з доставкою як файли, API, дані Redshift або доступ до S3.

**Коли згадати.** Коли модель виграє від зовнішніх даних (погода, події, демографія для ETA), а домовлятися з кожним постачальником окремо довго.

**У Google Cloud:** BigQuery sharing (колишній Analytics Hub).

Документація: <https://docs.aws.amazon.com/data-exchange/latest/userguide/what-is.html>

## Amazon S3 Batch Operations

**Що це.** Одна операція над мільярдами об'єктів за manifest або звітом S3 Inventory (копіювання, теги, відновлення з Glacier, виклик Lambda) з відстеженням і звітом про завершення.

**Коли згадати.** Коли треба перетегувати, скопіювати чи переобробити всю історію raw/ одним керованим джобом зі звітом по кожному об'єкту, а не скриптом у циклі.

**У Google Cloud:** Storage batch operations.

Документація: <https://docs.aws.amazon.com/AmazonS3/latest/userguide/batch-ops.html>

## Amazon Redshift Serverless і zero-ETL integrations

**Що це.** Сховище даних без кластера; zero-ETL integrations реплікують у нього дані з Aurora, RDS, DynamoDB і SaaS-застосунків (Salesforce, SAP, ServiceNow) без власних ETL-джобів.

**Коли згадати.** Коли ознаки треба з'єднувати з бізнес-даними, які вже живуть у сховищі, і SQL-аналітики працюють там, а не з Parquet у data lake.

**У Google Cloud:** BigQuery (реплікація з баз — Datastream).

Документація: <https://docs.aws.amazon.com/redshift/latest/mgmt/zero-etl-using.html>

## Amazon Managed Service for Apache Flink

**Що це.** Керований Apache Flink для обробки потоків на Java, Scala, Python або SQL зі збереженням стану між подіями.

**Коли згадати.** Коли ознаки мають обчислюватися в потоці (ковзні середні за останні 15 хв, лічильники подій), а не пакетом раз на місяць.

**У Google Cloud:** Dataflow.

Документація: <https://docs.aws.amazon.com/managed-flink/latest/java/what-is.html>

## AWS Entity Resolution

**Що це.** Зіставлення і дедуплікація записів про ту саму сутність з різних джерел: за правилами, ML-зіставленням або через постачальників даних.

**Коли згадати.** Коли клієнт чи об'єкт приходить з кількох систем з різним написанням і без спільного ключа, а дублікати спотворюють ознаки й мітки.

**У Google Cloud:** немає прямого.

Документація: <https://docs.aws.amazon.com/entityresolution/latest/userguide/what-is-service.html>

## AWS Parallel Computing Service (AWS PCS)

**Що це.** Керований Slurm на EC2: AWS обслуговує контролер, вузли — групи інстансів On-Demand або Spot.

**Коли згадати.** Коли команда переносить у хмару наявні Slurm-задачі тренування з HPC-кластера і хоче власний кластер з чергами, а не окремі джоби SageMaker.

**У Google Cloud:** Cluster Director (Slurm або GKE).

Документація: <https://docs.aws.amazon.com/pcs/latest/userguide/what-is-service.html>

## AWS IoT Core

**Що це.** Керований брокер повідомлень MQTT і HTTPS для пристроїв з автентифікацією, зокрема сертифікатами X.509; правила IoT на SQL-подібній мові фільтрують повідомлення і надсилають їх у S3, Kinesis Data Streams, Firehose, Lambda чи SQS.

**Коли згадати.** Коли ETA має враховувати живу телеметрію машин (GPS-трекери шлють координати кожні кілька секунд), а не лише місячні файли TLC: правило IoT пише пакети в raw/ або в потік, і далі працює той самий контракт даних.

**У Google Cloud:** немає прямого: MQTT-брокер партнера + Pub/Sub.

Документація: <https://docs.aws.amazon.com/iot/latest/developerguide/what-is-aws-iot.html>

## AWS Glue Schema Registry

**Що це.** Безкоштовний серверний реєстр схем Avro, JSON Schema і Protobuf з версіями й режимами сумісності; серіалізатори для Kafka / MSK, Kinesis Data Streams, Managed Service for Apache Flink і Lambda перевіряють записи за схемою.

**Коли згадати.** Коли поїздки надходять потоком (Kinesis чи Kafka), а не місячними файлами: нову версію схеми з колонкою на кшталт cbd_congestion_fee реєстр приймає лише за правилом сумісності (наприклад, BACKWARD), а несумісну зміну відхиляє ще до запису в потік. Це керований аналог Schema Registry з Kafka.

**У Google Cloud:** Pub/Sub schemas (Avro, Protocol Buffer, ревізії); для Kafka — schema registry у Managed Service for Apache Kafka.

Документація: <https://docs.aws.amazon.com/glue/latest/dg/schema-registry.html>
