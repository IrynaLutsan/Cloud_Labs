"""Знімки камер в об'єктному сховищі S3."""
import os

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

MAX_SIZE = 1024 * 1024  # 1 МБ
CONTENT_TYPES = {"image/jpeg": "jpg", "image/png": "png"}

_client = None


def client():
    global _client
    if _client is None:
        # підпис версії 4 та регіон потрібні, щоб посилання працювало без перенаправлень
        _client = boto3.client("s3", region_name=os.environ["AWS_REGION"],
                               config=Config(signature_version="s3v4"))
    return _client


def prefix(sensor_id: str) -> str:
    return f"images/{sensor_id}/"


def read_url(object_key: str, ttl: int) -> str:
    """Тимчасове посилання для читання. Створюється локально, без звернення до S3."""
    return client().generate_presigned_url(
        "get_object", Params={"Bucket": os.environ["BUCKET"], "Key": object_key}, ExpiresIn=ttl
    )


def verify(sensor_id: str, object_key: str) -> int:
    """Перевіряє, що знімок датчика справді завантажено. Повертає його розмір у байтах."""
    if not object_key.startswith(prefix(sensor_id)):
        raise ValueError("object_key не належить цьому датчику")
    try:
        head = client().head_object(Bucket=os.environ["BUCKET"], Key=object_key)
    except ClientError as error:
        if error.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            raise ValueError(f"об'єкт {object_key} не знайдено в сховищі") from None
        raise  # інші помилки S3 (доступ, збій сервісу) не є проблемою самого повідомлення
    if head["ContentLength"] > MAX_SIZE:
        raise ValueError("знімок більший за 1 МБ")
    return head["ContentLength"]
