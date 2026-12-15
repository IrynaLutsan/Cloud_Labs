"""Робота з MySQL. З'єднання переживає кілька викликів одного екземпляра функції."""
import os

import pymysql

# помилки, пов'язані з конкретним записом, а не з доступністю бази
RECORD_ERRORS = (pymysql.err.DataError, pymysql.err.IntegrityError,
                 pymysql.err.ProgrammingError)

# первинний ключ (sensor_id, measured_at) забезпечує ідемпотентність
# і водночас є індексом для запитів історії за датчиком і часом
MEASUREMENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    sensor_id       VARCHAR(64)  NOT NULL,
    measured_at     DATETIME(3)  NOT NULL,
    sensor_type     VARCHAR(16)  NOT NULL,
    value           DOUBLE       NOT NULL,
    unit            VARCHAR(16)  NOT NULL,
    converted_value DOUBLE       NOT NULL,
    converted_unit  VARCHAR(16)  NOT NULL,
    delta           DOUBLE       NULL,
    is_anomaly      BOOLEAN      NOT NULL,
    anomaly_reason  VARCHAR(64)  NULL,
    lat             DOUBLE       NOT NULL,
    lon             DOUBLE       NOT NULL,
    processed_at    TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (sensor_id, measured_at)
)
"""

# знімки камер мають інші поля, тому зберігаються окремо; сам файл лежить у S3
IMAGES_SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    sensor_id    VARCHAR(64)  NOT NULL,
    measured_at  DATETIME(3)  NOT NULL,
    object_key   VARCHAR(255) NOT NULL,
    content_type VARCHAR(32)  NOT NULL,
    size_bytes   INT          NOT NULL,
    lat          DOUBLE       NOT NULL,
    lon          DOUBLE       NOT NULL,
    processed_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (sensor_id, measured_at)
)
"""

COLUMNS = ("sensor_id", "measured_at", "sensor_type", "value", "unit",
           "converted_value", "converted_unit", "delta", "is_anomaly",
           "anomaly_reason", "lat", "lon")

# повторна доставка не змінює наявний рядок
INSERT = (
    f"INSERT INTO measurements ({', '.join(COLUMNS)}) "
    f"VALUES ({', '.join(f'%({c})s' for c in COLUMNS)}) "
    "ON DUPLICATE KEY UPDATE sensor_id = sensor_id"
)

INSERT_IMAGE = (
    "INSERT INTO images (sensor_id, measured_at, object_key, content_type, size_bytes, lat, lon) "
    "VALUES (%(sensor_id)s, %(measured_at)s, %(object_key)s, %(content_type)s, "
    "%(size_bytes)s, %(lat)s, %(lon)s) "
    "ON DUPLICATE KEY UPDATE sensor_id = sensor_id"
)

_connection = None


def connect():
    global _connection
    if _connection is not None:
        try:
            _connection.ping(reconnect=False)
            _connection.rollback()  # новий знімок даних для нового виклику
            return _connection
        except pymysql.err.Error:
            _connection = None

    ca = os.getenv("DB_SSL_CA")
    connection = pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        ssl_ca=ca,
        ssl_verify_cert=bool(ca),
        ssl_verify_identity=bool(ca),
        connect_timeout=5,
    )
    with connection.cursor() as cursor:
        cursor.execute(MEASUREMENTS_SCHEMA)
        cursor.execute(IMAGES_SCHEMA)
    _connection = connection
    return connection


def previous_value(cursor, sensor_id, measured_at):
    cursor.execute(
        "SELECT value FROM measurements WHERE sensor_id = %s AND measured_at < %s "
        "ORDER BY measured_at DESC LIMIT 1",
        (sensor_id, measured_at),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def insert(cursor, row) -> bool:
    """Повертає False, якщо таке вимірювання вже збережене."""
    # MySQL рахує 1 змінений рядок для вставки і 0 для незмінного дубліката
    return cursor.execute(INSERT, row) == 1


def insert_image(cursor, row) -> bool:
    """Повертає False, якщо знімок із таким часом уже збережений."""
    return cursor.execute(INSERT_IMAGE, row) == 1
