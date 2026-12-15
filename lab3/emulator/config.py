"""Читання та перевірка налаштувань емулятора зі змінних середовища."""
import os
from dataclasses import dataclass

MIN_INTERVAL_MS = 20
MAX_INTERVAL_MS = 100
MIN_CAMERA_INTERVAL_S = 10
MAX_CAMERA_INTERVAL_S = 30


class ConfigError(ValueError):
    """Некоректне або відсутнє налаштування."""


@dataclass(frozen=True)
class SensorConfig:
    sensor_id: str
    sensor_type: str
    interval_ms: int
    lat: float
    lon: float


@dataclass(frozen=True)
class CameraConfig:
    sensor_id: str
    interval_s: int
    lat: float
    lon: float


@dataclass(frozen=True)
class Config:
    target_url: str
    api_key: str
    duration_seconds: float
    sensors: tuple[SensorConfig, ...]
    # камера вмикається, лише якщо задано адресу отримання посилань для завантаження
    upload_url: str | None = None
    camera: CameraConfig | None = None


# тип датчика -> (префікс змінних, ідентифікатор, інтервал, широта, довгота)
_DEFAULT_SENSORS = {
    "temperature": ("TEMPERATURE", "temp-001", 50, 49.8397, 24.0297),
    "humidity": ("HUMIDITY", "hum-001", 70, 49.8353, 24.0143),
    "light": ("LIGHT", "light-001", 100, 49.8420, 24.0316),
}


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"не задано обов'язкову змінну {name}")
    return value


def _number(name: str, default, cast, low, high):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ConfigError(f"{name}={raw!r} не є числом") from None
    if not low <= value <= high:
        raise ConfigError(f"{name}={raw} поза межами {low}..{high}")
    return value


def load_config() -> Config:
    sensors = []
    for sensor_type, (prefix, sensor_id, interval, lat, lon) in _DEFAULT_SENSORS.items():
        sensors.append(
            SensorConfig(
                sensor_id=os.getenv(f"{prefix}_SENSOR_ID", "").strip() or sensor_id,
                sensor_type=sensor_type,
                interval_ms=_number(
                    f"{prefix}_INTERVAL_MS", interval, int, MIN_INTERVAL_MS, MAX_INTERVAL_MS
                ),
                lat=_number(f"{prefix}_LAT", lat, float, -90, 90),
                lon=_number(f"{prefix}_LON", lon, float, -180, 180),
            )
        )

    target_url = _required("TARGET_URL")
    if not target_url.startswith(("http://", "https://")):
        raise ConfigError("TARGET_URL має починатися з http:// або https://")

    upload_url = os.getenv("UPLOAD_URL", "").strip() or None
    camera = None
    if upload_url:
        if not upload_url.startswith(("http://", "https://")):
            raise ConfigError("UPLOAD_URL має починатися з http:// або https://")
        camera = CameraConfig(
            sensor_id=os.getenv("CAMERA_SENSOR_ID", "").strip() or "cam-001",
            interval_s=_number("CAMERA_INTERVAL_S", 15, int,
                               MIN_CAMERA_INTERVAL_S, MAX_CAMERA_INTERVAL_S),
            lat=_number("CAMERA_LAT", 49.8380, float, -90, 90),
            lon=_number("CAMERA_LON", 24.0250, float, -180, 180),
        )

    return Config(
        target_url=target_url,
        api_key=_required("API_KEY"),
        # верхня межа 600 с: за завданням емулятор працює не довше 10 хвилин
        duration_seconds=_number("DURATION_SECONDS", 300, float, 1, 600),
        sensors=tuple(sensors),
        upload_url=upload_url,
        camera=camera,
    )
