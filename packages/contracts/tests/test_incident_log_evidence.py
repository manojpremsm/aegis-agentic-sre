from datetime import datetime, timezone
from uuid import UUID,uuid4

import pytest
from pydantic import ValidationError

from aegis_contracts import (
    IncidentLogEvidence,
    LogQuery,
    LogRecord,
    LogLevel,
    RetrivalStatus

)


@pytest.fixture
def log_query():
    return LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
        limit=10,
    )


@pytest.fixture
def verified_record():
    return LogRecord(
        timestamp="2026-11-25T09:15:00Z",
        source="payment-logs",
        service="payment-service",
        level=LogLevel.ERROR,
        message="Database connection failed",
        raw="2026-11-25T09:15:00Z ERROR Database connection failed",
    )


@pytest.fixture
def unverified_record():
    return LogRecord(
        timestamp=None,
        source="payment-logs",
        service="payment-service",
        level=LogLevel.ERROR,
        message="Database connection failed",
        raw="ERROR Database connection failed",
    )


@pytest.fixture
def valid_evidence_data(
    log_query,
    verified_record,
    unverified_record,
):
    return {
        "incident_id": UUID(
            "550e8400-e29b-41d4-a716-446655440000"
        ),
        "query": log_query,
        "verified_records": [verified_record],
        "unverified_records": [unverified_record],
        "retrieved_at": "2026-11-25T09:35:00Z",
        "total_available_count": 2,
        "is_truncated": False,
    }

def test_valid_incident_log_evidence(valid_evidence_data):

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.incident_id == valid_evidence_data["incident_id"]
    assert evidence.query == valid_evidence_data["query"]
    assert evidence.verified_count == 1
    assert evidence.unverified_count == 1
    assert evidence.returned_count == 2
    assert evidence.total_available_count == 2
    assert evidence.is_truncated is False


def test_empty_evidence(valid_evidence_data):

    valid_evidence_data["verified_records"] = []
    valid_evidence_data["unverified_records"] = []
    valid_evidence_data["total_available_count"] = 0

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.verified_count == 0
    assert evidence.unverified_count == 0
    assert evidence.returned_count == 0
    assert evidence.is_truncated is False


@pytest.mark.parametrize(
    "field",
    [
        "incident_id",
        "query",
        "verified_records",
        "unverified_records",
        "retrieved_at",
    ],
)
def test_missing_required_field(valid_evidence_data, field):

    valid_evidence_data.pop(field)

    with pytest.raises(ValidationError) as exc_info:
        IncidentLogEvidence(**valid_evidence_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == (field,)
    assert error["type"] == "missing"


def test_invalid_incident_id(valid_evidence_data):

    valid_evidence_data["incident_id"] = "invalid-uuid"

    with pytest.raises(ValidationError) as exc_info:
        IncidentLogEvidence(**valid_evidence_data)

    assert exc_info.value.errors()[0]["loc"] == ("incident_id",)


def test_optional_metadata_defaults(valid_evidence_data):

    valid_evidence_data.pop("total_available_count")
    valid_evidence_data.pop("is_truncated")

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.total_available_count is None
    assert evidence.is_truncated is None

def test_returned_count_exceeds_query_limit(
    valid_evidence_data,
    log_query,
):

    valid_evidence_data["query"] = log_query.model_copy(
        update={"limit": 1}
    )

    with pytest.raises(
        ValidationError,
        match="Returned record count exceeds query limit",
    ):
        IncidentLogEvidence(**valid_evidence_data)


def test_returned_count_equals_query_limit(
    valid_evidence_data,
    log_query,
):

    valid_evidence_data["query"] = log_query.model_copy(
        update={"limit": 2}
    )

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.returned_count == evidence.query.limit


def test_returned_count_below_query_limit(valid_evidence_data):

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.returned_count < evidence.query.limit

def test_verified_record_without_timestamp_rejected(
    valid_evidence_data,
    unverified_record,
):

    valid_evidence_data["verified_records"] = [unverified_record]

    with pytest.raises(
        ValidationError,
        match="Verified records must have a timestamp",
    ):
        IncidentLogEvidence(**valid_evidence_data)


def test_unverified_record_with_timestamp_rejected(
    valid_evidence_data,
    verified_record,
):

    valid_evidence_data["unverified_records"] = [verified_record]

    with pytest.raises(
        ValidationError,
        match="Unverified records must not have a timestamp",
    ):
        IncidentLogEvidence(**valid_evidence_data)


def test_incomplete_record_can_be_temporally_verified(
    valid_evidence_data,
    verified_record,
):

    record = verified_record.model_copy(
        update={
            "level": LogLevel.UNKNOWN,
            "parsing_issues": ["unknown_log_level"],
        }
    )

    valid_evidence_data["verified_records"] = [record]

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.verified_count == 1
    assert evidence.verified_records[0].is_complete is False


def test_only_verified_records(valid_evidence_data):

    valid_evidence_data["unverified_records"] = []
    valid_evidence_data["total_available_count"] = 1

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.verified_count == 1
    assert evidence.unverified_count == 0
    assert evidence.returned_count == 1


def test_only_unverified_records(valid_evidence_data):

    valid_evidence_data["verified_records"] = []
    valid_evidence_data["total_available_count"] = 1

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.verified_count == 0
    assert evidence.unverified_count == 1
    assert evidence.returned_count == 1

@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-11-25T09:00:00Z",
        "2026-11-25T09:15:00Z",
        "2026-11-25T09:29:59.999999Z",
        "2026-11-25T10:15:00+01:00",
    ],
)
def test_verified_record_inside_time_window(
    valid_evidence_data,
    verified_record,
    timestamp,
):

    record_data = verified_record.model_dump()
    record_data["timestamp"] = timestamp

    record = LogRecord.model_validate(record_data)

    valid_evidence_data["verified_records"] = [record]

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.verified_count == 1


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-11-25T08:59:59Z",
        "2026-11-25T09:30:00Z",
        "2026-11-25T09:31:00Z",
        "2026-11-25T10:30:00+01:00",
    ],
)
def test_verified_record_outside_time_window(
    valid_evidence_data,
    verified_record,
    timestamp,
):

    record_data = verified_record.model_dump()
    record_data["timestamp"] = timestamp

    record = LogRecord.model_validate(record_data)

    valid_evidence_data["verified_records"] = [record]

    with pytest.raises(
        ValidationError,
        match=(
            "Verified record timestamp is outside "
            "the requested time window"
        ),
    ):
        IncidentLogEvidence(**valid_evidence_data)

@pytest.mark.parametrize(
    "category",
    ["verified_records", "unverified_records"],
)
@pytest.mark.parametrize(
    "field,value,error_message",
    [
        (
            "source",
            "inventory-logs",
            "Record source does not match query source",
        ),
        (
            "service",
            "inventory-service",
            "Record service does not match query service",
        ),
    ],
)
def test_record_origin_mismatch(
    valid_evidence_data,
    category,
    field,
    value,
    error_message,
):

    record = valid_evidence_data[category][0]

    invalid_record = record.model_copy(
        update={field: value}
    )

    valid_evidence_data[category] = [invalid_record]

    with pytest.raises(
        ValidationError,
        match=error_message,
    ):
        IncidentLogEvidence(**valid_evidence_data)

@pytest.mark.parametrize(
    "total_available_count,is_truncated",
    [
        (2, False),
        (3, True),
        (1000, True),
        (None, True),
        (None, False),
        (None, None),
    ],
)
def test_valid_retrieval_metadata(
    valid_evidence_data,
    total_available_count,
    is_truncated,
):

    valid_evidence_data["total_available_count"] = (
        total_available_count
    )
    valid_evidence_data["is_truncated"] = is_truncated

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.total_available_count == total_available_count
    assert evidence.is_truncated is is_truncated
    assert evidence.returned_count == 2


@pytest.mark.parametrize(
    "total_available_count",
    [0, 1],
)
def test_available_count_below_returned_count(
    valid_evidence_data,
    total_available_count,
):

    valid_evidence_data["total_available_count"] = (
        total_available_count
    )

    with pytest.raises(
        ValidationError,
        match=(
            "Total available count cannot be less "
            "than returned count"
        ),
    ):
        IncidentLogEvidence(**valid_evidence_data)


@pytest.mark.parametrize(
    "total_available_count,is_truncated",
    [
        (2, True),
        (2, None),
        (3, False),
        (3, None),
    ],
)
def test_inconsistent_truncation_metadata(
    valid_evidence_data,
    total_available_count,
    is_truncated,
):

    valid_evidence_data["total_available_count"] = (
        total_available_count
    )
    valid_evidence_data["is_truncated"] = is_truncated

    with pytest.raises(
        ValidationError,
        match=(
            "Truncation status is inconsistent "
            "with available and returned counts"
        ),
    ):
        IncidentLogEvidence(**valid_evidence_data)

@pytest.mark.parametrize(
    "value",
    [-1, "2", 2.0, True, False],
)
def test_invalid_total_available_count(
    valid_evidence_data,
    value,
):

    valid_evidence_data["total_available_count"] = value

    with pytest.raises(ValidationError) as exc_info:
        IncidentLogEvidence(**valid_evidence_data)

    assert exc_info.value.errors()[0]["loc"] == (
        "total_available_count",
    )


@pytest.mark.parametrize(
    "value",
    ["true", "false", 1, 0],
)
def test_invalid_truncation_type(
    valid_evidence_data,
    value,
):

    valid_evidence_data["is_truncated"] = value

    with pytest.raises(ValidationError) as exc_info:
        IncidentLogEvidence(**valid_evidence_data)

    assert exc_info.value.errors()[0]["loc"] == (
        "is_truncated",
    )

@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-11-25T09:35:00Z",
        "2026-11-25T10:35:00+01:00",
        "2026-11-25T15:05:00+05:30",
    ],
)
def test_retrieved_at_normalized_to_utc(
    valid_evidence_data,
    timestamp,
):

    valid_evidence_data["retrieved_at"] = timestamp

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.retrieved_at == datetime(
        2026, 11, 25, 9, 35, tzinfo=timezone.utc
    )

    assert evidence.retrieved_at.tzinfo is timezone.utc


@pytest.mark.parametrize(
    "timestamp",
    [
        datetime(2026, 11, 25, 9, 35),
        "2026-11-25T09:35:00",
    ],
)
def test_naive_retrieved_at_rejected(
    valid_evidence_data,
    timestamp,
):

    valid_evidence_data["retrieved_at"] = timestamp

    with pytest.raises(ValidationError) as exc_info:
        IncidentLogEvidence(**valid_evidence_data)

    error = exc_info.value.errors()[0]

    assert error["loc"] == ("retrieved_at",)
    assert error["type"] == "timezone_aware"

def test_evidence_serialization(valid_evidence_data):

    evidence = IncidentLogEvidence(**valid_evidence_data)

    serialized = evidence.model_dump(mode="json")

    assert serialized["incident_id"] == str(evidence.incident_id)
    assert serialized["verified_count"] == 1
    assert serialized["unverified_count"] == 1
    assert serialized["returned_count"] == 2
    assert serialized["total_available_count"] == 2
    assert serialized["is_truncated"] is False

    assert serialized["retrieved_at"] == "2026-11-25T09:35:00Z"

    assert serialized["query"]["source"] == "payment-logs"
    assert serialized["verified_records"][0]["is_complete"] is True
    assert serialized["unverified_records"][0]["is_complete"] is False


@pytest.mark.parametrize(
    "total_available_count,is_truncated",
    [
        (2, False),
        (100, True),
        (None, None),
    ],
)
def test_evidence_serialization_round_trip(
    valid_evidence_data,
    total_available_count,
    is_truncated,
):

    valid_evidence_data["total_available_count"] = (
        total_available_count
    )
    valid_evidence_data["is_truncated"] = is_truncated

    original = IncidentLogEvidence(**valid_evidence_data)

    serialized = original.model_dump_json()

    reconstructed = IncidentLogEvidence.model_validate_json(
        serialized
    )

    assert reconstructed == original
    assert reconstructed.verified_count == original.verified_count
    assert reconstructed.unverified_count == original.unverified_count
    assert reconstructed.returned_count == original.returned_count

    assert reconstructed.unverified_records[0].parsing_issues == [
        "missing_timestamp"
    ]

@pytest.mark.parametrize(
    "status, count, error, total, truncated",
    [
        (RetrivalStatus.COMPLETED, 2, None, 2, False),
        (RetrivalStatus.COMPLETED, 0, None, 0, False),
        (RetrivalStatus.PARTIAL, 2, "Timeout", None, None),
        (RetrivalStatus.PARTIAL, 2, "Timeout", None, True),
        (RetrivalStatus.FAILED, 0, "Connection failed", None, None),
    ],
    ids=[
        "completed_with_records",
        "completed_without_records",
        "partial_unknown_truncation",
        "partial_confirmed_truncation",
        "failed_without_records",
    ],
)
def test_valid_retrieval_status(
    valid_evidence_data,
    status,
    count,
    error,
    total,
    truncated,
):
    data = valid_evidence_data

    if count == 0:
        data["verified_records"] = []
        data["unverified_records"] = []

    data.update(
        retrieval_status=status,
        retrieval_error=error,
        total_available_count=total,
        is_truncated=truncated,
    )

    evidence = IncidentLogEvidence(**data)

    assert evidence.retrieval_status is status
    assert evidence.retrieval_error == error
    assert evidence.returned_count == count
    assert evidence.total_available_count == total
    assert evidence.is_truncated is truncated

@pytest.mark.parametrize(
    "status, count, error, total, truncated, expected_error",
    [
        (
            RetrivalStatus.COMPLETED,
            2, "Timeout", 2, False,
            "Completed retrieval must not contain a retrieval error",
        ),
        (
            RetrivalStatus.PARTIAL,
            2, None, None, None,
            "Unsuccessful retrieval must contain a retrieval error",
        ),
        (
            RetrivalStatus.PARTIAL,
            0, "Timeout", None, None,
            "Partial retrieval must contain at least one record",
        ),
        (
            RetrivalStatus.PARTIAL,
            2, "Timeout", 2, False,
            "Total available count must be unknown",
        ),
        (
            RetrivalStatus.PARTIAL,
            2, "Timeout", None, False,
            "Partial retrieval cannot confirm absence of truncation",
        ),
        (
            RetrivalStatus.FAILED,
            0, None, None, None,
            "Unsuccessful retrieval must contain a retrieval error",
        ),
        (
            RetrivalStatus.FAILED,
            2, "Timeout", None, None,
            "Failed retrieval must not contain any records",
        ),
        (
            RetrivalStatus.FAILED,
            0, "Timeout", 0, False,
            "Total available count must be unknown",
        ),
        (
            RetrivalStatus.FAILED,
            0, "Timeout", None, True,
            "Truncation status must be unknown",
        ),
        (
            RetrivalStatus.FAILED,
            0, "Timeout", None, False,
            "Truncation status must be unknown",
        ),
        (
            RetrivalStatus.FAILED,
            0, "", None, None,
            "at least 1 character",
        ),
        (
            RetrivalStatus.FAILED,
            0, "   ", None, None,
            "at least 1 character",
        ),
    ],
    ids=[
        "completed_with_error",
        "partial_missing_error",
        "partial_without_records",
        "partial_known_total",
        "partial_false_truncation",
        "failed_missing_error",
        "failed_with_records",
        "failed_known_total",
        "failed_true_truncation",
        "failed_false_truncation",
        "empty_error",
        "whitespace_error",
    ],
)
def test_invalid_retrieval_status(
    valid_evidence_data,
    status,
    count,
    error,
    total,
    truncated,
    expected_error,
):
    data = valid_evidence_data

    if count == 0:
        data["verified_records"] = []
        data["unverified_records"] = []

    data.update(
        retrieval_status=status,
        retrieval_error=error,
        total_available_count=total,
        is_truncated=truncated,
    )

    with pytest.raises(ValidationError, match=expected_error):
        IncidentLogEvidence(**data)

def test_default_retrieval_status(valid_evidence_data):

    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert evidence.retrieval_status is RetrivalStatus.COMPLETED
    assert isinstance(evidence.retrieval_status, RetrivalStatus)
    assert evidence.retrieval_error is None

def test_retrieval_error_normalization(valid_evidence_data):

    data = valid_evidence_data

    data.update(
        retrieval_status=RetrivalStatus.PARTIAL,
        retrieval_error="   Connection timeout   ",
        total_available_count=None,
        is_truncated=None,
    )

    evidence = IncidentLogEvidence(**data)

    assert evidence.retrieval_error == "Connection timeout"

@pytest.mark.parametrize(
    "status, count, error, total, truncated",
    [
        (RetrivalStatus.COMPLETED, 2, None, 2, False),
        (RetrivalStatus.PARTIAL, 2, "Timeout", None, None),
        (RetrivalStatus.FAILED, 0, "Connection failed", None, None),
    ],
    ids=["completed", "partial", "failed"],
)
def test_retrieval_status_serialization_round_trip(
    valid_evidence_data,
    status,
    count,
    error,
    total,
    truncated,
):
    data = valid_evidence_data

    if count == 0:
        data["verified_records"] = []
        data["unverified_records"] = []

    data.update(
        retrieval_status=status,
        retrieval_error=error,
        total_available_count=total,
        is_truncated=truncated,
    )

    evidence = IncidentLogEvidence(**data)

    serialized = evidence.model_dump_json()

    restored = IncidentLogEvidence.model_validate_json(
        serialized
    )

    assert restored == evidence
    assert restored.retrieval_status is status
    assert restored.retrieval_error == error
    assert restored.returned_count == count
    assert restored.total_available_count == total
    assert restored.is_truncated is truncated

def test_evidence_id_generated_automatically(valid_evidence_data):
    evidence = IncidentLogEvidence(**valid_evidence_data)

    assert isinstance(evidence.evidence_id, UUID)
    assert evidence.evidence_id.version == 4

def test_evidence_ids_are_unique(valid_evidence_data):
    first = IncidentLogEvidence(**valid_evidence_data)
    second = IncidentLogEvidence(**valid_evidence_data)

    assert first.incident_id == second.incident_id
    assert first.evidence_id != second.evidence_id

def test_explicit_evidence_id_is_preserved(valid_evidence_data):
    evidence_id = uuid4()

    evidence = IncidentLogEvidence(
        **valid_evidence_data,
        evidence_id=evidence_id,
    )

    assert evidence.evidence_id == evidence_id

def test_invalid_evidence_id_is_rejected(valid_evidence_data):
    with pytest.raises(ValidationError, match="evidence_id"):
        IncidentLogEvidence(
            **valid_evidence_data,
            evidence_id="invalid-uuid",
        )

def test_evidence_id_survives_serialization(valid_evidence_data):
    original = IncidentLogEvidence(**valid_evidence_data)

    serialized = original.model_dump_json()

    restored = IncidentLogEvidence.model_validate_json(serialized)

    assert restored.evidence_id == original.evidence_id
    assert restored == original