# Сервіси поруч

Сервіси AWS, яких немає ні в практиці, ні в оглядах тем 1–2. Для розділу «Сервіси поруч» у README оберіть два з них і для кожного напишіть короткий ADR: за якої умови (число або сигнал) ви б його додали, що він замінить або доповнить і що зміниться у вартості, IAM і логах.

## AWS Resource Explorer

**Що це.** Пошук ресурсів за назвою, тегом чи ID у регіонах акаунта; з 2025-10-06 увімкнений за замовчуванням, а сам пошук безкоштовний.

**Коли згадати.** Для скрипта leftovers: знайти забуті ENI, образи чи log groups у регіоні, де ви не працювали. Щоб шукати в усіх регіонах одразу, треба ввімкнути cross-Region search з регіоном-агрегатором.

**У Google Cloud:** Cloud Asset Inventory (пошук ресурсів).

Документація: <https://docs.aws.amazon.com/resource-explorer/latest/userguide/welcome.html>

## AWS Control Tower

**Що це.** Розгортає landing zone для багатьох акаунтів поверх AWS Organizations, Service Catalog і IAM Identity Center: Account Factory для нових акаунтів і controls, що стежать за відхиленням від правил.

**Коли згадати.** Коли ML-команда переходить від одного навчального акаунта до схеми dev / staging / prod і окремого sandbox для експериментів; для одного акаунта курсу це зайве.

**У Google Cloud:** немає прямого.

Документація: <https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html>

## AWS Backup

**Що це.** Централізовані плани резервного копіювання з розкладом і строком зберігання для S3, EBS, EFS, DynamoDB, RDS тощо, з копіями в інший регіон чи акаунт.

**Коли згадати.** Коли бакет models чи розмічені дані не відтворити повторним запуском конвеєра: версіонування рятує від перезапису, але не від видалення бакета чи компрометації акаунта. Для S3 потрібне ввімкнене версіонування — у data і models воно вже є.

**У Google Cloud:** Backup and DR Service.

Документація: <https://docs.aws.amazon.com/aws-backup/latest/devguide/whatisbackup.html>

## Amazon S3 Storage Lens

**Що це.** Аналітика використання сховища на рівні акаунта і бакетів: обсяг, кількість і розмір об'єктів, захист даних, кандидати на економію; безкоштовні метрики мають історію 14 днів, платні розширені (активність, префікси) — 15 місяців.

**Коли згадати.** Щоб перевірити, чи працюють lifecycle-правила ДЗ1: знайти бакети, де ростуть noncurrent-версії чи незавершені multipart-завантаження, і де середній розмір об'єкта вказує на проблему дрібних файлів з Т1.

**У Google Cloud:** Storage Insights (Cloud Storage).

Документація: <https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage_lens.html>

## AWS Transfer Family

**Що це.** Керовані SFTP-, FTPS-, FTP- і AS2-сервери, що пишуть файли прямо в S3 або EFS з доступом через IAM.

**Коли згадати.** Коли партнер чи замовник постачає дані лише по SFTP: файли потрапляють у data/raw/ і далі йдуть тим самим конвеєром Т3. Endpoint тарифікується погодинно, тож для навчання його не вмикаємо.

**У Google Cloud:** немає прямого (перенесення даних — Storage Transfer Service).

Документація: <https://docs.aws.amazon.com/transfer/latest/userguide/what-is-aws-transfer-family.html>

## AWS Trusted Advisor

**Що це.** Автоматичні перевірки акаунта щодо вартості, безпеки, відмовостійкості, продуктивності й лімітів сервісів; у безкоштовному Basic Support доступні перевірки лімітів і частина перевірок безпеки й відмовостійкості.

**Коли згадати.** Як швидкий регулярний огляд навчального акаунта (відкриті порти, MFA для root, наближення до квот); повний набір перевірок вартості — на платних планах підтримки.

**У Google Cloud:** Active Assist (Recommender).

Документація: <https://docs.aws.amazon.com/awssupport/latest/user/trusted-advisor.html>

## Amazon Data Lifecycle Manager

**Що це.** Політики, що за розкладом створюють, зберігають і видаляють знімки томів EBS і AMI на основі EBS.

**Коли згадати.** Коли на томі EBS інстансу лежать підготовлений датасет чи середовище, які довго відтворювати: знімок за розкладом дає точку відновлення після Spot-переривання чи помилки, а політика сама видаляє старі знімки.

**У Google Cloud:** розклади знімків Persistent Disk (snapshot schedules).

Документація: <https://docs.aws.amazon.com/ebs/latest/userguide/snapshot-lifecycle.html>

## AWS Compute Optimizer

**Що це.** Рекомендації щодо розміру ресурсів і їхнього простою за метриками використання: інстанси EC2, томи EBS, функції Lambda, сервіси ECS на Fargate, NAT gateway, SageMaker AI тощо.

**Коли згадати.** Коли кошторис зі storage-compute.md треба звірити з фактичним використанням: інстанс завеликий, том EBS простоює, Lambda має зайву пам'ять. Огляд — у Т10.

**У Google Cloud:** Recommender (рекомендації щодо розміру VM).

Документація: <https://docs.aws.amazon.com/compute-optimizer/latest/ug/what-is-compute-optimizer.html>

## Amazon S3 Access Grants

**Що це.** Гранти «ідентичність → бакет, префікс чи об'єкт» з правами READ, WRITE або READWRITE для IAM-принципалів і напряму для користувачів і груп корпоративного каталогу через IAM Identity Center, за якими застосунок отримує короткоживучі облікові дані (GetDataAccess).

**Коли згадати.** Коли доступ до префіксів data/ потрібен десяткам людей з корпоративного каталогу, а окремі ролі чи Statement-и на кожну групу впираються в ліміти розміру політик. З trusted identity propagation IAM Identity Center кожен data event S3 у CloudTrail містить конкретного користувача, а не лише роль. Для однієї людини і двох ролей виконання ДЗ1 вистачає звичайних політик IAM.

**У Google Cloud:** немає прямого (найближче — IAM на managed folders і IAM Conditions за префіксом об'єкта в Cloud Storage).

Документація: <https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-grants.html>
