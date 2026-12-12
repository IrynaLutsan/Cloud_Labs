"""Три типи датчиків і генерація їхніх вимірювань."""
import random
from datetime import datetime, timezone

from config import SensorConfig

# тип -> (одиниця, мінімум, максимум, найбільший крок між сусідніми вимірюваннями)
SENSOR_PROFILES = {
    "temperature": ("°C", -20.0, 40.0, 0.3),
    "humidity": ("%", 20.0, 95.0, 0.8),
    "light": ("lux", 0.0, 2000.0, 25.0),
}


class Sensor:
    """Датчик, значення якого змінюється плавно (випадкове блукання)."""

    def __init__(self, config: SensorConfig):
        self.config = config
        self.unit, self._low, self._high, self._step = SENSOR_PROFILES[config.sensor_type]
        middle = (self._low + self._high) / 2
        spread = (self._high - self._low) / 8
        self._value = random.uniform(middle - spread, middle + spread)

    def read(self) -> dict:
        self._value += random.uniform(-self._step, self._step)
        self._value = min(max(self._value, self._low), self._high)
        now = datetime.now(timezone.utc)
        return {
            "sensor_id": self.config.sensor_id,
            "sensor_type": self.config.sensor_type,
            "value": round(self._value, 2),
            "unit": self.unit,
            "location": {"lat": self.config.lat, "lon": self.config.lon},
            "measured_at": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        }
