import pytest
from datetime import datetime, timezone, timedelta
from pydantic import ValidationError

from aegis_contracts import LogQuery, LogLevel


@pytest.fixture()
def valid_query_data():
    return {
        "source": "log files",
        "service": "payment",
        "start_time": "2026-11-25T09:00:00Z",
        "end_time": "2026-11-25T09:10:00Z",
        "level": "ERROR",
        "search_text": "payment failure",
        "limit": 2000
    }


def test_valid_query(valid_query_data):

    query = LogQuery(**valid_query_data)

    assert query.source == "log files"
    assert query.service == "payment"
    assert query.level is LogLevel.ERROR
    assert query.search_text == "payment failure"
    assert query.limit == 2000

    assert query.start_time == datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )

    assert query.end_time == datetime(
        2026, 11, 25, 9, 10, tzinfo=timezone.utc
    )


def test_whitespace_normalization(valid_query_data):

    valid_query_data["source"] = "  log files  "
    valid_query_data["service"] = "  payment  "
    valid_query_data["search_text"] = "  payment failure  "

    query = LogQuery(**valid_query_data)

    assert query.source == "log files"
    assert query.service == "payment"
    assert query.search_text == "payment failure"


@pytest.mark.parametrize("field", ["source", "service"])
@pytest.mark.parametrize("value", ["", "   "])
def test_empty_required_field(valid_query_data, field, value):

    valid_query_data[field] = value

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "string_too_short"


@pytest.mark.parametrize("field", ["source", "service"])
def test_missing_required_field(valid_query_data, field):

    valid_query_data.pop(field)

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "missing"


@pytest.mark.parametrize("field", ["start_time", "end_time"])
@pytest.mark.parametrize(
    "value",
    [
        datetime(2026, 11, 25, 9, 0),
        "2026-11-25T09:00:00"
    ]
)
def test_naive_datetime_rejected(valid_query_data, field, value):

    valid_query_data[field] = value

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "timezone_aware"


def test_timestamps_normalized_to_utc(valid_query_data):

    valid_query_data["start_time"] = "2026-11-25T10:00:00+01:00"
    valid_query_data["end_time"] = "2026-11-25T14:40:00+05:30"

    query = LogQuery(**valid_query_data)

    assert query.start_time == datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )

    assert query.end_time == datetime(
        2026, 11, 25, 9, 10, tzinfo=timezone.utc
    )

    assert query.start_time.tzinfo is timezone.utc
    assert query.end_time.tzinfo is timezone.utc

    assert query.start_time.utcoffset() == timedelta(0)
    assert query.end_time.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "start_time, end_time",
    [
        # Reversed time window
        (
            "2026-11-25T09:10:00Z",
            "2026-11-25T09:00:00Z"
        ),

        # Equal timestamps
        (
            "2026-11-25T09:00:00Z",
            "2026-11-25T09:00:00Z"
        ),

        # Equal timestamps in different timezones
        (
            "2026-11-25T10:00:00+01:00",
            "2026-11-25T09:00:00Z"
        ),

        # Reversed timestamps in different timezones
        (
            "2026-11-25T10:30:00+01:00",
            "2026-11-25T09:10:00Z"
        )
    ]
)
def test_invalid_time_window(valid_query_data, start_time, end_time):

    valid_query_data["start_time"] = start_time
    valid_query_data["end_time"] = end_time

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ()
    assert error["type"] == "value_error"
    print(repr(error["msg"]))
    assert "start time should be before end time" in error["msg"]


@pytest.mark.parametrize("field", ["start_time", "end_time"])
def test_invalid_datetime_format(valid_query_data, field):

    valid_query_data[field] = "invalid timestamp"

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    assert exc_info.value.errors()[0]["loc"] == (field,)


@pytest.mark.parametrize("level", list(LogLevel))
def test_valid_log_levels(valid_query_data, level):

    valid_query_data["level"] = level.value

    query = LogQuery(**valid_query_data)

    assert query.level is level


@pytest.mark.parametrize(
    "level",
    ["INVALID", "error", "", "CRITICAL"]
)
def test_invalid_log_level(valid_query_data, level):

    valid_query_data["level"] = level

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("level",)
    assert error["type"] == "enum"


def test_default_values(valid_query_data):

    valid_query_data.pop("level")
    valid_query_data.pop("search_text")
    valid_query_data.pop("limit")

    query = LogQuery(**valid_query_data)

    assert query.level is None
    assert query.search_text is None
    assert query.limit == 1000


def test_explicit_none_values(valid_query_data):

    valid_query_data["level"] = None
    valid_query_data["search_text"] = None

    query = LogQuery(**valid_query_data)

    assert query.level is None
    assert query.search_text is None


@pytest.mark.parametrize("limit", [1, 1000, 10000])
def test_valid_limit(valid_query_data, limit):

    valid_query_data["limit"] = limit

    query = LogQuery(**valid_query_data)

    assert query.limit == limit


@pytest.mark.parametrize(
    "limit, expected_error",
    [
        (0, "greater_than_equal"),
        (-1, "greater_than_equal"),
        (10001, "less_than_equal"),
        (10000000, "less_than_equal")
    ]
)
def test_invalid_limit(valid_query_data, limit, expected_error):

    valid_query_data["limit"] = limit

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("limit",)
    assert error["type"] == expected_error


@pytest.mark.parametrize(
    "limit",
    ["1000", 1000.0, True, False, None]
)
def test_limit_strict_integer_validation(valid_query_data, limit):

    valid_query_data["limit"] = limit

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("limit",)
    assert error["type"] == "int_type"


@pytest.mark.parametrize("search_text", ["", "   "])
def test_empty_search_text_rejected(valid_query_data, search_text):

    valid_query_data["search_text"] = search_text

    with pytest.raises(ValidationError) as exc_info:
        LogQuery(**valid_query_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("search_text",)
    assert error["type"] == "string_too_short"


def test_log_query_serialization(valid_query_data):

    query = LogQuery(**valid_query_data)

    serialized = query.model_dump(mode="json")

    assert serialized["source"] == "log files"
    assert serialized["service"] == "payment"
    assert serialized["level"] == "ERROR"
    assert serialized["start_time"] == "2026-11-25T09:00:00Z"
    assert serialized["end_time"] == "2026-11-25T09:10:00Z"
    assert serialized["search_text"] == "payment failure"
    assert serialized["limit"] == 2000


def test_log_query_serialization_round_trip(valid_query_data):

    original_query = LogQuery(**valid_query_data)

    serialized = original_query.model_dump_json()

    reconstructed_query = LogQuery.model_validate_json(serialized)

    assert reconstructed_query == original_query