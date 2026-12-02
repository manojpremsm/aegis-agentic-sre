import pytest

from aegis_investigator.logs.parsers.json_parser import get_field,JsonParser
import json
from datetime import datetime, timezone

from aegis_contracts.log_level import LogLevel
from aegis_investigator.logs.model import RawLogEntry



@pytest.mark.parametrize(
    "data, aliases, expected",
    [
        ({"message": "Hello"}, ("message", "msg"), "Hello"),
        ({"msg": "Hello"}, ("message", "msg"), "Hello"),
        ({"other": "Hello"}, ("message", "msg"), None),
        ({"message": None, "msg": "Hello"}, ("message", "msg"), "Hello"),
        ({"message": "First", "msg": "Second"}, ("message", "msg"), "First"),
        ({"value": 0}, ("value",), 0),
        ({"value": False}, ("value",), False),
        ({"value": ""}, ("value",), ""),
        ({}, ("message", "msg"), None),
        ({"message": "Hello"}, (), None),
    ],
)
def test_get_field(data, aliases, expected):
    result = get_field(data, aliases)

    assert result == expected
    assert type(result) is type(expected)


def test_parse_complete_json_log():

    raw = json.dumps({
        "time": "2026-11-28T10:30:00+01:00",
        "severity": "ERR",
        "msg": "Database connection failed",
        "traceId": "abc-123",
        "duration_ms": 450,
        "host": "payment-server-01",
        "retry_count": 3,
        "http_status": 503,
    })

    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=raw,
        metadata={"line_number": 12},
    )

    record = JsonParser().parse(entry)

    assert record.timestamp == datetime(
        2026, 11, 28, 9, 30, tzinfo=timezone.utc
    )

    assert record.level is LogLevel.ERROR
    assert record.message == "Database connection failed"
    assert record.trace_id == "abc-123"

    assert record.source == entry.source
    assert record.service == entry.service
    assert record.raw == raw

    assert record.attributes == {
        "duration_ms": 450,
        "host": "payment-server-01",
        "retry_count": 3,
        "http_status": 503,
        "line_number": 12,
    }

    assert record.parsing_issues == []
    assert record.is_complete is True

@pytest.mark.parametrize(
    "data, expected_issues",
    [
        (
            {"level": "ERROR", "message": "Connection failed"},
            {"missing_timestamp"},
        ),
        (
            {"timestamp": "invalid", "level": "ERROR", "message": "Failed"},
            {"invalid_timestamp", "missing_timestamp"},
        ),
        (
            {"timestamp": 1795858200, "level": "ERROR", "message": "Failed"},
            {"invalid_timestamp", "missing_timestamp"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00", "level": "ERROR", "message": "Failed"},
            {"invalid_timestamp", "missing_timestamp"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "message": "Failed"},
            {"missing_level"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "level": "SEVERE", "message": "Failed"},
            {"unrecognized_level"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "level": 50, "message": "Failed"},
            {"invalid_level"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "level": "ERROR"},
            {"missing_message"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "level": "ERROR", "message": "   "},
            {"missing_message"},
        ),
        (
            {"timestamp": "2026-11-28T09:30:00Z", "level": "ERROR", "message": 123},
            {"invalid_message"},
        ),
        (
            {
                "timestamp": "2026-11-28T09:30:00Z",
                "level": "ERROR",
                "message": "Failed",
                "trace_id": 123,
            },
            {"invalid_trace_id"},
        ),
        (
            {},
            {"missing_timestamp", "missing_level", "missing_message"},
        ),
    ],
)
def test_parse_json_missing_and_invalid_fields(data, expected_issues):

    raw = json.dumps(data)

    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=raw,
    )

    record = JsonParser().parse(entry)

    assert set(record.parsing_issues) == expected_issues
    assert record.is_complete is False
    assert record.raw == raw
    assert record.source == entry.source
    assert record.service == entry.service

@pytest.mark.parametrize(
    "raw, expected_issue",
    [
        ('{"level": "ERROR"', "invalid_json"),
        ("Database connection failed", "invalid_json"),
        ("   \n", "invalid_json"),
        ('["ERROR", "INFO"]', "invalid_json_structure"),
        ('"ERROR"', "invalid_json_structure"),
        ("123", "invalid_json_structure"),
        ("true", "invalid_json_structure"),
        ("null", "invalid_json_structure"),
    ],
)
def test_parse_invalid_json(raw, expected_issue):

    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=raw,
        metadata={"line_number": 10},
    )

    record = JsonParser().parse(entry)

    assert record.timestamp is None
    assert record.level is LogLevel.UNKNOWN
    assert record.trace_id is None
    assert record.raw == raw
    assert record.message == (
        raw.strip() or "[Empty log message]"
    )
    assert record.attributes == {"line_number": 10}

    assert set(record.parsing_issues) == {
        expected_issue,
        "missing_timestamp",
        "missing_level",
    }

    assert record.is_complete is False

def test_parse_json_nested_attributes():

    data = {
        "timestamp": "2026-11-28T09:30:00Z",
        "level": "ERROR",
        "message": "Request failed",
        "request": {
            "method": "POST",
            "path": "/payments",
            "status": 503,
        },
        "tags": ["payment", "database"],
        "retryable": True,
        "duration_ms": 450,
    }

    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw=json.dumps(data),
    )

    record = JsonParser().parse(entry)

    assert record.attributes == {
        "request": {
            "method": "POST",
            "path": "/payments",
            "status": 503,
        },
        "tags": ["payment", "database"],
        "retryable": True,
        "duration_ms": 450,
    }

    assert record.is_complete is True