"""Локальний приймач для перевірки емулятора без хмари."""
import itertools
import json
import os
import uuid
from functools import partial

from aiohttp import web
from dotenv import load_dotenv

SENSOR_TYPES = {"temperature", "humidity", "light"}

# кирилиця в помилках без \u-послідовностей
json_response = partial(web.json_response, dumps=partial(json.dumps, ensure_ascii=False))


def validate(data) -> str | None:
    """Повертає опис помилки або None, якщо повідомлення коректне."""
    if not isinstance(data, dict):
        return "тіло має бути JSON-об'єктом"
    for field in ("sensor_id", "sensor_type", "unit", "measured_at"):
        if not isinstance(data.get(field), str) or not data[field]:
            return f"поле {field} має бути непорожнім рядком"
    if data["sensor_type"] not in SENSOR_TYPES:
        return f"невідомий sensor_type: {data['sensor_type']}"
    location = data.get("location")
    if not isinstance(location, dict):
        return "поле location має бути об'єктом"
    for name, value in (("value", data.get("value")),
                        ("location.lat", location.get("lat")),
                        ("location.lon", location.get("lon"))):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"поле {name} має бути числом"
    return None


async def ingest(request: web.Request) -> web.Response:
    if request.headers.get("x-api-key") != request.app["api_key"]:
        return json_response({"error": "невірний ключ доступу"}, status=403)
    try:
        data = await request.json()
    except ValueError:
        return json_response({"error": "тіло не є JSON"}, status=400)
    error = validate(data)
    if error:
        return json_response({"error": error}, status=400)

    number = next(request.app["counter"])
    if number % 100 == 1:  
        print(f"#{number}: {data}", flush=True)
    return json_response({"message_id": str(uuid.uuid4())}, status=202)


def main():
    load_dotenv()
    app = web.Application()
    app["api_key"] = os.getenv("API_KEY", "local-dev-key")
    app["counter"] = itertools.count(1)
    app.router.add_post("/measurements", ingest)
    web.run_app(app, host="127.0.0.1", port=int(os.getenv("MOCK_PORT", "8080")),
                access_log=None)


if __name__ == "__main__":
    main()
