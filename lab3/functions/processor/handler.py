"""Диспетчер: розбирає пакет повідомлень із SQS і зберігає оброблені вимірювання."""
import json
import logging
from decimal import Decimal

import db
import raw_store
from processing import parse, process

log = logging.getLogger()
log.setLevel(logging.INFO)


def lambda_handler(event, context):
    failures = []
    parsed = []
    raw_items = []

    for record in event["Records"]:
        try:
            # DynamoDB не приймає float, тому дробові числа читаємо як Decimal
            body = json.loads(record["body"], parse_float=Decimal)
        except ValueError as error:
            log.error("повідомлення %s відхилено: %r", record["messageId"], error)
            failures.append(record["messageId"])
            continue

        # сирі дані зберігаються навіть тоді, коли обробка їх відхилить
        try:
            raw_items.append(raw_store.raw_item(body))
        except (KeyError, ValueError, TypeError, ArithmeticError) as error:
            log.warning("повідомлення %s без сирого запису: %r", record["messageId"], error)

        try:
            parsed.append((record["messageId"], parse(body)))
        except (ValueError, KeyError, TypeError) as error:
            log.error("повідомлення %s відхилено: %r", record["messageId"], error)
            failures.append(record["messageId"])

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
                if sensor_id not in previous:
                    previous[sensor_id] = db.previous_value(
                        cursor, sensor_id, measurement["measured_at"]
                    )
                row = process(measurement, previous[sensor_id])
                if db.insert(cursor, row):
                    saved += 1
                else:
                    duplicates += 1
                previous[sensor_id] = row["value"]
            except db.RECORD_ERRORS as error:
                log.error("повідомлення %s не збережено: %r", message_id, error)
                failures.append(message_id)
    connection.commit()

    log.info("отримано=%d збережено=%d дублікатів=%d помилок=%d сирих=%d",
             len(event["Records"]), saved, duplicates, len(failures), len(raw_items))
    # SQS поверне в чергу лише перелічені повідомлення, решту видалить
    return {"batchItemFailures": [{"itemIdentifier": i} for i in failures]}
