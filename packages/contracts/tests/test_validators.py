import pytest

from datetime import datetime, timezone, timedelta

from aegis_contracts.validators import normalize_to_utc


def test_normalize_none():

    assert normalize_to_utc(None) is None


def test_normalize_naive_datetime_rejected():

    value = datetime(2026, 11, 25, 9, 0)

    with pytest.raises(ValueError, match="Timezone missing"):
        normalize_to_utc(value)


def test_normalize_utc_datetime():

    value = datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )

    result = normalize_to_utc(value)

    assert result == value
    assert result.tzinfo is timezone.utc


@pytest.mark.parametrize("offset", [-5, 1, 5.5])
def test_normalize_non_utc_datetime(offset):

    utc_value = datetime(
        2026, 11, 25, 9, 0, tzinfo=timezone.utc
    )

    local_value = utc_value.astimezone(
        timezone(timedelta(hours=offset))
    )

    result = normalize_to_utc(local_value)

    assert result == utc_value
    assert result.tzinfo is timezone.utc