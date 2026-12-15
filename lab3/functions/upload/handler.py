"""POST /uploads: видає одноразове посилання для завантаження знімка прямо в S3."""
import json
import logging
import os
import re
import uuid

import blob

log = logging.getLogger()
log.setLevel(logging.INFO)

URL_TTL = int(os.getenv("URL_TTL", "300"))  # секунд
SENSOR_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate(body) -> tuple:
    if not isinstance(body, dict):
        raise ValueError("тіло має бути JSON-об'єктом")
    sensor_id = body.get("sensor_id")
    if not isinstance(sensor_id, str) or not SENSOR_ID.match(sensor_id):
        raise ValueError("sensor_id: 1-64 символи, лише літери, цифри, _ та -")
    content_type = body.get("content_type")
    if content_type not in blob.CONTENT_TYPES:
        raise ValueError(f"content_type має бути одним із {sorted(blob.CONTENT_TYPES)}")
    size = body.get("size_bytes")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= blob.MAX_SIZE:
        raise ValueError(f"size_bytes має бути цілим числом від 1 до {blob.MAX_SIZE}")
    return sensor_id, content_type, size


def respond(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def lambda_handler(event, context):
    try:
        sensor_id, content_type, size = validate(json.loads(event.get("body") or ""))
    except ValueError as error:
        return respond(400, {"error": str(error)})

    # унікальний ключ для кожного знімка: посилання не можна використати для перезапису чужого
    object_key = f"{blob.prefix(sensor_id)}{uuid.uuid4()}.{blob.CONTENT_TYPES[content_type]}"
    # тип і розмір входять у підпис: S3 відхилить файл, який відрізняється від заявленого
    url = blob.client().generate_presigned_url(
        "put_object",
        Params={"Bucket": os.environ["BUCKET"], "Key": object_key,
                "ContentType": content_type, "ContentLength": size},
        ExpiresIn=URL_TTL,
    )
    log.info("видано посилання: %s, %d байт", object_key, size)
    return respond(200, {
        "upload_url": url,
        "method": "PUT",
        "headers": {"Content-Type": content_type},
        "object_key": object_key,
        "expires_in": URL_TTL,
    })
