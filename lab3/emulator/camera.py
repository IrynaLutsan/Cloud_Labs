"""Камера: створює знімки у форматі PNG (лише стандартна бібліотека)."""
import random
import struct
import zlib

from config import CameraConfig

CONTENT_TYPE = "image/png"
WIDTH, HEIGHT = 320, 240
MAX_SIZE = 1024 * 1024  # 1 МБ


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def make_png(seed: int) -> bytes:
    """Градієнт, що зсувається між знімками, з кількома випадковими прямокутниками."""
    rng = random.Random(seed)
    pixels = [[(0, 0, 0)] * WIDTH for _ in range(HEIGHT)]
    for y in range(HEIGHT):
        for x in range(WIDTH):
            pixels[y][x] = ((x + seed * 7) % 256, (y * 255 // HEIGHT + seed * 3) % 256, 128)
    for _ in range(6):
        x0, y0 = rng.randrange(WIDTH - 40), rng.randrange(HEIGHT - 40)
        color = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        for y in range(y0, y0 + rng.randrange(10, 40)):
            for x in range(x0, x0 + rng.randrange(10, 40)):
                pixels[y][x] = color

    raw = b"".join(b"\x00" + bytes(c for px in row for c in px) for row in pixels)
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)  # 8 біт, RGB
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b""))


class Camera:
    def __init__(self, config: CameraConfig):
        self.config = config
        self._shots = 0

    def snapshot(self) -> bytes:
        self._shots += 1
        image = make_png(self._shots)
        if len(image) > MAX_SIZE:
            raise RuntimeError("знімок перевищує 1 МБ")
        return image
