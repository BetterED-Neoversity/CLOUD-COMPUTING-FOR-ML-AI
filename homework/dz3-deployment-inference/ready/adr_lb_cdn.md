# ADR: чи потрібні ETA-сервісу власний балансувальник і CDN

- **Статус:** прийнято / відхилено (оберіть)
- **Дата:**
- **Автор:**

## Контекст

Що вже є: serverless-ендпоінт SageMaker AI за Lambda-фронтом з Function URL (AWS_IAM). Хто клієнти, скільки запитів, які вимоги до латентності.

## Що вже робить керований ендпоінт

<!-- 2–3 речення своїми словами. -->

## Відповідники в трьох хмарах (заповнено для обов'язкового рівня)

| Роль | AWS | Google Cloud | Azure |
|---|---|---|---|
| L7-балансувальник (HTTP, шляхи, health checks) | Application Load Balancer | Application Load Balancer (Cloud Load Balancing) | Application Gateway |
| L4-балансувальник (TCP / UDP) | Network Load Balancer | Network Load Balancer (Cloud Load Balancing) | Azure Load Balancer |
| Глобальний L7 / CDN | Amazon CloudFront | Cloud CDN (з глобальним Application Load Balancer) | Azure Front Door |

## Рішення

<!-- Одне речення: так / ні і для чого саме. -->

## Аргументи з числами (≥2)

| Аргумент | Число | Звідки |
|---|---|---|
| p95 end-to-end через Function URL | мс | evidence/loadtest_summary.json |
| $ за 1000 передбачень онлайн | $ | cost.md |
