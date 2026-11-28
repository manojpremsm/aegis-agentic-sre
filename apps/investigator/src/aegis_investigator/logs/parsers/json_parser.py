import json

from pydantic import JsonValue

from aegis_contracts.log_level import LogLevel
from aegis_contracts.log_record import LogRecord
from aegis_investigator.logs.model import RawLogEntry
from aegis_investigator.logs.parsers.utils import (
    parse_timestamp,
    parse_level,
)


TIMESTAMP_ALIASES = ("timestamp", "time", "@timestamp")
LEVEL_FIELD_ALIASES = ("level", "severity", "log_level")
MESSAGE_ALIASES = ("message", "msg")
TRACE_ID_ALIASES = ("trace_id", "traceId")


def get_field(
    data: dict[str, JsonValue],
    aliases: tuple[str, ...],
) -> JsonValue:

    for alias in aliases:
        if alias in data and data[alias] is not None:
            return data[alias]

    return None


class JsonParser:

    def parse(self, entry: RawLogEntry) -> LogRecord:

        parsing_issues: list[str] = []

        # 1. Deserialize JSON
        try:
            data = json.loads(entry.raw)

        except json.JSONDecodeError:
            return self._fallback(entry, "invalid_json")

        if not isinstance(data, dict):
            return self._fallback(entry, "invalid_json_structure")

        # 2. Extract timestamp
        timestamp_value = get_field(data, TIMESTAMP_ALIASES)
        timestamp = None

        if timestamp_value is not None:
            if isinstance(timestamp_value, str):
                timestamp = parse_timestamp(timestamp_value)

            if timestamp is None:
                parsing_issues.append("invalid_timestamp")

        # 3. Extract severity
        level_value = get_field(data, LEVEL_FIELD_ALIASES)
        level = LogLevel.UNKNOWN

        if level_value is None:
            parsing_issues.append("missing_level")

        elif isinstance(level_value, str):
            level = parse_level(level_value)

            if (
                level is LogLevel.UNKNOWN
                and level_value.strip().upper() != "UNKNOWN"
            ):
                parsing_issues.append("unrecognized_level")

        else:
            parsing_issues.append("invalid_level")

        # 4. Extract message
        message_value = get_field(data, MESSAGE_ALIASES)

        if isinstance(message_value, str) and message_value.strip():
            message = message_value.strip()

        else:
            issue = (
                "missing_message"
                if message_value is None or isinstance(message_value, str)
                else "invalid_message"
            )

            parsing_issues.append(issue)
            message = entry.raw.strip() or "[Empty log message]"

        # 5. Extract trace ID
        trace_value = get_field(data, TRACE_ID_ALIASES)
        trace_id = None

        if trace_value is not None:
            if isinstance(trace_value, str) and trace_value.strip():
                trace_id = trace_value.strip()
            else:
                parsing_issues.append("invalid_trace_id")

        # 6. Preserve additional fields
        known_fields = (
            TIMESTAMP_ALIASES
            + LEVEL_FIELD_ALIASES
            + MESSAGE_ALIASES
            + TRACE_ID_ALIASES
        )

        attributes = {
            key: value
            for key, value in data.items()
            if key not in known_fields
        }

        # Preserve provider metadata
        attributes.update(entry.metadata)

        # 7. Construct normalized record
        return LogRecord(
            timestamp=timestamp,
            source=entry.source,
            service=entry.service,
            level=level,
            message=message,
            raw=entry.raw,
            trace_id=trace_id,
            attributes=attributes,
            parsing_issues=parsing_issues,
        )

    def _fallback(
        self,
        entry: RawLogEntry,
        issue: str,
    ) -> LogRecord:

        return LogRecord(
            timestamp=None,
            source=entry.source,
            service=entry.service,
            level=LogLevel.UNKNOWN,
            message=entry.raw.strip() or "[Empty log message]",
            raw=entry.raw,
            attributes=entry.metadata.copy(),
            parsing_issues=[issue, "missing_level"],
        )