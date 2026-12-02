from unittest.mock import Mock, call
from uuid import uuid4

import pytest

from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_record import LogRecord
from aegis_contracts.log_level import LogLevel
from aegis_contracts.retrival_status import RetrivalStatus
from aegis_contracts.incident_log_evidence import IncidentLogEvidence

from aegis_investigator.logs.collection import EvidenceCollectionService
from aegis_investigator.logs.service import LogRetrievalService
from aegis_investigator.logs.exceptions import RepositoryError
from aegis_investigator.logs.repositories.base import EvidenceRepository
from aegis_investigator.logs.repositories.sqlite_repository import (
    SQLiteEvidenceRepository,
)
from aegis_investigator.logs.sources.file_source import LocalFileSource
from aegis_investigator.logs.parsers.plain_text import PlainTextParser


@pytest.fixture
def query():
    return LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
        limit=10,
    )


@pytest.fixture
def evidence(query):
    record = LogRecord(
        timestamp="2026-11-25T09:15:00Z",
        source=query.source,
        service=query.service,
        level=LogLevel.ERROR,
        message="Database connection failed",
        raw=(
            "2026-11-25T09:15:00Z ERROR "
            "Database connection failed"
        ),
    )

    return IncidentLogEvidence(
        incident_id=uuid4(),
        query=query,
        verified_records=[record],
        unverified_records=[],
        retrieved_at="2026-11-25T09:35:00Z",
        total_available_count=1,
        is_truncated=False,
    )


@pytest.fixture
def retrieval_service():
    return Mock(spec=LogRetrievalService)


@pytest.fixture
def repository():
    return Mock(spec=EvidenceRepository)


@pytest.fixture
def collection_service(retrieval_service, repository):
    return EvidenceCollectionService(
        retrieval_service,
        repository,
    )


def test_collect_calls_retrieval_service(
    collection_service,
    retrieval_service,
    evidence,
):
    retrieval_service.retrieve.return_value = evidence

    collection_service.collect(
        evidence.incident_id,
        evidence.query,
    )

    retrieval_service.retrieve.assert_called_once_with(
        evidence.incident_id,
        evidence.query,
    )


def test_collect_persists_evidence(
    collection_service,
    retrieval_service,
    repository,
    evidence,
):
    retrieval_service.retrieve.return_value = evidence

    collection_service.collect(
        evidence.incident_id,
        evidence.query,
    )

    repository.save.assert_called_once_with(evidence)


def test_collect_returns_original_evidence(
    collection_service,
    retrieval_service,
    evidence,
):
    retrieval_service.retrieve.return_value = evidence

    result = collection_service.collect(
        evidence.incident_id,
        evidence.query,
    )

    assert result is evidence


def test_collect_retrieves_before_persisting(
    collection_service,
    retrieval_service,
    repository,
    evidence,
):
    manager = Mock()

    manager.attach_mock(retrieval_service, "retrieval")
    manager.attach_mock(repository, "repository")

    retrieval_service.retrieve.return_value = evidence

    collection_service.collect(
        evidence.incident_id,
        evidence.query,
    )

    assert manager.mock_calls == [
        call.retrieval.retrieve(
            evidence.incident_id,
            evidence.query,
        ),
        call.repository.save(evidence),
    ]


@pytest.mark.parametrize(
    "status",
    [
        RetrivalStatus.COMPLETED,
        RetrivalStatus.PARTIAL,
        RetrivalStatus.FAILED,
    ],
)
def test_collect_persists_all_retrieval_statuses(
    collection_service,
    retrieval_service,
    repository,
    evidence,
    status,
):
    payload = evidence.model_dump()

    if status != RetrivalStatus.COMPLETED:
        payload.update(
            {
                "retrieval_status": status,
                "retrieval_error": "Log source retrieval failed",
                "total_available_count": None,
                "is_truncated": None,
            }
        )

    if status == RetrivalStatus.FAILED:
        payload["verified_records"] = []
        payload["unverified_records"] = []

    snapshot = IncidentLogEvidence.model_validate(payload)

    retrieval_service.retrieve.return_value = snapshot

    result = collection_service.collect(
        snapshot.incident_id,
        snapshot.query,
    )

    repository.save.assert_called_once_with(snapshot)

    assert result is snapshot
    assert result.retrieval_status == status


def test_collect_propagates_repository_error(
    collection_service,
    retrieval_service,
    repository,
    evidence,
):
    retrieval_service.retrieve.return_value = evidence

    error = RepositoryError("Database unavailable")
    repository.save.side_effect = error

    with pytest.raises(RepositoryError) as exc_info:
        collection_service.collect(
            evidence.incident_id,
            evidence.query,
        )

    assert exc_info.value is error

    repository.save.assert_called_once_with(evidence)


def test_collect_does_not_save_when_retrieval_raises(
    collection_service,
    retrieval_service,
    repository,
    evidence,
):
    error = RuntimeError("Unexpected retrieval failure")

    retrieval_service.retrieve.side_effect = error

    with pytest.raises(RuntimeError) as exc_info:
        collection_service.collect(
            evidence.incident_id,
            evidence.query,
        )

    assert exc_info.value is error

    repository.save.assert_not_called()


def test_collect_integration_with_real_components(
    tmp_path,
    query,
):
    log_file = tmp_path / "payment.log"

    log_file.write_text(
        "2026-11-25T08:50:00Z INFO Service started\n"
        "2026-11-25T09:10:00Z ERROR Database unavailable\n"
        "2026-11-25T09:15:00Z WARNING High latency\n"
        "2026-11-25T09:35:00Z INFO Service recovered\n",
        encoding="utf-8",
    )

    source = LocalFileSource(log_file)
    parser = PlainTextParser()

    retrieval = LogRetrievalService(source, parser)

    repository = SQLiteEvidenceRepository(
        str(tmp_path / "evidence.db")
    )

    collection = EvidenceCollectionService(
        retrieval,
        repository,
    )

    incident_id = uuid4()

    result = collection.collect(incident_id, query)

    assert result.incident_id == incident_id
    assert result.retrieval_status == RetrivalStatus.COMPLETED
    assert result.verified_count == 2
    assert result.unverified_count == 0
    assert result.total_available_count == 2
    assert result.is_truncated is False

    assert repository.get(result.evidence_id) == result
    assert repository.list_by_incident(incident_id) == [result]


def test_collect_integration_persists_failed_retrieval(
    tmp_path,
    query,
):
    missing_file = tmp_path / "missing.log"

    source = LocalFileSource(missing_file)
    parser = PlainTextParser()

    retrieval = LogRetrievalService(source, parser)

    repository = SQLiteEvidenceRepository(
        str(tmp_path / "evidence.db")
    )

    collection = EvidenceCollectionService(
        retrieval,
        repository,
    )

    incident_id = uuid4()

    result = collection.collect(incident_id, query)

    assert result.retrieval_status == RetrivalStatus.FAILED
    assert result.returned_count == 0
    assert result.retrieval_error is not None

    assert repository.get(result.evidence_id) == result
    assert repository.list_by_incident(incident_id) == [result]