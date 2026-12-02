from datetime import datetime, timezone


def normalize_to_utc(
    value: datetime | None
) -> datetime | None:

    if value is None:
        return None

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone missing from timestamp")

    return value.astimezone(timezone.utc)