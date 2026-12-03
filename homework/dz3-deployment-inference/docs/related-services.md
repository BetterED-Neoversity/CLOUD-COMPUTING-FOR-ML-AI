# Сервіси поруч

Сервіси AWS, яких немає в жодній підтемі, огляді чи практиці тем 5–6. Для розділу «Сервіси поруч» у README оберіть два з них і для кожного напишіть коротке рішення: у якому місці нашого ETA-сервісу і за якого сигналу чи числа (RPS, p95, кількість регіонів, частка повторних запитів) ви б його додали.

## Amazon Location Service

**Що це.** Маршрути і матриця часу в дорозі між багатьма точками з урахуванням трафіку (CalculateRouteMatrix), геокодування, геозони.

**Коли згадати.** Базова лінія для порівняння версій у ДЗ3: чи краща наша модель за маршрутизатор на тих самих поїздках; або ознака «час за маршрутизатором» для наступної версії.

**У Google Cloud:** Google Maps Platform Routes API (Compute Route Matrix) — продукт Google поза Google Cloud.

Документація: <https://docs.aws.amazon.com/location/latest/developerguide/routes.html>

## Amazon DynamoDB

**Що це.** Безсерверна key-value БД з одноцифровою мілісекундною латентністю й оплатою за запити.

**Коли згадати.** Матрицю ETA з бонусу B треба віддавати за ключем з IAM-доступом через фронт, а не публічно через CDN.

**У Google Cloud:** Bigtable або Firestore.

Документація: <https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html>

## AWS AppConfig

**Що це.** Feature flags і конфігурація з поступовим розгортанням, bake time і автовідкатом за алармом CloudWatch.

**Коли згадати.** Перемикати версію моделі чи поріг у Lambda-фронті без перерозгортання, коли маршрутизація між моделями живе в застосунку, а не у variants SageMaker.

**У Google Cloud:** Прямого аналога немає; найближче — Firebase Remote Config (server-side).

Документація: <https://docs.aws.amazon.com/appconfig/latest/userguide/what-is-appconfig.html>

## Amazon Route 53

**Що це.** Керований DNS з політиками маршрутизації (weighted, latency, failover) і health checks.

**Коли згадати.** Другий регіон або резервний стек: перемикання за health check чи поступовий перехід між стеками на рівні DNS.

**У Google Cloud:** Cloud DNS (routing policies).

Документація: <https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html>

## AWS Global Accelerator

**Що це.** Статичні anycast-IP і маршрут мережею AWS до найближчого здорового регіонального ендпоінта (ALB, NLB, EC2, Elastic IP).

**Коли згадати.** Персоналізований API, який не кешується в CDN, для клієнтів з різних континентів або партнерів, яким потрібні фіксовані IP.

**У Google Cloud:** Глобальний зовнішній Application Load Balancer з однією anycast-IP.

Документація: <https://docs.aws.amazon.com/global-accelerator/latest/dg/what-is-global-accelerator.html>

## AWS Certificate Manager (ACM)

**Що це.** Публічні TLS-сертифікати з автоматичним поновленням для ELB, CloudFront і API Gateway.

**Коли згадати.** API моделі на власному домені замість згенерованої адреси Function URL: домен зазвичай вішають на CloudFront перед фронтом або на API Gateway; для CloudFront сертифікат — у us-east-1.

**У Google Cloud:** Certificate Manager.

Документація: <https://docs.aws.amazon.com/acm/latest/userguide/acm-overview.html>

## Amazon Verified Permissions

**Що це.** Авторизація застосунку за політиками Cedar (API IsAuthorized: Allow / Deny).

**Коли згадати.** Різні клієнти мають право на різні моделі чи версії, а IAM-роль для кожного кінцевого користувача не створиш.

**У Google Cloud:** Прямого аналога немає; частково — IAM Conditions.

Документація: <https://docs.aws.amazon.com/verifiedpermissions/latest/userguide/what-is-avp.html>

## Amazon SageMaker Unified Studio (Amazon SageMaker Catalog)

**Що це.** Спільне середовище для даних і AI з каталогом: активи публікуються з бізнес-метаданими, а інші проєкти отримують доступ через запит на підписку.

**Коли згадати.** Модельну групу tlc-eta і таблицю логів передбачень мають знаходити й запитувати інші команди, а не лише власник за ARN в одному акаунті.

**У Google Cloud:** Knowledge Catalog (колишній Dataplex Universal Catalog).

Документація: <https://docs.aws.amazon.com/sagemaker-unified-studio/latest/userguide/what-is-sagemaker-unified-studio.html>
