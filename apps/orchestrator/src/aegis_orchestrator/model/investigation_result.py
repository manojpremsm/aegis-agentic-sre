from enum import Enum
from uuid import UUID

from pydantic import BaseModel

from aegis_contracts import IncidentSummary, IncidentEvent
from aegis_orchestrator import SeverityAssessment
from aegis_contracts.incident_log_evidence import IncidentLogEvidence


class InvestigationStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class InvestigationResult(BaseModel):
    incident_id: UUID
    status: InvestigationStatus
    summary: IncidentSummary | None = None
    severity_assessment: SeverityAssessment | None = None
    events: list[IncidentEvent] | None = None
    log_evidence: list[IncidentLogEvidence] | None = None
    error: str | None = None