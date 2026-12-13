"""GET /sensors/{sensor_id}/history: історія вимірювань датчика, найновіші першими."""
import json
import logging
from datetime import datetime, timezone

import db

log = logging.getLogger()
log.setLevel(logging.INFO)

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000

QUERY = """
SELECT sensor_id, sensor_type, value, unit, converted_value, converted_unit,
       delta, is_anomaly, anomaly_reason, lat, lon, measured_at
FROM measurements
WHERE {where}
ORDER BY measured_at DESC
LIMIT %s
"""


def parse_time(name: str, text: str) -> datetime:
    # незакодований "+" у рядку запиту перетворюється на пробіл
    try:
        value = datetime.fromisoformat(text.replace(" ", "+"))
    except ValueError:
        raise ValueError(f"{name}: очікується час у форматі ISO 8601") from None
    if value.tzinfo is None:
        raise ValueError(f"{name}: вкажіть часовий пояс, наприклад Z")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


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

    return sensor_id, start, end, limit


def build_query(sensor_id, start, end, limit):
    conditions, args = ["sensor_id = %s"], [sensor_id]
    if start:
        conditions.append("measured_at >= %s")
        args.append(start)
    if end:
        conditions.append("measured_at <= %s")
        args.append(end)
    return QUERY.format(where=" AND ".join(conditions)), [*args, limit]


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
        "measured_at": measured_at.isoformat(timespec="milliseconds") + "Z",
    }


def respond(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def lambda_handler(event, context):
    try:
        request = parse_request(event)
    except ValueError as error:
        return respond(400, {"error": str(error)})

    sql, args = build_query(*request)
    with db.connect().cursor() as cursor:
        cursor.execute(sql, args)
        items = [to_item(row) for row in cursor.fetchall()]
    log.info("sensor_id=%s повернуто=%d", request[0], len(items))
    return respond(200, items)
