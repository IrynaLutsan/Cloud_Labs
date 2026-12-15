"""GET /sensors/{sensor_id}/history: історія вимірювань датчика, найновіші першими."""
import json
import logging
from decimal import Decimal

import blob
import db
import raw_store
import timeutil

log = logging.getLogger()
log.setLevel(logging.INFO)

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
IMAGE_URL_TTL = 600  # секунд, строк дії посилання на знімок

QUERY = """
SELECT sensor_id, sensor_type, value, unit, converted_value, converted_unit,
       delta, is_anomaly, anomaly_reason, lat, lon, measured_at
FROM measurements
WHERE {where}
ORDER BY measured_at DESC
LIMIT %s
"""

IMAGE_QUERY = """
SELECT sensor_id, object_key, content_type, size_bytes, lat, lon, measured_at
FROM images
WHERE {where}
ORDER BY measured_at DESC
LIMIT %s
"""


def parse_time(name: str, text: str):
    # незакодований "+" у рядку запиту перетворюється на пробіл
    try:
        return timeutil.parse_utc(text.replace(" ", "+"))
    except timeutil.NoTimezone:
        raise ValueError(f"{name}: вкажіть часовий пояс, наприклад Z") from None
    except ValueError:
        raise ValueError(f"{name}: очікується час у форматі ISO 8601") from None


def parse_request(event: dict):
    sensor_id = event["pathParameters"]["sensor_id"]
    params = event.get("queryStringParameters") or {}

    start = parse_time("from", params["from"]) if "from" in params else None
    end = parse_time("to", params["to"]) if "to" in params else None
    if start and end and start > end:
        raise ValueError("from має бути не пізніше to")

    try:
        limit = int(params.get("limit", DEFAULT_LIMIT))
    except ValueError:
        raise ValueError("limit має бути цілим числом") from None
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit має бути від 1 до {MAX_LIMIT}")

    source = params.get("source", "sql")
    if source not in ("sql", "nosql"):
        raise ValueError("source має бути sql або nosql")

    return sensor_id, start, end, limit, source


def build_query(template, sensor_id, start, end, limit):
    conditions, args = ["sensor_id = %s"], [sensor_id]
    if start:
        conditions.append("measured_at >= %s")
        args.append(start)
    if end:
        conditions.append("measured_at <= %s")
        args.append(end)
    return template.format(where=" AND ".join(conditions)), [*args, limit]


def to_item(row) -> dict:
    (sensor_id, sensor_type, value, unit, converted_value, converted_unit,
     delta, is_anomaly, anomaly_reason, lat, lon, measured_at) = row
    return {
        "sensor_id": sensor_id,
        "sensor_type": sensor_type,
        "value": value,
        "unit": unit,
        "converted_value": converted_value,
        "converted_unit": converted_unit,
        "delta": delta,
        "is_anomaly": bool(is_anomaly),
        "anomaly_reason": anomaly_reason,
        "location": {"lat": lat, "lon": lon},
        "measured_at": timeutil.format_utc(measured_at),
    }


def with_image_url(item: dict) -> dict:
    # у відповіді не вічне посилання, а таке, що діє обмежений час
    item["image_url"] = blob.read_url(item["object_key"], IMAGE_URL_TTL)
    item["image_url_expires_in"] = IMAGE_URL_TTL
    return item


def to_image_item(row) -> dict:
    sensor_id, object_key, content_type, size_bytes, lat, lon, measured_at = row
    return with_image_url({
        "sensor_id": sensor_id,
        "sensor_type": "camera",
        "object_key": object_key,
        "content_type": content_type,
        "size_bytes": size_bytes,
        "location": {"lat": lat, "lon": lon},
        "measured_at": timeutil.format_utc(measured_at),
    })


def to_raw_item(item) -> dict:
    """Сире вимірювання з DynamoDB: повідомлення в тому вигляді, як воно надійшло."""
    raw = {**item["payload"], "measured_at": item["measured_at"]}
    return with_image_url(raw) if raw.get("sensor_type") == "camera" else raw


def json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(type(value))


def respond(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(body, ensure_ascii=False, default=json_default),
    }


def lambda_handler(event, context):
    try:
        request = parse_request(event)
    except ValueError as error:
        return respond(400, {"error": str(error)})

    sensor_id, start, end, limit, source = request
    if source == "nosql":
        items = [to_raw_item(i) for i in raw_store.history(sensor_id, start, end, limit)]
    else:
        items = []
        with db.connect().cursor() as cursor:
            # датчик є або скалярним, або камерою: порожня таблиця нічого не додає
            for template, convert in ((QUERY, to_item), (IMAGE_QUERY, to_image_item)):
                sql, args = build_query(template, sensor_id, start, end, limit)
                cursor.execute(sql, args)
                items += [convert(row) for row in cursor.fetchall()]
        items = sorted(items, key=lambda i: i["measured_at"], reverse=True)[:limit]
    log.info("sensor_id=%s source=%s повернуто=%d", sensor_id, source, len(items))
    return respond(200, items)
