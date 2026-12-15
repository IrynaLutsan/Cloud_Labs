"""Диспетчер: розбирає пакет повідомлень із SQS і зберігає оброблені вимірювання."""
import json
import logging
from decimal import Decimal

import blob
import db
import raw_store
from processing import parse, parse_image, process

log = logging.getLogger()
log.setLevel(logging.INFO)

# помилки конкретного запису (а не доступності бази чи S3)
RECORD_ERRORS = db.RECORD_ERRORS + (ValueError,)


def lambda_handler(event, context):
    failures = []
    parsed = []
    raw_items = []

    for record in event["Records"]:
        message_id = record["messageId"]
        try:
            # DynamoDB не приймає float, тому дробові числа читаємо як Decimal
            body = json.loads(record["body"], parse_float=Decimal)
            if not isinstance(body, dict):
                raise ValueError("повідомлення має бути JSON-об'єктом")
        except ValueError as error:
            log.error("повідомлення %s відхилено: %r", message_id, error)
            failures.append(message_id)
            continue

        # сирі дані зберігаються навіть тоді, коли обробка їх відхилить
        try:
            raw_items.append(raw_store.raw_item(body))
        except (KeyError, ValueError, TypeError, ArithmeticError) as error:
            log.warning("повідомлення %s без сирого запису: %r", message_id, error)

        try:
            parser = parse_image if body.get("sensor_type") == "camera" else parse
            parsed.append((message_id, parser(body)))
        except (ValueError, KeyError, TypeError) as error:
            log.error("повідомлення %s відхилено: %r", message_id, error)
            failures.append(message_id)

    # помилка DynamoDB не перехоплюється: тоді повториться весь пакет
    if raw_items:
        raw_store.put_all(raw_items)

    # черга не гарантує порядок, а відхилення рахується від попереднього вимірювання
    parsed.sort(key=lambda item: item[1]["measured_at"])

    saved = duplicates = 0
    # помилка з'єднання з базою не перехоплюється: тоді повториться весь пакет
    connection = db.connect()
    previous = {}
    with connection.cursor() as cursor:
        for message_id, measurement in parsed:
            sensor_id = measurement["sensor_id"]
            try:
                if measurement["sensor_type"] == "camera":
                    # у базу потрапляє лише ключ знімка, який справді є в сховищі
                    measurement["size_bytes"] = blob.verify(sensor_id, measurement["object_key"])
                    inserted = db.insert_image(cursor, measurement)
                else:
                    if sensor_id not in previous:
                        previous[sensor_id] = db.previous_value(
                            cursor, sensor_id, measurement["measured_at"]
                        )
                    row = process(measurement, previous[sensor_id])
                    inserted = db.insert(cursor, row)
                    previous[sensor_id] = row["value"]
                if inserted:
                    saved += 1
                else:
                    duplicates += 1
            except RECORD_ERRORS as error:
                log.error("повідомлення %s не збережено: %r", message_id, error)
                failures.append(message_id)
    connection.commit()

    log.info("отримано=%d збережено=%d дублікатів=%d помилок=%d сирих=%d",
             len(event["Records"]), saved, duplicates, len(failures), len(raw_items))
    # SQS поверне в чергу лише перелічені повідомлення, решту видалить
    return {"batchItemFailures": [{"itemIdentifier": i} for i in failures]}
