import uuid
import httpx

from pydantic import TypeAdapter

from aegis_contracts import IncidentSummary, IncidentEvent
from aegis_contracts.incident_log_evidence import IncidentLogEvidence


def fetch_incident_summary(incident_id: uuid.UUID,base_url: str,client: httpx.Client,) -> IncidentSummary:

    response = client.get(
        f"{base_url}/v1/incidents/{incident_id}/summary"
    )
    response.raise_for_status()

    return IncidentSummary.model_validate(response.json())


def fetch_incident_events(incident_id: uuid.UUID,base_url: str,client: httpx.Client,) -> list[IncidentEvent]:

    response = client.get(
        f"{base_url}/v1/incidents/{incident_id}/events"
    )
    response.raise_for_status()

    payload = response.json()

    return TypeAdapter(list[IncidentEvent]).validate_python(payload)


def fetch_incident_evidence(incident_id: uuid.UUID,base_url: str,client: httpx.Client,) -> list[IncidentLogEvidence]:

    response = client.get(
        f"{base_url}/v1/incidents/{incident_id}/evidence"
    )
    response.raise_for_status()

    payload = response.json()

    return TypeAdapter(list[IncidentLogEvidence]).validate_python(payload)