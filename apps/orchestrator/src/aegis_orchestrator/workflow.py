import uuid
import httpx

from pydantic import ValidationError
from json import JSONDecodeError

from aegis_orchestrator import (
    InvestigationStatus,
    InvestigationResult,
    fetch_incident_summary,
    fetch_incident_events,
    fetch_incident_evidence,
)

from aegis_orchestrator.agents.severity_agent import analyze_severity


def investigate_incident(
    incident_id: uuid.UUID,
    base_url: str,
    client: httpx.Client,
) -> InvestigationResult:

    summary = None
    events = None
    assessment = None
    evidence = None

    try:
        summary = fetch_incident_summary(
            incident_id=incident_id,
            base_url=base_url,
            client=client,
        )

        events = fetch_incident_events(
            incident_id=incident_id,
            base_url=base_url,
            client=client,
        )

        assessment = analyze_severity(summary=summary)

        evidence = fetch_incident_evidence(
            incident_id=incident_id,
            base_url=base_url,
            client=client,
        )

    except httpx.HTTPError:
        return InvestigationResult(
            incident_id=incident_id,
            status=InvestigationStatus.FAILED,
            summary=summary,
            severity_assessment=assessment,
            events=events,
            log_evidence=evidence,
            error="Investigator service unavailable",
        )

    except (ValidationError, JSONDecodeError):
        return InvestigationResult(
            incident_id=incident_id,
            status=InvestigationStatus.FAILED,
            summary=summary,
            severity_assessment=assessment,
            events=events,
            log_evidence=evidence,
            error="Invalid response from Investigator service",
        )

    return InvestigationResult(
        incident_id=incident_id,
        status=InvestigationStatus.COMPLETED,
        summary=summary,
        severity_assessment=assessment,
        events=events,
        log_evidence=evidence,
        error=None,
    )