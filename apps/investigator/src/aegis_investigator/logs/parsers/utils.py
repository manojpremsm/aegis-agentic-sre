from datetime import datetime
from aegis_contracts.validators import normalize_to_utc
from aegis_contracts.log_level import LogLevel


LEVEL_ALIASES = {
    "WARN": "WARNING",
    "ERR": "ERROR",
    "CRITICAL": "FATAL",
}


def parse_timestamp(value: str) -> datetime | None:
    try:
        value_dt = datetime.fromisoformat(value)
        return normalize_to_utc(value_dt)

    except ValueError:
        return None


def parse_level(value: str | None) -> LogLevel:
    if value is None:
        return LogLevel.UNKNOWN

    value_refined = value.strip().upper()
    alias = LEVEL_ALIASES.get(value_refined, value_refined)

    try:
        return LogLevel(alias)
    except ValueError:
        return LogLevel.UNKNOWN
