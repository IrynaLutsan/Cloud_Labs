# Лабораторна робота 3: обробка даних IoT-сенсорів (serverless)

Емулятор трьох датчиків надсилає вимірювання через REST у чергу, serverless-функція обробляє їх
і зберігає в реляційній базі, окремий запит повертає історію. Повідомлення, які не вдалося
обробити, потрапляють у чергу недоставлених (DLQ). Сирі вимірювання додатково зберігаються
в DynamoDB, а знімки камери передаються прямо в S3 за підписаними посиланнями.

```
Емулятор ─► API Gateway ─► SQS ─► Lambda processor ─► RDS MySQL ◄─ Lambda history ◄─ API Gateway
```

Докладна схема: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Публічна адреса

| Призначення | Запит |
|---|---|
| Приймач | `POST https://mhpiyr48gb.execute-api.us-east-1.amazonaws.com/prod/measurements` |
| Історія | `GET https://mhpiyr48gb.execute-api.us-east-1.amazonaws.com/prod/sensors/{sensor_id}/history` |
| Посилання для завантаження знімка | `POST https://mhpiyr48gb.execute-api.us-east-1.amazonaws.com/prod/uploads` |

Обидва запити вимагають заголовок `x-api-key`. Ключ у репозиторії не зберігається:
`terraform output -raw api_key`. Адреса діє, доки інфраструктура розгорнута.

## Структура

| Шлях | Вміст |
|---|---|
| [`emulator/`](emulator/) | емулятор датчиків, Dockerfile, [інструкція із запуску](emulator/README.md) |
| [`functions/processor/`](functions/processor/) | обробка повідомлень із черги |
| [`functions/history/`](functions/history/) | запит історії |
| [`functions/upload/`](functions/upload/) | видача підписаних посилань для завантаження знімків |
| [`functions/common/`](functions/common/) | спільна робота з базою, залежності, сертифікат RDS |
| [`terraform/`](terraform/) | уся інфраструктура |
| [`docs/`](docs/) | документація та скріншоти перевірок |

## Документація

- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — конвеєр і призначення компонентів
- [INGEST.md](docs/INGEST.md) — приймання даних у чергу (завдання 2)
- [PROCESSING.md](docs/PROCESSING.md) — обробка функціями (завдання 3)
- [DATA.md](docs/DATA.md) — збереження та історія (завдання 4)
- [DLQ.md](docs/DLQ.md) — черга недоставлених повідомлень (бонус, завдання 5)
- [NOSQL.md](docs/NOSQL.md) — сирі дані в DynamoDB (бонус, завдання 6)
- [BLOB.md](docs/BLOB.md) — знімки камери в S3 (бонус, завдання 7)

## Розгортання

Потрібні Terraform 1.9+, Python 3 з `pip` і налаштовані облікові дані AWS.

```bash
sh lab3/functions/build.sh      # зібрати функції (перед кожним terraform plan/apply)
cd lab3/terraform
terraform init
terraform apply
```

Стан Terraform зберігається локально (`terraform.tfstate`) і в git не потрапляє.

## Демонстрація

З каталогу `lab3/emulator` після встановлення залежностей:

```bash
export TARGET_URL="$(terraform -chdir=../terraform output -raw ingest_url)"
export API_KEY="$(terraform -chdir=../terraform output -raw api_key)"
DURATION_SECONDS=300 python emulator.py

curl "${TARGET_URL%/measurements}/sensors/temp-001/history?limit=5" -H "x-api-key: $API_KEY"
```

## Видалення ресурсів

```bash
cd lab3/terraform
terraform destroy
```

RDS працює цілодобово й може тарифікуватися, тому після демонстрації ресурси варто видалити.
Дані в базі при цьому втрачаються.
