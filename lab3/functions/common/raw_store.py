"""Сирі вимірювання в DynamoDB: ключ розділу sensor_id, ключ сортування measured_at."""
import os
from datetime import datetime

import boto3
from boto3.dynamodb.conditions import Key

import timeutil

_table = None


def table():
    global _table
    if _table is None:
        # DYNAMODB_ENDPOINT потрібен лише для локальних перевірок
        resource = boto3.resource("dynamodb", endpoint_url=os.getenv("DYNAMODB_ENDPOINT"))
        _table = resource.Table(os.environ["RAW_TABLE"])
    return _table


def raw_item(body: dict) -> dict:
    """Запис у первинному вигляді: повідомлення без змін плюс ключі."""
    measured_at = timeutil.format_utc(timeutil.parse_utc(body["measured_at"]))
    return {
        "sensor_id": str(body["sensor_id"]),
        # ключ сортування в єдиному форматі, оригінальний час лишається в payload
        "measured_at": measured_at,
        "payload": body,
    }


def put_all(items: list) -> None:
    # той самий ключ перезаписується однаковим вмістом, тож повторна доставка безпечна
    with table().batch_writer(overwrite_by_pkeys=["sensor_id", "measured_at"]) as batch:
        for item in items:
            batch.put_item(Item=item)


def history(sensor_id: str, start: datetime | None, end: datetime | None, limit: int) -> list:
    condition = Key("sensor_id").eq(sensor_id)
    if start and end:
        condition &= Key("measured_at").between(timeutil.format_utc(start), timeutil.format_utc(end))
    elif start:
        condition &= Key("measured_at").gte(timeutil.format_utc(start))
    elif end:
        condition &= Key("measured_at").lte(timeutil.format_utc(end))

    response = table().query(
        KeyConditionExpression=condition,
        ScanIndexForward=False,  # від найновіших до найстаріших
        Limit=limit,
    )
    return response["Items"]
