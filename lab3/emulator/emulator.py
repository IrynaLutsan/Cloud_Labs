"""Емулятор IoT-датчиків: надсилає вимірювання на приймач через HTTP POST."""
import asyncio
import logging
import signal
import ssl
import sys
from collections import Counter

import aiohttp
import truststore
from dotenv import load_dotenv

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

    # сертифікати перевіряються за системним сховищем: встановлений з python.org
    # інтерпретатор на macOS інакше може їх не знайти
    tls = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=tls),
        headers={"x-api-key": config.api_key},
        timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
    ) as session:
        reporter = asyncio.create_task(report(stats, stop))
        await asyncio.gather(
            *(run_sensor(Sensor(c), session, config.target_url, stats, stop)
              for c in config.sensors)
        )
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
