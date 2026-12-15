"""Локальний приймач для перевірки емулятора без хмари."""
import itertools
import json
import os
import re
import uuid
from functools import partial

from aiohttp import web
from dotenv import load_dotenv

SENSOR_TYPES = {"temperature", "humidity", "light", "camera"}
CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png"}
MAX_IMAGE_SIZE = 1024 * 1024

# кирилиця в помилках без \u-послідовностей
json_response = partial(web.json_response, dumps=partial(json.dumps, ensure_ascii=False))


def validate(data) -> str | None:
    """Повертає опис помилки або None, якщо повідомлення коректне."""
    if not isinstance(data, dict):
        return "тіло має бути JSON-об'єктом"
    for field in ("sensor_id", "sensor_type", "measured_at"):
        if not isinstance(data.get(field), str) or not data[field]:
            return f"поле {field} має бути непорожнім рядком"
    if data["sensor_type"] not in SENSOR_TYPES:
        return f"невідомий sensor_type: {data['sensor_type']}"
    location = data.get("location")
    if not isinstance(location, dict):
        return "поле location має бути об'єктом"
    numbers = [("location.lat", location.get("lat")), ("location.lon", location.get("lon"))]

    if data["sensor_type"] == "camera":
        if not isinstance(data.get("object_key"), str) or not data["object_key"]:
            return "поле object_key має бути непорожнім рядком"
        if data.get("content_type") not in CONTENT_TYPES:
            return "поле content_type має бути image/jpeg або image/png"
    else:
        if not isinstance(data.get("unit"), str) or not data["unit"]:
            return "поле unit має бути непорожнім рядком"
        numbers.append(("value", data.get("value")))

    for name, value in numbers:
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
    if number % 100 == 1 or data["sensor_type"] == "camera":  # кожне соте й усі знімки
        print(f"#{number}: {data}", flush=True)
    return json_response({"message_id": str(uuid.uuid4())}, status=202)


async def uploads(request: web.Request) -> web.Response:
    """Видає «посилання» на цей самий приймач: імітація підписаного URL для S3."""
    if request.headers.get("x-api-key") != request.app["api_key"]:
        return json_response({"error": "невірний ключ доступу"}, status=403)
    try:
        data = await request.json()
    except ValueError:
        return json_response({"error": "тіло не є JSON"}, status=400)
    sensor_id, content_type, size = (data.get("sensor_id"), data.get("content_type"),
                                     data.get("size_bytes"))
    if not isinstance(sensor_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sensor_id):
        return json_response({"error": "некоректний sensor_id"}, status=400)
    if content_type not in CONTENT_TYPES:
        return json_response({"error": "некоректний content_type"}, status=400)
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_IMAGE_SIZE:
        return json_response({"error": "size_bytes має бути від 1 до 1048576"}, status=400)

    key = f"images/{sensor_id}/{uuid.uuid4()}.{CONTENT_TYPES[content_type]}"
    request.app["expected"][key] = (content_type, size)
    return json_response({
        "upload_url": f"http://{request.host}/blob/{key}",
        "method": "PUT",
        "headers": {"Content-Type": content_type},
        "object_key": key,
        "expires_in": 300,
    })


async def blob(request: web.Request) -> web.Response:
    key = request.match_info["key"]
    expected = request.app["expected"].pop(key, None)  # посилання діє один раз
    body = await request.read()
    if expected is None or expected != (request.content_type, len(body)):
        return web.Response(status=403, text="SignatureDoesNotMatch")
    request.app["blobs"][key] = body
    print(f"знімок {key}: {len(body)} байт", flush=True)
    return web.Response(status=200)


def main():
    load_dotenv()
    app = web.Application(client_max_size=MAX_IMAGE_SIZE + 1024)
    app["api_key"] = os.getenv("API_KEY", "local-dev-key")
    app["counter"] = itertools.count(1)
    app["expected"], app["blobs"] = {}, {}
    app.router.add_post("/measurements", ingest)
    app.router.add_post("/uploads", uploads)
    app.router.add_put("/blob/{key:.+}", blob)
    web.run_app(app, host="127.0.0.1", port=int(os.getenv("MOCK_PORT", "8080")),
                access_log=None)


if __name__ == "__main__":
    main()
