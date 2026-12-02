import pytest

from dataclasses import FrozenInstanceError

from aegis_investigator.logs.model import RawLogEntry


def test_create_raw_log_entry():
    entry = RawLogEntry(
        source="local-payments",
        service="payment-service",
        raw="ERROR Connection timeout",
    )

    assert entry.source == "local-payments"
    assert entry.service == "payment-service"
    assert entry.raw == "ERROR Connection timeout"
    assert entry.metadata == {}


def test_create_raw_log_entry_with_metadata():
    metadata = {
        "event_id": "evt-123",
        "log_stream": "payment-service-01",
        "timestamp": 1795689000000,
    }

    entry = RawLogEntry(
        source="production-payments",
        service="payment-service",
        raw="ERROR Connection timeout",
        metadata=metadata,
    )

    assert entry.metadata == metadata


def test_preserves_raw_content():
    raw = "  ERROR Connection timeout  \n"

    entry = RawLogEntry(
        source="local",
        service="payments",
        raw=raw,
    )

    assert entry.raw == raw


def test_metadata_defaults_are_independent():
    entry1 = RawLogEntry("local", "payments", "Error 1")
    entry2 = RawLogEntry("local", "payments", "Error 2")

    entry1.metadata["event_id"] = "evt-123"

    assert entry2.metadata == {}
    assert entry1.metadata is not entry2.metadata


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("source", "another-source"),
        ("service", "another-service"),
        ("raw", "another-message"),
        ("metadata", {"event_id": "evt-999"}),
    ],
)
def test_fields_cannot_be_reassigned(attribute, value):
    entry = RawLogEntry("local", "payments", "Error")

    with pytest.raises(FrozenInstanceError):
        setattr(entry, attribute, value)


def test_metadata_is_shallowly_mutable():
    entry = RawLogEntry("local", "payments", "Error")

    entry.metadata["event_id"] = "evt-123"

    assert entry.metadata["event_id"] == "evt-123"


def test_instance_uses_slots():
    entry = RawLogEntry("local", "payments", "Error")

    assert not hasattr(entry, "__dict__")