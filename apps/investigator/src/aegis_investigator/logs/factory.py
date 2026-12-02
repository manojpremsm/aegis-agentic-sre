from aegis_contracts.log_query import LogQuery
from aegis_investigator.logs.registry import LogSourceRegistry
from aegis_investigator.logs.repositories.base import EvidenceRepository
from aegis_investigator.logs.service import LogRetrievalService
from aegis_investigator.logs.collection import EvidenceCollectionService
from aegis_investigator.logs.exceptions import LogServiceMismatchError


def create_collection_service(
    query: LogQuery,
    registry: LogSourceRegistry,
    repository: EvidenceRepository,
) -> EvidenceCollectionService:

    source_config = registry.get_config(query.source)

    if source_config.service != query.service:
        raise LogServiceMismatchError(
            f"Service '{query.service}' does not match "
            f"the configured service '{source_config.service}' "
            f"for source '{query.source}'"
        )

    source = registry.create_source(query.source)
    parser = registry.create_parser(query.source)

    retrieval_service = LogRetrievalService(
        source=source,
        parser=parser,
    )

    collection_service = EvidenceCollectionService(
        retrieval_service=retrieval_service,
        repository=repository,
    )

    return collection_service