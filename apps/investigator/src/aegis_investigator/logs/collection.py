from aegis_investigator.logs.service import LogRetrievalService
from aegis_investigator.logs.repositories.base import EvidenceRepository
from uuid import UUID
from aegis_contracts.log_query import LogQuery
from aegis_contracts.incident_log_evidence import IncidentLogEvidence

class EvidenceCollectionService:

    def __init__(self,retrieval_service: LogRetrievalService,repository: EvidenceRepository,) -> None:

        self.retrival_service = retrieval_service
        self.repository_service = repository

    def collect(self,incident_id:UUID,query:LogQuery)->IncidentLogEvidence:

        retrived_evidence = self.retrival_service.retrieve(incident_id,query)
        self.repository_service.save(retrived_evidence)

        return retrived_evidence

