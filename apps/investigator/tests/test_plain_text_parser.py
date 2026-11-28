from datetime import datetime, timezone
import pytest
from aegis_investigator.logs.parsers.plain_text import PlainTextParser
from aegis_investigator.logs.parsers.utils import parse_level,parse_timestamp
from aegis_investigator.logs.model import RawLogEntry
from aegis_contracts.log_level import LogLevel

@pytest.mark.parametrize(
    "value, expected",
    [
        (
            "2026-11-28T09:30:00Z",
            datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc),
        ),
        (
            "2026-11-28T10:30:00+01:00",
            datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc),
        ),
        (
            "2026-11-28T04:30:00-05:00",
            datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc),
        ),
        ("2026-11-28T09:30:00", None),
        ("2026-11-28", None),
        ("invalid_timestamp", None),
        ("ERROR", None),
        ("", None),
        ("   ", None),
    ],
)
def test_parse_timestamp(value, expected):
    result = parse_timestamp(value)

    assert result == expected

    if result is not None:
        assert result.tzinfo == timezone.utc


@pytest.mark.parametrize(
    "value, expected",
    [
        ("TRACE", LogLevel.TRACE),
        ("DEBUG", LogLevel.DEBUG),
        ("INFO", LogLevel.INFO),
        ("WARNING", LogLevel.WARNING),
        ("ERROR", LogLevel.ERROR),
        ("FATAL", LogLevel.FATAL),
        ("UNKNOWN", LogLevel.UNKNOWN),

        # Aliases
        ("WARN", LogLevel.WARNING),
        ("ERR", LogLevel.ERROR),
        ("CRITICAL", LogLevel.FATAL),

        # Case normalization
        ("info", LogLevel.INFO),
        ("Error", LogLevel.ERROR),
        ("warn", LogLevel.WARNING),

        # Whitespace
        ("  ERROR  ", LogLevel.ERROR),
        ("\tINFO\n", LogLevel.INFO),

        # Missing or unrecognized values
        (None, LogLevel.UNKNOWN),
        ("", LogLevel.UNKNOWN),
        ("   ", LogLevel.UNKNOWN),
        ("INVALID", LogLevel.UNKNOWN),
        ("SEVERE", LogLevel.UNKNOWN),
    ],
)
def test_parse_level(value, expected):
    result = parse_level(value)

    assert result is expected


def test_parse_complete_log():
    raw = (
        "2026-11-28T09:30:00Z ERROR "
        "Database connection failed\r\n"
    )

    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=raw,
        metadata={"line_number": 12},
    )

    parser = PlainTextParser()
    record = parser.parse(entry)

    assert record.source == entry.source
    assert record.service == entry.service

    assert record.timestamp == datetime(
        2026, 11, 28, 9, 30, tzinfo=timezone.utc
    )

    assert record.level is LogLevel.ERROR
    assert record.message == "Database connection failed"
    assert record.raw == raw
    assert record.attributes == {"line_number": 12}
    assert record.trace_id is None
    assert record.parsing_issues == []
    assert record.is_complete is True

def test_parse_missing_timestamp():
    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw="ERROR Database connection failed\n",
    )

    record = PlainTextParser().parse(entry)

    assert record.timestamp is None
    assert record.level is LogLevel.ERROR
    assert record.message == "Database connection failed"
    assert record.parsing_issues == ["missing_timestamp"]
    assert record.is_complete is False

@pytest.mark.parametrize(
    "raw, expected_level, expected_message, expected_issues",
    [
        (
            "2026-11-28T09:30:00Z SEVERE Connection failed",
            LogLevel.UNKNOWN,
            "Connection failed",
            ["unrecognized_level"],
        ),
        (
            "Something unexpected happened",
            LogLevel.UNKNOWN,
            "Something unexpected happened",
            ["missing_level", "missing_timestamp"],
        ),
        (
            "2026-11-28T09:30:00Z WARN High memory usage",
            LogLevel.WARNING,
            "High memory usage",
            [],
        ),
        (
            "ERROR",
            LogLevel.ERROR,
            "ERROR",
            ["missing_message", "missing_timestamp"],
        ),
        (
            "2026-11-28T09:30:00Z",
            LogLevel.UNKNOWN,
            "2026-11-28T09:30:00Z",
            ["missing_level", "missing_message"],
        ),
        (
            "   \n",
            LogLevel.UNKNOWN,
            "[Empty log message]",
            ["missing_level", "missing_message", "missing_timestamp"],
        ),
        (
            "2026-11-28T09:30:00Z INFO Service   started",
            LogLevel.INFO,
            "Service   started",
            [],
        ),
    ],
)
def test_parse_log_edge_cases(
    raw,
    expected_level,
    expected_message,
    expected_issues,
):
    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=raw,
    )

    record = PlainTextParser().parse(entry)

    assert record.level is expected_level
    assert record.message == expected_message
    assert record.raw == raw
    assert set(record.parsing_issues) == set(expected_issues)
    assert record.is_complete == (not expected_issues)