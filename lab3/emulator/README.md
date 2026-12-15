# Емулятор IoT-датчиків

Емулює три датчики, кожен надсилає вимірювання окремим `POST`-запитом зі своєю частотою.

| Датчик | `sensor_type` | Одиниця | Інтервал за замовчуванням |
|---|---|---|---|
| `temp-001` | `temperature` | `°C` | 50 мс |
| `hum-001` | `humidity` | `%` | 70 мс |
| `light-001` | `light` | `lux` | 100 мс |

## Формат повідомлення

```json
{
  "sensor_id": "temp-001",
  "sensor_type": "temperature",
  "value": 9.87,
  "unit": "°C",
  "location": {"lat": 49.8397, "lon": 24.0297},
  "measured_at": "2026-01-15T10:30:00.123Z"
}
```

Ключ доступу передається в заголовку `x-api-key`.

## Налаштування

Усі параметри задаються змінними середовища або у файлі `.env`:

```bash
cp .env.example .env
```

Обов'язкові змінні: `TARGET_URL` і `API_KEY`. Інтервали приймаються лише в межах 20–100 мс,
тривалість `DURATION_SECONDS` — від 1 до 600 с. Інакше емулятор завершується з помилкою.

## Локальний запуск (без хмари)

Потрібен Python 3.11 або новіший.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

У першому терміналі запустіть тестовий приймач, у другому — емулятор:

```bash
python mock_receiver.py
python emulator.py
```

Зупинити емулятор раніше можна через `Ctrl+C`: він дочекається відповідей і виведе підсумок.

## Запуск у Docker

```bash
docker build -t iot-emulator .
docker run --rm --env-file .env \
  -e TARGET_URL=http://host.docker.internal:8080/measurements \
  iot-emulator
```

`host.docker.internal` дає контейнеру доступ до приймача на вашому комп'ютері
(Docker Desktop). Для хмарного приймача вкажіть його адресу в `.env` і приберіть `-e`.

## Журнал

Кожні 5 секунд і після завершення виводиться кількість надісланих повідомлень і помилок,
загальна та по датчиках у форматі `надіслано/помилок`. Помилкою вважається відповідь не з
кодом 2xx, тайм-аут або збій з'єднання.

## Камера (необов'язково)

Якщо задати `UPLOAD_URL`, емулятор додатково працює як камера `cam-001`: раз на `CAMERA_INTERVAL_S`
секунд (10–30) створює знімок PNG, отримує посилання для завантаження, вантажить файл прямо в S3 і
лише потім надсилає в чергу повідомлення з ключем об'єкта.

```bash
export UPLOAD_URL="$(terraform -chdir=../terraform output -raw upload_url)"
CAMERA_INTERVAL_S=10 DURATION_SECONDS=35 python emulator.py
```

Локальний `mock_receiver.py` також приймає `/uploads` та імітує завантаження, тож камеру можна
перевірити без хмари (`UPLOAD_URL=http://localhost:8080/uploads`).
