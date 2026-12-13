"""Обробка вимірювань за типом датчика (без звернень до AWS і бази)."""
import math
from datetime import datetime, timezone

# для кожного типу: очікувана одиниця, допустимий діапазон, найбільший
# природний стрибок між сусідніми вимірюваннями та перерахунок одиниць
RULES = {
    "temperature": {
        "unit": "°C",
        "range": (-40.0, 60.0),
        "max_jump": 5.0,
        "convert": ("°F", lambda c: c * 9 / 5 + 32),
    },
    "humidity": {
        "unit": "%",
        "range": (0.0, 100.0),
        "max_jump": 10.0,
        # частка від 0 до 1
        "convert": ("ratio", lambda percent: percent / 100),
    },
    "light": {
        "unit": "lux",
        "range": (0.0, 100_000.0),
        "max_jump": 500.0,
        "convert": ("fc", lambda lux: lux / 10.764),
    },
}


def parse(message: dict) -> dict:
    """Перевіряє повідомлення і приводить поля до потрібних типів."""
    rules = RULES[message["sensor_type"]]
    if message["unit"] != rules["unit"]:
        raise ValueError(
            f"для {message['sensor_type']} очікується {rules['unit']}, "
            f"отримано {message['unit']}"
        )
    value = float(message["value"])
    if not math.isfinite(value):
        raise ValueError("value не є скінченним числом")

    measured_at = datetime.fromisoformat(message["measured_at"])
    if measured_at.tzinfo is None:
        raise ValueError("measured_at має містити часовий пояс")

    return {
        "sensor_id": str(message["sensor_id"]),
        "sensor_type": message["sensor_type"],
        "value": value,
        "unit": message["unit"],
        "lat": float(message["location"]["lat"]),
        "lon": float(message["location"]["lon"]),
        # у базі час зберігається в UTC без часового поясу
        "measured_at": measured_at.astimezone(timezone.utc).replace(tzinfo=None),
    }


def process(measurement: dict, previous: float | None) -> dict:
    """Додає перерахунок одиниць, відхилення від попереднього і ознаку аномалії."""
    rules = RULES[measurement["sensor_type"]]
    value = measurement["value"]
    converted_unit, convert = rules["convert"]
    delta = None if previous is None else value - previous

    reasons = []
    low, high = rules["range"]
    if not low <= value <= high:
        reasons.append("out_of_range")
    if delta is not None and abs(delta) > rules["max_jump"]:
        reasons.append("sudden_jump")

    return {
        **measurement,
        "converted_value": round(convert(value), 4),
        "converted_unit": converted_unit,
        "delta": None if delta is None else round(delta, 4),
        "is_anomaly": bool(reasons),
        "anomaly_reason": ",".join(reasons) or None,
    }
