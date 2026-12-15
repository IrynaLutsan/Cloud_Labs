FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /emulator

RUN useradd -m -u 1000 appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py sensors.py camera.py emulator.py ./

USER appuser

CMD ["python", "emulator.py"]
