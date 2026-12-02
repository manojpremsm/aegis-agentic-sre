import sqlite3
from aegis_investigator.logs.exceptions import RepositoryError
from pathlib import Path
from aegis_contracts.incident_log_evidence import IncidentLogEvidence
from aegis_investigator.logs.exceptions import EvidenceConflictError
from pydantic import ValidationError
import uuid

def initialize_database(db_path:str)->None:

    conn = None
    try:
        conn =  sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute(''' CREATE TABLE IF NOT EXISTS  evidence_snap (
                                    evidence_id TEXT NOT NULL PRIMARY KEY,
                                    incident_id TEXT NOT NULL,
                                    retrieved_at TEXT NOT NULL,
                                    payload TEXT NOT NULL
                                    )'''
                       )
        cursor.execute('''CREATE INDEX IF NOT EXISTS index_evidence ON evidence_snap(incident_id,retrieved_at)''')
        conn.commit()
    except sqlite3.Error as exc:
        raise RepositoryError("Failed to initialize evidence database") from exc
    finally:
        if conn is not None:
            conn.close()


class SQLiteEvidenceRepository:

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        initialize_database(self.db_path)

    def save(self, evidence: IncidentLogEvidence) -> None:
        conn = None

        try:
            conn = sqlite3.connect(self.db_path)

            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO evidence_snap (
                        evidence_id,
                        incident_id,
                        retrieved_at,
                        payload
                    )
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(evidence_id) DO NOTHING
                    """,
                    (
                        str(evidence.evidence_id),
                        str(evidence.incident_id),
                        evidence.retrieved_at.isoformat(
                            timespec="microseconds"
                        ),
                        evidence.model_dump_json(),
                    ),
                )

                if cursor.rowcount == 0:
                    data_row = conn.execute(
                        """
                        SELECT payload
                        FROM evidence_snap
                        WHERE evidence_id = ?
                        """,
                        (str(evidence.evidence_id),),
                    ).fetchone()

                    if data_row is None:
                        raise RepositoryError("Existing evidence snapshot could not be retrieved")

                    try:
                        stored_evidence = (IncidentLogEvidence.model_validate_json(data_row[0]))
                    except ValidationError as exc:
                        raise RepositoryError("Stored evidence snapshot is invalid" ) from exc

                    if stored_evidence != evidence:
                        raise EvidenceConflictError(
                            "Different evidence content already exists "
                            "for this evidence ID"
                        )

        except sqlite3.Error as exc:
            raise RepositoryError("Failed to save evidence snapshot") from exc

        finally:
            if conn is not None:
                conn.close()

    def get(self,evidence_id:uuid.UUID)->IncidentLogEvidence | None:
        conn = None
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            data_row = cursor.execute("""

                        SELECT payload
                        FROM evidence_snap
                        WHERE evidence_id = ?
                        """,
                        (str(evidence_id),),).fetchone()
            if data_row is None:
                return None

            try:
                stored_evidence = (IncidentLogEvidence.model_validate_json(data_row[0]))
                return stored_evidence
            except ValidationError as exc:
                raise RepositoryError("Stored evidence snapshot is invalid" ) from exc
        except sqlite3.Error as exc:
                    raise RepositoryError("failed to retrive the evidence") from exc

        finally:
            if conn is not None:
                conn.close()

    def list_by_incident(self, incident_id: uuid.UUID)-> list[IncidentLogEvidence]:
        conn = None
        try:
                    conn = sqlite3.connect(self.db_path)
                    cursor = conn.cursor()
                    data_rows = cursor.execute("""

                                SELECT payload
                                FROM evidence_snap
                                WHERE incident_id = ?
                                ORDER BY retrieved_at DESC
                                """,
                                (str(incident_id),),).fetchall()
                    try:

                        stored_evidence = [IncidentLogEvidence.model_validate_json(row[0]) for row in data_rows ]
                        return stored_evidence

                    except ValidationError as exc:
                        raise RepositoryError("Stored evidence snapshot is invalid" ) from exc
        except sqlite3.Error as exc:
                    raise RepositoryError(f"failed to retrive the evidence for the incident_id {incident_id}") from exc

        finally:
            if conn is not None:
                conn.close()

