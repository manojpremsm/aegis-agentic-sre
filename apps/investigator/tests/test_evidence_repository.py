import sqlite3

import pytest

from aegis_investigator.logs.exceptions import RepositoryError
from aegis_investigator.logs.repositories.sqlite_repository import (
    initialize_database,
)


def test_initialize_database_creates_file(tmp_path):
    db_path = tmp_path / "evidence.db"

    initialize_database(str(db_path))

    assert db_path.is_file()


def test_initialize_database_creates_table(tmp_path):
    db_path = tmp_path / "evidence.db"

    initialize_database(str(db_path))

    conn = sqlite3.connect(db_path)

    try:
        result = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name = 'evidence_snap'
            """
        ).fetchone()

        assert result == ("evidence_snap",)

    finally:
        conn.close()


def test_evidence_table_schema(tmp_path):
    db_path = tmp_path / "evidence.db"

    initialize_database(str(db_path))

    conn = sqlite3.connect(db_path)

    try:
        columns = conn.execute(
            "PRAGMA table_info(evidence_snap)"
        ).fetchall()

        schema = {
            column[1]: {
                "type": column[2],
                "not_null": column[3],
                "primary_key": column[5],
            }
            for column in columns
        }

        assert set(schema) == {
            "evidence_id",
            "incident_id",
            "retrieved_at",
            "payload",
        }

        assert schema["evidence_id"]["primary_key"] == 1

        for column in schema.values():
            assert column["type"] == "TEXT"
            assert column["not_null"] == 1

    finally:
        conn.close()


def test_evidence_composite_index(tmp_path):
    db_path = tmp_path / "evidence.db"

    initialize_database(str(db_path))

    conn = sqlite3.connect(db_path)

    try:
        columns = conn.execute(
            "PRAGMA index_info(index_evidence)"
        ).fetchall()

        column_names = [column[2] for column in columns]

        assert column_names == [
            "incident_id",
            "retrieved_at",
        ]

    finally:
        conn.close()


def test_initialize_database_is_idempotent(tmp_path):
    db_path = tmp_path / "evidence.db"

    initialize_database(str(db_path))
    initialize_database(str(db_path))

    conn = sqlite3.connect(db_path)

    try:
        result = conn.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table' AND name = 'evidence_snap'
            """
        ).fetchone()

        assert result[0] == 1

    finally:
        conn.close()


def test_initialize_database_translates_connection_error(tmp_path):
    db_path = tmp_path / "nonexistent_directory" / "evidence.db"

    with pytest.raises(RepositoryError) as exc_info:
        initialize_database(str(db_path))

    assert isinstance(
        exc_info.value.__cause__,
        sqlite3.Error,
    )

    assert str(exc_info.value) == (
        "Failed to initialize evidence database"
    )

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from uuid import uuid4

from pydantic import ValidationError

from aegis_contracts.incident_log_evidence import IncidentLogEvidence
from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_record import LogRecord
from aegis_contracts.log_level import LogLevel
from aegis_investigator.logs.exceptions import EvidenceConflictError
from aegis_investigator.logs.repositories.sqlite_repository import (
    SQLiteEvidenceRepository,
)


@pytest.fixture
def repository(tmp_path):
    return SQLiteEvidenceRepository(
        str(tmp_path / "evidence.db")
    )


@pytest.fixture
def evidence():
    query = LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
        limit=10,
    )

    record = LogRecord(
        timestamp="2026-11-25T09:15:00Z",
        source="payment-logs",
        service="payment-service",
        level=LogLevel.ERROR,
        message="Database connection failed",
        raw="2026-11-25T09:15:00Z ERROR Database connection failed",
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


def read_stored_rows(repository):
    with closing(sqlite3.connect(repository.db_path)) as conn:
        return conn.execute(
            """
            SELECT evidence_id, incident_id, retrieved_at, payload
            FROM evidence_snap
            """
        ).fetchall()


def test_save_new_evidence(repository, evidence):
    result = repository.save(evidence)

    rows = read_stored_rows(repository)

    assert result is None
    assert len(rows) == 1
    assert rows[0][0] == str(evidence.evidence_id)


def test_save_stores_correct_metadata(repository, evidence):
    repository.save(evidence)

    row = read_stored_rows(repository)[0]

    assert row[0] == str(evidence.evidence_id)
    assert row[1] == str(evidence.incident_id)
    assert row[2] == evidence.retrieved_at.isoformat(
        timespec="microseconds"
    )


def test_save_payload_round_trip(repository, evidence):
    repository.save(evidence)

    payload = read_stored_rows(repository)[0][3]

    restored = IncidentLogEvidence.model_validate_json(payload)

    assert restored == evidence


def test_save_identical_duplicate_is_no_op(repository, evidence):
    repository.save(evidence)

    original_rows = read_stored_rows(repository)

    duplicate = IncidentLogEvidence.model_validate_json(
        evidence.model_dump_json()
    )

    result = repository.save(duplicate)

    assert result is None
    assert read_stored_rows(repository) == original_rows


def test_save_conflicting_duplicate_raises_error(repository, evidence):
    repository.save(evidence)

    conflicting = evidence.model_copy(
        update={"incident_id": uuid4()}
    )

    with pytest.raises(EvidenceConflictError):
        repository.save(conflicting)


def test_save_conflict_preserves_original_snapshot(repository, evidence):
    repository.save(evidence)

    original_rows = read_stored_rows(repository)

    conflicting = evidence.model_copy(
        update={"incident_id": uuid4()}
    )

    with pytest.raises(EvidenceConflictError):
        repository.save(conflicting)

    assert read_stored_rows(repository) == original_rows


def test_save_different_evidence_ids(repository, evidence):
    second_evidence = evidence.model_copy(
        update={"evidence_id": uuid4()}
    )

    repository.save(evidence)
    repository.save(second_evidence)

    rows = read_stored_rows(repository)

    assert len(rows) == 2

    assert {row[0] for row in rows} == {
        str(evidence.evidence_id),
        str(second_evidence.evidence_id),
    }


def test_save_corrupted_payload_raises_repository_error(
    repository, evidence
):
    repository.save(evidence)

    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE evidence_snap
                SET payload = ?
                WHERE evidence_id = ?
                """,
                ("invalid-json", str(evidence.evidence_id)),
            )

    with pytest.raises(RepositoryError) as exc_info:
        repository.save(evidence)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )

    assert not isinstance(
        exc_info.value,
        EvidenceConflictError,
    )


def test_save_translates_database_error(repository, evidence):
    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute("DROP TABLE evidence_snap")

    with pytest.raises(RepositoryError) as exc_info:
        repository.save(evidence)

    assert isinstance(
        exc_info.value.__cause__,
        sqlite3.Error,
    )


def test_concurrent_identical_saves(repository, evidence):
    barrier = Barrier(2, timeout=5)

    def save_snapshot():
        barrier.wait()
        repository.save(evidence)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(save_snapshot)
        second = executor.submit(save_snapshot)

        assert first.result(timeout=10) is None
        assert second.result(timeout=10) is None

    rows = read_stored_rows(repository)

    assert len(rows) == 1

    stored = IncidentLogEvidence.model_validate_json(
        rows[0][3]
    )

    assert stored == evidence


def test_concurrent_conflicting_saves(repository, evidence):
    barrier = Barrier(2, timeout=5)

    conflicting = evidence.model_copy(
        update={"incident_id": uuid4()}
    )

    def save_snapshot(snapshot):
        barrier.wait()

        try:
            repository.save(snapshot)
            return "saved", snapshot

        except EvidenceConflictError:
            return "conflict", snapshot

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(save_snapshot, evidence)
        second = executor.submit(save_snapshot, conflicting)

        results = [
            first.result(timeout=10),
            second.result(timeout=10),
        ]

    statuses = [result[0] for result in results]

    assert statuses.count("saved") == 1
    assert statuses.count("conflict") == 1

    rows = read_stored_rows(repository)

    assert len(rows) == 1

    stored = IncidentLogEvidence.model_validate_json(
        rows[0][3]
    )

    winning_snapshot = next(
        snapshot
        for status, snapshot in results
        if status == "saved"
    )

    assert stored == winning_snapshot

def test_get_existing_evidence(repository, evidence):
    repository.save(evidence)

    result = repository.get(evidence.evidence_id)

    assert isinstance(result, IncidentLogEvidence)
    assert result == evidence


def test_get_from_empty_database(repository):
    result = repository.get(uuid4())

    assert result is None


def test_get_unknown_evidence_id(repository, evidence):
    repository.save(evidence)

    result = repository.get(uuid4())

    assert result is None


def test_get_specific_evidence(repository, evidence):
    second_evidence = evidence.model_copy(
        update={"evidence_id": uuid4()}
    )

    repository.save(evidence)
    repository.save(second_evidence)

    assert repository.get(evidence.evidence_id) == evidence
    assert (
        repository.get(second_evidence.evidence_id)
        == second_evidence
    )


def test_get_evidence_after_reopening_repository(
    repository, evidence
):
    repository.save(evidence)

    new_repository = SQLiteEvidenceRepository(
        repository.db_path
    )

    result = new_repository.get(evidence.evidence_id)

    assert result == evidence


def test_get_corrupted_json_raises_repository_error(
    repository, evidence
):
    repository.save(evidence)

    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE evidence_snap
                SET payload = ?
                WHERE evidence_id = ?
                """,
                ("invalid-json", str(evidence.evidence_id)),
            )

    with pytest.raises(RepositoryError) as exc_info:
        repository.get(evidence.evidence_id)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )


def test_get_invalid_model_payload_raises_repository_error(
    repository, evidence
):
    repository.save(evidence)

    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE evidence_snap
                SET payload = ?
                WHERE evidence_id = ?
                """,
                ("{}", str(evidence.evidence_id)),
            )

    with pytest.raises(RepositoryError) as exc_info:
        repository.get(evidence.evidence_id)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )


def test_get_translates_database_error(repository, evidence):
    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute("DROP TABLE evidence_snap")

    with pytest.raises(RepositoryError) as exc_info:
        repository.get(evidence.evidence_id)

    assert isinstance(
        exc_info.value.__cause__,
        sqlite3.Error,
    )

from datetime import timedelta


def test_list_by_incident_returns_existing_evidence(
    repository, evidence
):
    repository.save(evidence)

    result = repository.list_by_incident(evidence.incident_id)

    assert result == [evidence]


def test_list_by_incident_empty_database(repository):
    result = repository.list_by_incident(uuid4())

    assert result == []


def test_list_by_incident_unknown_incident(repository, evidence):
    repository.save(evidence)

    result = repository.list_by_incident(uuid4())

    assert result == []


def test_list_by_incident_returns_multiple_snapshots(
    repository, evidence
):
    second_evidence = evidence.model_copy(
        update={
            "evidence_id": uuid4(),
            "retrieved_at": evidence.retrieved_at
            + timedelta(minutes=10),
        }
    )

    repository.save(evidence)
    repository.save(second_evidence)

    result = repository.list_by_incident(evidence.incident_id)

    assert len(result) == 2
    assert result == [second_evidence, evidence]


def test_list_by_incident_orders_newest_first(
    repository, evidence
):
    older = evidence.model_copy(
        update={
            "evidence_id": uuid4(),
            "retrieved_at": evidence.retrieved_at
            - timedelta(minutes=5),
        }
    )

    newer = evidence.model_copy(
        update={
            "evidence_id": uuid4(),
            "retrieved_at": evidence.retrieved_at
            + timedelta(minutes=5),
        }
    )

    # Deliberately save in non-chronological order.
    repository.save(newer)
    repository.save(older)
    repository.save(evidence)

    result = repository.list_by_incident(evidence.incident_id)

    assert result == [newer, evidence, older]


def test_list_by_incident_excludes_other_incidents(
    repository, evidence
):
    unrelated = evidence.model_copy(
        update={
            "evidence_id": uuid4(),
            "incident_id": uuid4(),
        }
    )

    repository.save(evidence)
    repository.save(unrelated)

    result = repository.list_by_incident(evidence.incident_id)

    assert result == [evidence]


def test_list_by_incident_after_reopening_repository(
    repository, evidence
):
    repository.save(evidence)

    new_repository = SQLiteEvidenceRepository(
        repository.db_path
    )

    result = new_repository.list_by_incident(
        evidence.incident_id
    )

    assert result == [evidence]


@pytest.mark.parametrize(
    "invalid_payload",
    ["invalid-json", "{}"],
)
def test_list_by_incident_invalid_payload(
    repository, evidence, invalid_payload
):
    repository.save(evidence)

    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE evidence_snap
                SET payload = ?
                WHERE evidence_id = ?
                """,
                (invalid_payload, str(evidence.evidence_id)),
            )

    with pytest.raises(RepositoryError) as exc_info:
        repository.list_by_incident(evidence.incident_id)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )


def test_list_by_incident_does_not_return_partial_results(
    repository, evidence
):
    second_evidence = evidence.model_copy(
        update={
            "evidence_id": uuid4(),
            "retrieved_at": evidence.retrieved_at
            - timedelta(minutes=5),
        }
    )

    repository.save(evidence)
    repository.save(second_evidence)

    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE evidence_snap
                SET payload = ?
                WHERE evidence_id = ?
                """,
                ("invalid-json", str(second_evidence.evidence_id)),
            )

    with pytest.raises(RepositoryError):
        repository.list_by_incident(evidence.incident_id)


def test_list_by_incident_translates_database_error(
    repository, evidence
):
    with closing(sqlite3.connect(repository.db_path)) as conn:
        with conn:
            conn.execute("DROP TABLE evidence_snap")

    with pytest.raises(RepositoryError) as exc_info:
        repository.list_by_incident(evidence.incident_id)

    assert isinstance(
        exc_info.value.__cause__,
        sqlite3.Error,
    )