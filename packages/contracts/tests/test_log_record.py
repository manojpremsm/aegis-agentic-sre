import pytest

from datetime import datetime, timezone, timedelta
from pydantic import ValidationError

from aegis_contracts import LogRecord, LogLevel


@pytest.fixture()
def valid_record_data():
    return {
        "timestamp": "2026-11-25T09:00:00Z",
        "source": "payment-logs",
        "service": "payment-service",
        "level": "ERROR",
        "message": "Database connection failed",
        "raw": "2026-11-25T09:00:00Z ERROR Database connection failed",
        "trace_id": "abc-123",
        "attributes": {
            "retry_count": 3,
            "host": "payment-worker-01"
        }
    }


def test_valid_log_record(valid_record_data):

    record = LogRecord(**valid_record_data)

    assert record.timestamp == datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )
    assert record.source == "payment-logs"
    assert record.service == "payment-service"
    assert record.level is LogLevel.ERROR
    assert record.message == "Database connection failed"
    assert record.raw == valid_record_data["raw"]
    assert record.trace_id == "abc-123"
    assert record.attributes == valid_record_data["attributes"]
    assert record.parsing_issues == []
    assert record.is_complete is True


@pytest.mark.parametrize(
    "field",
    ["source", "service", "message", "trace_id"]
)
def test_whitespace_normalization(valid_record_data, field):

    valid_record_data[field] = "  test value  "

    record = LogRecord(**valid_record_data)

    assert getattr(record, field) == "test value"


@pytest.mark.parametrize(
    "field",
    ["source", "service", "message", "trace_id"]
)
@pytest.mark.parametrize("value", ["", "   "])
def test_empty_string_rejected(valid_record_data, field, value):

    valid_record_data[field] = value

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "string_too_short"


@pytest.mark.parametrize(
    "field",
    ["source", "service", "level", "message", "raw"]
)
def test_missing_required_field(valid_record_data, field):

    valid_record_data.pop(field)

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "missing"


def test_raw_content_preserved(valid_record_data):

    raw = "    ERROR Database connection failed\n\tStack trace\n"

    valid_record_data["raw"] = raw

    record = LogRecord(**valid_record_data)

    assert record.raw == raw


def test_empty_raw_rejected(valid_record_data):

    valid_record_data["raw"] = ""

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("raw",)
    assert error["type"] == "string_too_short"


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-11-25T10:00:00+01:00",
        "2026-11-25T14:30:00+05:30",
        "2026-11-25T04:00:00-05:00"
    ]
)
def test_timestamp_normalized_to_utc(valid_record_data, timestamp):

    valid_record_data["timestamp"] = timestamp

    record = LogRecord(**valid_record_data)

    assert record.timestamp == datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )

    assert record.timestamp.tzinfo is timezone.utc
    assert record.timestamp.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "timestamp",
    [
        datetime(2026, 11, 25, 9, 0),
        "2026-11-25T09:00:00"
    ]
)
def test_naive_timestamp_rejected(valid_record_data, timestamp):

    valid_record_data["timestamp"] = timestamp

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("timestamp",)
    assert error["type"] == "timezone_aware"


def test_invalid_timestamp_rejected(valid_record_data):

    valid_record_data["timestamp"] = "invalid timestamp"

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    assert exc_info.value.errors()[0]["loc"] == ("timestamp",)


def test_missing_timestamp(valid_record_data):

    valid_record_data.pop("timestamp")

    record = LogRecord(**valid_record_data)

    assert record.timestamp is None
    assert record.parsing_issues == ["missing_timestamp"]
    assert record.is_complete is False


def test_explicit_none_timestamp(valid_record_data):

    valid_record_data["timestamp"] = None

    record = LogRecord(**valid_record_data)

    assert record.timestamp is None
    assert record.parsing_issues == ["missing_timestamp"]
    assert record.is_complete is False


def test_missing_timestamp_issue_not_duplicated(valid_record_data):

    valid_record_data["timestamp"] = None
    valid_record_data["parsing_issues"] = ["missing_timestamp"]

    record = LogRecord(**valid_record_data)

    assert record.parsing_issues == ["missing_timestamp"]
    assert record.is_complete is False


def test_existing_parsing_issues_preserved(valid_record_data):

    valid_record_data["timestamp"] = None
    valid_record_data["level"] = LogLevel.UNKNOWN
    valid_record_data["parsing_issues"] = ["unknown_log_level"]

    record = LogRecord(**valid_record_data)

    assert record.parsing_issues == [
        "unknown_log_level",
        "missing_timestamp"
    ]

    assert record.is_complete is False


@pytest.mark.parametrize("level", list(LogLevel))
def test_valid_log_levels(valid_record_data, level):

    valid_record_data["level"] = level.value

    record = LogRecord(**valid_record_data)

    assert record.level is level


@pytest.mark.parametrize("level", ["INVALID", "error", "CRITICAL", ""])
def test_invalid_log_levels(valid_record_data, level):

    valid_record_data["level"] = level

    with pytest.raises(ValidationError) as exc_info:
        LogRecord(**valid_record_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("level",)
    assert error["type"] == "enum"


@pytest.mark.parametrize(
    "issue",
    ["missing_log_level", "unknown_log_level"]
)
def test_incomplete_log_level(valid_record_data, issue):

    valid_record_data["level"] = LogLevel.UNKNOWN
    valid_record_data["parsing_issues"] = [issue]

    record = LogRecord(**valid_record_data)

    assert record.level is LogLevel.UNKNOWN
    assert record.parsing_issues == [issue]
    assert record.is_complete is False


def test_optional_trace_id(valid_record_data):

    valid_record_data.pop("trace_id")

    record = LogRecord(**valid_record_data)

    assert record.trace_id is None
    assert record.is_complete is True


def test_explicit_none_trace_id(valid_record_data):

    valid_record_data["trace_id"] = None

    record = LogRecord(**valid_record_data)

    assert record.trace_id is None
    assert record.is_complete is True


def test_default_collections(valid_record_data):

    valid_record_data.pop("attributes")

    record = LogRecord(**valid_record_data)

    assert record.attributes == {}
    assert record.parsing_issues == []


def test_independent_default_collections(valid_record_data):

    valid_record_data.pop("attributes")

    first = LogRecord(**valid_record_data)
    second = LogRecord(**valid_record_data)

    first.attributes["retry_count"] = 5
    first.parsing_issues.append("unknown_log_level")

    assert second.attributes == {}
    assert second.parsing_issues == []
    assert second.is_complete is True


def test_json_compatible_attributes(valid_record_data):

    attributes = {
        "retry_count": 3,
        "duration": 1.5,
        "host": "payment-worker-01",
        "success": False,
        "response": None,
        "tags": ["payment", "database"],
        "metadata": {
            "region": "eu-central-1",
            "attempt": 2
        }
    }

    valid_record_data["attributes"] = attributes

    record = LogRecord(**valid_record_data)

    assert record.attributes == attributes


@pytest.mark.parametrize(
    "value",
    [
        object(),
        datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
    ]
)
def test_non_json_attributes_rejected(valid_record_data, value):

    valid_record_data["attributes"] = {"invalid_value": value}

    with pytest.raises(ValidationError):
        LogRecord(**valid_record_data)


def test_log_record_serialization(valid_record_data):

    record = LogRecord(**valid_record_data)

    serialized = record.model_dump(mode="json")

    assert serialized["timestamp"] == "2026-11-25T09:00:00Z"
    assert serialized["level"] == "ERROR"
    assert serialized["raw"] == valid_record_data["raw"]
    assert serialized["is_complete"] is True
    assert serialized["parsing_issues"] == []


def test_incomplete_record_serialization(valid_record_data):

    valid_record_data["timestamp"] = None

    record = LogRecord(**valid_record_data)

    serialized = record.model_dump(mode="json")

    assert serialized["timestamp"] is None
    assert serialized["is_complete"] is False
    assert serialized["parsing_issues"] == ["missing_timestamp"]


@pytest.mark.parametrize("timestamp", ["2026-11-25T09:00:00Z", None])
@pytest.mark.parametrize("trace_id", ["abc-123", None])
def test_log_record_serialization_round_trip(
    valid_record_data,
    timestamp,
    trace_id
):

    valid_record_data["timestamp"] = timestamp
    valid_record_data["trace_id"] = trace_id

    original = LogRecord(**valid_record_data)

    serialized = original.model_dump_json()

    reconstructed = LogRecord.model_validate_json(serialized)

    assert reconstructed == original
    assert reconstructed.is_complete == original.is_complete