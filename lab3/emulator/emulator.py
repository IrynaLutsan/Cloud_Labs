"""Емулятор IoT-датчиків: надсилає вимірювання на приймач через HTTP POST."""
import asyncio
import logging
import signal
import json
import ssl
import sys
from collections import Counter
from datetime import datetime, timezone

import aiohttp
import truststore
from dotenv import load_dotenv

from camera import CONTENT_TYPE, Camera
from config import Config, ConfigError, load_config
from sensors import Sensor

LOG_EVERY_SECONDS = 5
REQUEST_TIMEOUT_SECONDS = 5
MAX_IN_FLIGHT_PER_SENSOR = 20

log = logging.getLogger("emulator")


class Stats:
    def __init__(self):
        self.sent = Counter()
        self.errors = Counter()
        self.last_error = None

    def summary(self) -> str:
        per_sensor = ", ".join(
            f"{sensor_id}: {self.sent[sensor_id]}/{self.errors[sensor_id]}"
            for sensor_id in sorted(self.sent.keys() | self.errors.keys())
        )
        text = f"надіслано={self.sent.total()} помилок={self.errors.total()}"
        return f"{text} ({per_sensor})" if per_sensor else text


async def send(session, url: str, message: dict, stats: Stats) -> None:
    sensor_id = message["sensor_id"]
    try:
        async with session.post(url, json=message) as response:
            body = await response.text()
            if 200 <= response.status < 300:
                stats.sent[sensor_id] += 1
                return
            stats.last_error = f"HTTP {response.status}: {body[:200]}"
    except (aiohttp.ClientError, asyncio.TimeoutError) as error:
        stats.last_error = f"{type(error).__name__}: {error}"
    stats.errors[sensor_id] += 1


async def run_sensor(sensor: Sensor, session, url: str, stats: Stats, stop: asyncio.Event):
    """Надсилає вимірювання зі своїм інтервалом, не чекаючи на попередню відповідь."""
    loop = asyncio.get_running_loop()
    interval = sensor.config.interval_ms / 1000
    pending = set()
    next_tick = loop.time()

    while not stop.is_set():
        if len(pending) >= MAX_IN_FLIGHT_PER_SENSOR:
            await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        task = asyncio.create_task(send(session, url, sensor.read(), stats))
        pending.add(task)
        task.add_done_callback(pending.discard)

        next_tick = max(next_tick + interval, loop.time())
        await asyncio.sleep(next_tick - loop.time())

    if pending:
        await asyncio.wait(pending)


async def send_snapshot(session, upload_session, config: Config, camera: Camera, stats: Stats):
    """Три кроки: отримати посилання, завантажити файл у S3, надіслати повідомлення в чергу."""
    sensor_id = camera.config.sensor_id
    measured_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    try:
        image = camera.snapshot()

        # 1. посилання на завантаження видає функція; розмір і тип входять у підпис
        request = {"sensor_id": sensor_id, "content_type": CONTENT_TYPE, "size_bytes": len(image)}
        async with session.post(config.upload_url, json=request) as response:
            body = await response.text()
            if response.status != 200:
                raise RuntimeError(f"посилання: HTTP {response.status}: {body[:200]}")
            grant = json.loads(body)

        # 2. файл іде прямо в S3 (без ключа API); черга й база його не бачать
        async with upload_session.put(grant["upload_url"], data=image,
                                      headers=grant["headers"]) as response:
            if response.status != 200:
                raise RuntimeError(f"S3: HTTP {response.status}: {(await response.text())[:200]}")
    except (aiohttp.ClientError, asyncio.TimeoutError, RuntimeError, ValueError) as error:
        stats.last_error = f"{type(error).__name__}: {error}"
        stats.errors[sensor_id] += 1
        return

    # 3. лише після успішного завантаження в чергу йде повідомлення з ключем об'єкта
    message = {
        "sensor_id": sensor_id,
        "sensor_type": "camera",
        "object_key": grant["object_key"],
        "content_type": CONTENT_TYPE,
        "location": {"lat": camera.config.lat, "lon": camera.config.lon},
        "measured_at": measured_at,
    }
    await send(session, config.target_url, message, stats)


async def run_camera(camera: Camera, session, upload_session, config: Config,
                     stats: Stats, stop: asyncio.Event):
    while not stop.is_set():
        await send_snapshot(session, upload_session, config, camera, stats)
        try:
            await asyncio.wait_for(stop.wait(), camera.config.interval_s)
        except asyncio.TimeoutError:
            pass


async def report(stats: Stats, stop: asyncio.Event):
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), LOG_EVERY_SECONDS)
        except asyncio.TimeoutError:
            log.info(stats.summary())
            if stats.last_error:
                log.warning("остання помилка: %s", stats.last_error)
                stats.last_error = None


async def run(config: Config) -> Stats:
    stats = Stats()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except NotImplementedError:  # Windows
            pass
    loop.call_later(config.duration_seconds, stop.set)

    for sensor in config.sensors:
        log.info("датчик %s (%s): кожні %d мс",
                 sensor.sensor_id, sensor.sensor_type, sensor.interval_ms)
    if config.camera:
        log.info("камера %s: знімок кожні %d с", config.camera.sensor_id, config.camera.interval_s)

    # сертифікати перевіряються за системним сховищем: встановлений з python.org
    # інтерпретатор на macOS інакше може їх не знайти
    tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=tls),
        headers={"x-api-key": config.api_key},
        timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
    ) as session:
        # завантаження в S3 іде окремою сесією: ключ API не передається за межі шлюзу
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=tls),
            timeout=aiohttp.ClientTimeout(total=30),
        ) as upload_session:
            reporter = asyncio.create_task(report(stats, stop))
            tasks = [run_sensor(Sensor(c), session, config.target_url, stats, stop)
                     for c in config.sensors]
            if config.camera:
                tasks.append(run_camera(Camera(config.camera), session, upload_session,
                                        config, stats, stop))
            await asyncio.gather(*tasks)
            await reporter

    return stats


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    try:
        config = load_config()
    except ConfigError as error:
        log.error("помилка конфігурації: %s", error)
        return 2

    stats = asyncio.run(run(config))
    log.info("ПІДСУМОК: %s", stats.summary())
    if stats.last_error:
        log.warning("остання помилка: %s", stats.last_error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
