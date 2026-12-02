from typing import Protocol
from aegis_contracts.incident_log_evidence import IncidentLogEvidence
from uuid import UUID

class EvidenceRepository(Protocol):

    def save(self,evidence:IncidentLogEvidence)->None:
        """
        Persist a snapshot. Identical duplicate saves are no-ops. Conflicting snapshots with the same ID are rejected.
        """
        ...

    def get(self,evidence_id:UUID)->IncidentLogEvidence | None:
        """
        Retrieve a snapshot by its unique evidence ID. Return None if not found.
        """
        ...

    def list_by_incident(self,incident_id:UUID)-> list[IncidentLogEvidence]:
        """
        Retrieve snapshots belonging to an incident, newest first. Return an empty list if none exist.
        """
        ...