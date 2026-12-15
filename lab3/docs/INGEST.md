# Приймання даних у чергу

```
Емулятор ──POST /measurements──► API Gateway (REST) ──SendMessage──► SQS
             x-api-key             ключ + валідація
```

Приймачем є API Gateway з прямою інтеграцією в SQS: функції-приймача немає.
Інфраструктура описана в [`../terraform/`](../terraform/).

## Схема повідомлення

Повна JSON Schema: [`measurement.schema.json`](../terraform/measurement.schema.json).

| Поле | Тип | Обмеження |
|---|---|---|
| `sensor_id` | рядок | 1–64 символи |
| `sensor_type` | рядок | `temperature`, `humidity`, `light` або `camera` |
| `value` | число | |
| `unit` | рядок | 1–16 символів |
| `location.lat` | число | від -90 до 90 |
| `location.lon` | число | від -180 до 180 |
| `measured_at` | рядок | ISO 8601 в UTC, наприклад `2026-01-15T10:30:00.123Z` |

Усі поля обов'язкові для датчиків температури, вологості та освітленості. Повідомлення камери
(`sensor_type: camera`) замість `value` і `unit` містить `object_key` та `content_type`
(див. [BLOB.md](BLOB.md)).

## Відповіді

| Код | Коли | Тіло |
|---|---|---|
| `202` | повідомлення в черзі | `{"message_id": "..."}` |
| `400` | не JSON або не відповідає схемі | текст з описом помилки |
| `403` | немає `x-api-key` або він невірний | `{"message": "Forbidden"}` |
| `415` | `Content-Type` не `application/json` | |
| `429` | перевищено ліміт запитів або добову квоту | |
| `500` | черга не прийняла повідомлення | `{"error": "failed to enqueue message"}` |

## Розгортання

```bash
cd lab3/terraform
terraform init
terraform apply
terraform output -raw ingest_url   # адреса приймача
terraform output -raw api_key      # ключ доступу
```

Одразу після розгортання новий ключ ще хвилину-дві може отримувати `403`,
доки AWS не поширить його.

Ці два значення записуються в `emulator/.env` як `TARGET_URL` та `API_KEY`.
Ключ не зберігається в репозиторії: він є лише в стані Terraform та `.env`, які виключені з git.

## Приклад запиту

```bash
curl -i -X POST "$(terraform output -raw ingest_url)" \
  -H "x-api-key: $(terraform output -raw api_key)" \
  -H "Content-Type: application/json" \
  -d '{
    "sensor_id": "temp-001",
    "sensor_type": "temperature",
    "value": 21.5,
    "unit": "°C",
    "location": {"lat": 49.8397, "lon": 24.0297},
    "measured_at": "2026-01-15T10:30:00.123Z"
  }'
```

Переглянути кількість повідомлень у черзі:

```bash
aws sqs get-queue-attributes --queue-url "$(terraform output -raw queue_url)" \
  --attribute-names ApproximateNumberOfMessages
```

## Результати перевірки

Відповіді `202` (коректне повідомлення), `400` (бракує полів) і `403` (невірний ключ):

![Запити curl з відповідями 202, 400 і 403](request_errors.png)

Емулятор, 15 секунд роботи: 665 повідомлень, 0 помилок.

![Журнал емулятора](emulator_test.png)

## Чому приймач не обробляє дані, а лише складає їх у чергу

- **Швидка відповідь.** Датчик чекає тільки на запис у чергу, а не на обчислення й базу даних.
- **Згладжування піків.** Черга накопичує сплеск, а функції розбирають його зі швидкістю, яку витримує база.
- **Надійність.** Якщо обробник чи база недоступні, повідомлення залишаються в черзі й обробляються пізніше.
- **Незалежні зміни.** Логіку обробки можна змінювати, не чіпаючи приймач і датчики.
- **Менше коду й витрат.** Пряма інтеграція не потребує функції на кожен запит.
