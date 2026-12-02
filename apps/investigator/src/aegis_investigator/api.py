import os
import sqlite3
import uuid

from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request

from aegis_contracts import IncidentEvent, IncidentSummary, LogQuery
from aegis_contracts.incident_log_evidence import IncidentLogEvidence

from aegis_investigator import (
    initialize_database,
    insert_event,
    get_events_by_incident_id,
    aggregate_events,
)

from aegis_investigator.logs.config import (
    LogSourcesConfig,
    load_log_sources_config,
)
from aegis_investigator.logs.registry import LogSourceRegistry
from aegis_investigator.logs.factory import create_collection_service
from aegis_investigator.logs.repositories.sqlite_repository import (
    SQLiteEvidenceRepository,
)
from aegis_investigator.logs.exceptions import (
    UnknownLogSourceError,
    LogServiceMismatchError,
    EvidenceConflictError,
    RepositoryError,
)


db_path = os.getenv("AEGIS_DB_PATH", "aegis_events.db")


# ============================================================
# Application lifecycle
# ============================================================


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Initialize event storage
    initialize_database(db_path)

    # Load log source configuration
    config_path = os.getenv("AEGIS_LOG_CONFIG_PATH")

    if config_path:
        config = load_log_sources_config(Path(config_path))
    else:
        config = LogSourcesConfig(log_sources={})

    # Initialize reusable dependencies
    app.state.registry = LogSourceRegistry(config)

    app.state.evidence_repository = SQLiteEvidenceRepository(
        db_path
    )

    yield


app = FastAPI(lifespan=lifespan)


# ============================================================
# Health endpoint
# ============================================================


@app.get("/health")
async def health():
    return {"status": "healthy"}


# ============================================================
# Incident event endpoints
# ============================================================


@app.post("/v1/events")
def receive_event(event_data: IncidentEvent):
    try:
        insert_event(db_path, event_data)

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Event storage temporarily unavailable",
        ) from exc

    return {
        "event_id": event_data.event_id,
        "status": "received",
    }


@app.get(
    "/v1/incidents/{incident_id}/events",
    response_model=list[IncidentEvent],
)
def get_incident_events(incident_id: uuid.UUID):
    try:
        return get_events_by_incident_id(
            db_path,
            incident_id,
        )

    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Event storage temporarily unavailable",
        ) from exc


@app.get(
    "/v1/incidents/{incident_id}/summary",
    response_model=IncidentSummary,
)
def get_incident_summary(incident_id: uuid.UUID):
    try:
        events = get_events_by_incident_id(
            db_path,
            incident_id,
        )

        return aggregate_events(
            incident_id=incident_id,
            events=events,
        )

    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Event storage temporarily unavailable",
        ) from exc


# ============================================================
# Evidence collection endpoint
# ============================================================


@app.post(
    "/v1/incidents/{incident_id}/evidence",
    response_model=IncidentLogEvidence,
    status_code=201,
)
def collect_evidence(
    incident_id: uuid.UUID,
    query: LogQuery,
    request: Request,
) -> IncidentLogEvidence:

    try:
        collection_service = create_collection_service(
            query=query,
            registry=request.app.state.registry,
            repository=request.app.state.evidence_repository,
        )

        return collection_service.collect(
            incident_id,
            query,
        )

    except UnknownLogSourceError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except LogServiceMismatchError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except EvidenceConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail="Conflicting evidence snapshot",
        ) from exc

    except RepositoryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Evidence storage temporarily unavailable",
        ) from exc


# ============================================================
# Evidence retrieval endpoints
# ============================================================


@app.get(
    "/v1/evidence/{evidence_id}",
    response_model=IncidentLogEvidence,
)
def get_evidence(
    evidence_id: uuid.UUID,
    request: Request,
) -> IncidentLogEvidence:

    try:
        repository = request.app.state.evidence_repository

        evidence = repository.get(evidence_id)

        if evidence is None:
            raise HTTPException(
                status_code=404,
                detail="Evidence snapshot not found",
            )

        return evidence

    except RepositoryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Evidence storage temporarily unavailable",
        ) from exc


@app.get(
    "/v1/incidents/{incident_id}/evidence",
    response_model=list[IncidentLogEvidence],
)
def list_evidence(
    incident_id: uuid.UUID,
    request: Request,
) -> list[IncidentLogEvidence]:

    try:
        repository = request.app.state.evidence_repository

        return repository.list_by_incident(incident_id)

    except RepositoryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Evidence storage temporarily unavailable",
        ) from exc