from datetime import datetime

from aegis_contracts.log_level import LogLevel
from aegis_contracts.validators import normalize_to_utc
from aegis_contracts.log_record import LogRecord
from aegis_investigator.logs.model import RawLogEntry
from aegis_investigator.logs.parsers.utils import (
    parse_timestamp,
    parse_level,
)

class PlainTextParser:

    def parse(self, entry: RawLogEntry) -> LogRecord:

        parsing_issues: list[str] = []
        timestamp = None
        level = LogLevel.UNKNOWN

        remaining = entry.raw.strip()

        # Extract timestamp
        parts = remaining.split(maxsplit=1)

        if parts:
            timestamp = parse_timestamp(parts[0])

            if timestamp is not None:
                remaining = parts[1] if len(parts) > 1 else ""

        # Extract severity
        parts = remaining.split(maxsplit=1)

        if parts:
            candidate_level = parse_level(parts[0])

            if (candidate_level is not LogLevel.UNKNOWN or parts[0].upper() == "UNKNOWN"):
                level = candidate_level
                remaining = parts[1] if len(parts) > 1 else ""

            elif timestamp is not None:
                parsing_issues.append("unrecognized_level")
                remaining = parts[1] if len(parts) > 1 else ""

            else:
                parsing_issues.append("missing_level")

        else:
            parsing_issues.append("missing_level")

        # Extract message
        message = remaining.strip()

        if not message:
            parsing_issues.append("missing_message")
            message = entry.raw.strip() or "[Empty log message]"

        return LogRecord(
            source=entry.source,
            service=entry.service,
            timestamp=timestamp,
            level=level,
            message=message,
            raw=entry.raw,
            attributes=entry.metadata.copy(),
            parsing_issues=parsing_issues,
        )