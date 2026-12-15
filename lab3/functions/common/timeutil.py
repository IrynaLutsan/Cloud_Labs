"""Робота з часом вимірювань."""
from datetime import datetime, timezone


class NoTimezone(ValueError):
    """У часі не вказано часовий пояс."""


def parse_utc(text: str) -> datetime:
    """ISO 8601 з часовим поясом -> UTC без часового поясу."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise NoTimezone("час має містити часовий пояс")
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def format_utc(moment: datetime) -> str:
    """Єдиний рядковий формат, у якому час сортується так само, як у хронології."""
    return moment.isoformat(timespec="milliseconds") + "Z"
