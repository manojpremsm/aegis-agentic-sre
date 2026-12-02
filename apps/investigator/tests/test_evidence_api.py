import sqlite3

from uuid import uuid4
from unittest.mock import Mock

import pytest
import yaml

from fastapi.testclient import TestClient

import aegis_investigator.api as api

from aegis_contracts import LogQuery
from aegis_contracts.incident_log_evidence import IncidentLogEvidence

from aegis_investigator.logs.config import load_log_sources_config
from aegis_investigator.logs.registry import LogSourceRegistry
from aegis_investigator.logs.factory import create_collection_service
from aegis_investigator.logs.collection import EvidenceCollectionService
from aegis_investigator.logs.repositories.sqlite_repository import (
    SQLiteEvidenceRepository,
)
from aegis_investigator.logs.exceptions import (
    ConfigurationError,
    UnknownLogSourceError,
    LogServiceMismatchError,
    EvidenceConflictError,
    RepositoryError,
)
from aegis_investigator.logs.exceptions import LogSourceError
from aegis_investigator.logs.model import RawLogEntry

# ============================================================
# Fixtures
# ============================================================


@pytest.fixture
def config_file(tmp_path):
    log_file = tmp_path / "payment.log"

    log_file.write_text(
        "2026-11-25T09:10:00Z INFO Payment started\n"
        "2026-11-25T09:15:00Z ERROR Database connection failed\n"
        "2026-11-25T09:20:00Z ERROR Payment timeout\n"
        "2026-11-25T10:00:00Z INFO Outside time window\n",
        encoding="utf-8",
    )

    config_data = {
        "log_sources": {
            "payment-logs": {
                "type": "local_file",
                "file_path": "payment.log",
                "service": "payment-service",
                "parser": "plain_text",
            },
            "missing-logs": {
                "type": "local_file",
                "file_path": "missing.log",
                "service": "missing-service",
                "parser": "plain_text",
            },
        }
    }

    path = tmp_path / "log_sources.yaml"

    path.write_text(
        yaml.safe_dump(config_data),
        encoding="utf-8",
    )

    return path


@pytest.fixture
def query_data():
    return {
        "source": "payment-logs",
        "service": "payment-service",
        "start_time": "2026-11-25T09:00:00Z",
        "end_time": "2026-11-25T09:30:00Z",
        "limit": 100,
    }


@pytest.fixture
def query(query_data):
    return LogQuery.model_validate(query_data)


@pytest.fixture
def registry(config_file):
    config = load_log_sources_config(config_file)
    return LogSourceRegistry(config)


@pytest.fixture
def repository(tmp_path):
    return SQLiteEvidenceRepository(
        str(tmp_path / "factory_evidence.db")
    )


@pytest.fixture
def client(tmp_path, config_file, monkeypatch):
    monkeypatch.setattr(
        api,
        "db_path",
        str(tmp_path / "test_api.db"),
    )

    monkeypatch.setenv(
        "AEGIS_LOG_CONFIG_PATH",
        str(config_file),
    )

    with TestClient(api.app) as test_client:
        yield test_client


@pytest.fixture
def collected_evidence(client, query_data):
    incident_id = uuid4()

    response = client.post(
        f"/v1/incidents/{incident_id}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    return response.json()


# ============================================================
# Factory tests
# ============================================================


def test_factory_creates_collection_service(
    query,
    registry,
    repository,
):
    service = create_collection_service(
        query,
        registry,
        repository,
    )

    assert isinstance(service, EvidenceCollectionService)


def test_factory_collects_and_persists_evidence(
    query,
    registry,
    repository,
):
    service = create_collection_service(
        query,
        registry,
        repository,
    )

    evidence = service.collect(uuid4(), query)

    assert evidence.verified_count == 3
    assert evidence.retrieval_status.value == "COMPLETED"
    assert repository.get(evidence.evidence_id) == evidence


def test_factory_rejects_unknown_source(
    query,
    registry,
    repository,
):
    invalid_query = query.model_copy(
        update={"source": "unknown-source"}
    )

    with pytest.raises(UnknownLogSourceError):
        create_collection_service(
            invalid_query,
            registry,
            repository,
        )


def test_factory_rejects_service_mismatch(
    query,
    registry,
    repository,
):
    invalid_query = query.model_copy(
        update={"service": "wrong-service"}
    )

    with pytest.raises(LogServiceMismatchError):
        create_collection_service(
            invalid_query,
            registry,
            repository,
        )


def test_factory_creates_independent_services(
    query,
    registry,
    repository,
):
    first = create_collection_service(
        query,
        registry,
        repository,
    )

    second = create_collection_service(
        query,
        registry,
        repository,
    )

    assert first is not second


# ============================================================
# Application lifecycle tests
# ============================================================


def test_lifespan_initializes_dependencies(client):
    assert isinstance(
        client.app.state.registry,
        LogSourceRegistry,
    )

    assert isinstance(
        client.app.state.evidence_repository,
        SQLiteEvidenceRepository,
    )


def test_lifespan_without_configuration(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        api,
        "db_path",
        str(tmp_path / "empty_registry.db"),
    )

    monkeypatch.delenv(
        "AEGIS_LOG_CONFIG_PATH",
        raising=False,
    )

    with TestClient(api.app) as test_client:
        response = test_client.get("/health")

        assert response.status_code == 200
        assert test_client.app.state.registry.config.log_sources == {}


def test_lifespan_rejects_missing_configuration(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        api,
        "db_path",
        str(tmp_path / "invalid_config.db"),
    )

    monkeypatch.setenv(
        "AEGIS_LOG_CONFIG_PATH",
        str(tmp_path / "missing.yaml"),
    )

    with pytest.raises(ConfigurationError):
        with TestClient(api.app):
            pass


# ============================================================
# POST evidence endpoint tests
# ============================================================


def test_collect_evidence(client, query_data):
    incident_id = uuid4()

    response = client.post(
        f"/v1/incidents/{incident_id}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = IncidentLogEvidence.model_validate(
        response.json()
    )

    assert evidence.incident_id == incident_id
    assert evidence.verified_count == 3
    assert evidence.unverified_count == 0
    assert evidence.retrieval_status.value == "COMPLETED"
    assert evidence.total_available_count == 3
    assert evidence.is_truncated is False


def test_collect_evidence_is_persisted(
    client,
    collected_evidence,
):
    evidence_id = collected_evidence["evidence_id"]

    response = client.get(
        f"/v1/evidence/{evidence_id}"
    )

    assert response.status_code == 200
    assert response.json() == collected_evidence


def test_collect_evidence_with_level_filter(
    client,
    query_data,
):
    query_data["level"] = "ERROR"

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = response.json()

    assert evidence["verified_count"] == 2

    assert all(
        record["level"] == "ERROR"
        for record in evidence["verified_records"]
    )


def test_collect_evidence_with_limit(
    client,
    query_data,
):
    query_data["limit"] = 1

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = response.json()

    assert evidence["returned_count"] == 1
    assert evidence["total_available_count"] == 3
    assert evidence["is_truncated"] is True


def test_collect_evidence_without_matching_records(
    client,
    query_data,
):
    query_data["search_text"] = "nonexistent-message"

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = response.json()

    assert evidence["returned_count"] == 0
    assert evidence["total_available_count"] == 0
    assert evidence["retrieval_status"] == "COMPLETED"
    assert evidence["is_truncated"] is False


def test_failed_retrieval_is_persisted(
    client,
    query_data,
):
    query_data["source"] = "missing-logs"
    query_data["service"] = "missing-service"

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = response.json()

    assert evidence["retrieval_status"] == "FAILED"
    assert evidence["returned_count"] == 0
    assert evidence["retrieval_error"] is not None
    assert evidence["total_available_count"] is None
    assert evidence["is_truncated"] is None

    stored_response = client.get(
        f"/v1/evidence/{evidence['evidence_id']}"
    )

    assert stored_response.status_code == 200
    assert stored_response.json() == evidence


def test_partial_retrieval_is_persisted(
    client,
    query_data,
    monkeypatch,
):

    def failing_fetch(self, query):
        yield RawLogEntry(
            source=query.source,
            service=query.service,
            raw="2026-11-25T09:15:00Z ERROR Database failure",
        )

        raise LogSourceError("Simulated source failure")

    from aegis_investigator.logs.sources.file_source import (
        LocalFileSource,
    )

    monkeypatch.setattr(
        LocalFileSource,
        "fetch",
        failing_fetch,
    )

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 201

    evidence = response.json()

    assert evidence["retrieval_status"] == "PARTIAL"
    assert evidence["returned_count"] == 1
    assert evidence["retrieval_error"] is not None

    stored_response = client.get(
        f"/v1/evidence/{evidence['evidence_id']}"
    )

    assert stored_response.status_code == 200
    assert stored_response.json() == evidence


def test_collect_evidence_unknown_source(
    client,
    query_data,
):
    query_data["source"] = "unknown-source"

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 404


def test_collect_evidence_service_mismatch(
    client,
    query_data,
):
    incident_id = uuid4()

    query_data["service"] = "wrong-service"

    response = client.post(
        f"/v1/incidents/{incident_id}/evidence",
        json=query_data,
    )

    assert response.status_code == 422

    list_response = client.get(
        f"/v1/incidents/{incident_id}/evidence"
    )

    assert list_response.json() == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("limit", 0),
        ("limit", 10001),
        ("source", ""),
        ("service", ""),
        ("level", "INVALID"),
        ("start_time", "invalid-date"),
        ("end_time", "2026-11-25T08:00:00Z"),
    ],
)
def test_collect_evidence_invalid_query(
    client,
    query_data,
    field,
    value,
):
    query_data[field] = value

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 422


def test_collect_evidence_missing_body(client):
    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence"
    )

    assert response.status_code == 422


def test_collect_evidence_invalid_incident_id(
    client,
    query_data,
):
    response = client.post(
        "/v1/incidents/invalid-uuid/evidence",
        json=query_data,
    )

    assert response.status_code == 422


def test_repeated_collection_creates_new_snapshot(
    client,
    query_data,
):
    incident_id = uuid4()
    path = f"/v1/incidents/{incident_id}/evidence"

    first = client.post(path, json=query_data)
    second = client.post(path, json=query_data)

    assert first.status_code == 201
    assert second.status_code == 201

    assert (
        first.json()["evidence_id"]
        != second.json()["evidence_id"]
    )

    response = client.get(path)

    assert len(response.json()) == 2


# ============================================================
# GET evidence endpoint tests
# ============================================================


def test_get_existing_evidence(
    client,
    collected_evidence,
):
    evidence_id = collected_evidence["evidence_id"]

    response = client.get(
        f"/v1/evidence/{evidence_id}"
    )

    assert response.status_code == 200
    assert response.json() == collected_evidence


def test_get_unknown_evidence(client):
    response = client.get(
        f"/v1/evidence/{uuid4()}"
    )

    assert response.status_code == 404


def test_get_evidence_invalid_uuid(client):
    response = client.get(
        "/v1/evidence/invalid-uuid"
    )

    assert response.status_code == 422


# ============================================================
# List evidence endpoint tests
# ============================================================


def test_list_evidence_for_unknown_incident(client):
    response = client.get(
        f"/v1/incidents/{uuid4()}/evidence"
    )

    assert response.status_code == 200
    assert response.json() == []


def test_list_evidence_for_incident(
    client,
    collected_evidence,
):
    incident_id = collected_evidence["incident_id"]

    response = client.get(
        f"/v1/incidents/{incident_id}/evidence"
    )

    assert response.status_code == 200
    assert response.json() == [collected_evidence]


def test_list_evidence_excludes_other_incidents(
    client,
    query_data,
):
    first_incident = uuid4()
    second_incident = uuid4()

    first = client.post(
        f"/v1/incidents/{first_incident}/evidence",
        json=query_data,
    )

    second = client.post(
        f"/v1/incidents/{second_incident}/evidence",
        json=query_data,
    )

    assert first.status_code == 201
    assert second.status_code == 201

    response = client.get(
        f"/v1/incidents/{first_incident}/evidence"
    )

    assert response.status_code == 200
    assert response.json() == [first.json()]


def test_list_evidence_newest_first(
    client,
    query_data,
):
    incident_id = uuid4()
    path = f"/v1/incidents/{incident_id}/evidence"

    for _ in range(3):
        response = client.post(path, json=query_data)
        assert response.status_code == 201

    response = client.get(path)

    assert response.status_code == 200

    evidence = [
        IncidentLogEvidence.model_validate(item)
        for item in response.json()
    ]

    timestamps = [
        item.retrieved_at
        for item in evidence
    ]

    assert len(evidence) == 3
    assert timestamps == sorted(
        timestamps,
        reverse=True,
    )


def test_list_evidence_invalid_incident_id(client):
    response = client.get(
        "/v1/incidents/invalid-uuid/evidence"
    )

    assert response.status_code == 422


# ============================================================
# Error handling tests
# ============================================================


def test_collect_evidence_repository_failure(
    client,
    query_data,
    monkeypatch,
):
    repository = client.app.state.evidence_repository

    monkeypatch.setattr(
        repository,
        "save",
        Mock(
            side_effect=RepositoryError(
                "Simulated database failure"
            )
        ),
    )

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 503


def test_collect_evidence_conflict(
    client,
    query_data,
    monkeypatch,
):
    repository = client.app.state.evidence_repository

    monkeypatch.setattr(
        repository,
        "save",
        Mock(
            side_effect=EvidenceConflictError(
                "Simulated evidence conflict"
            )
        ),
    )

    response = client.post(
        f"/v1/incidents/{uuid4()}/evidence",
        json=query_data,
    )

    assert response.status_code == 409


def test_get_evidence_repository_failure(
    client,
    monkeypatch,
):
    repository = client.app.state.evidence_repository

    monkeypatch.setattr(
        repository,
        "get",
        Mock(
            side_effect=RepositoryError(
                "Simulated database failure"
            )
        ),
    )

    response = client.get(
        f"/v1/evidence/{uuid4()}"
    )

    assert response.status_code == 503


def test_list_evidence_repository_failure(
    client,
    monkeypatch,
):
    repository = client.app.state.evidence_repository

    monkeypatch.setattr(
        repository,
        "list_by_incident",
        Mock(
            side_effect=RepositoryError(
                "Simulated database failure"
            )
        ),
    )

    response = client.get(
        f"/v1/incidents/{uuid4()}/evidence"
    )

    assert response.status_code == 503


def test_real_database_failure(client):
    with sqlite3.connect(api.db_path) as connection:
        connection.execute("DROP TABLE evidence_snap")

    response = client.get(
        f"/v1/evidence/{uuid4()}"
    )

    assert response.status_code == 503