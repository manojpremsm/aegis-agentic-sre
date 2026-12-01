from uuid import UUID
from datetime import datetime,timezone
from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_record import LogRecord
from aegis_contracts.incident_log_evidence import IncidentLogEvidence
from aegis_contracts.retrival_status import RetrivalStatus
from aegis_investigator.logs.sources.base import LogSource
from aegis_investigator.logs.parsers.base import LogParser
from aegis_investigator.logs.exceptions import LogSourceError

class LogRetrievalService:

    def __init__(self,source: LogSource,parser: LogParser,):
        self.source = source
        self.parser = parser

    def retrieve(
                    self,
                    incident_id: UUID,
                    query: LogQuery,
                ) -> IncidentLogEvidence:

        verified_records: list[LogRecord] = []
        unverified_records: list[LogRecord] = []

        retrieval_status = RetrivalStatus.COMPLETED
        retrieval_error = None
        observed_count = 0

        try:
            for entry in self.source.fetch(query):

                record = self.parser.parse(entry)

                # Time window filtering
                if record.timestamp is not None:
                    if not (
                        query.start_time
                        <= record.timestamp
                        < query.end_time
                    ):
                        continue

                # Severity filtering
                if query.level is not None:
                    if record.level != query.level:
                        continue

                # Case-insensitive message filtering
                if query.search_text is not None:
                    if query.search_text.casefold() not in record.message.casefold():
                        continue

                # Count all matching candidates
                observed_count += 1

                # Enforce retention budget
                retained_count = (
                    len(verified_records)
                    + len(unverified_records)
                )

                if retained_count >= query.limit:
                    continue

                # Classify evidence
                if record.timestamp is None:
                    unverified_records.append(record)
                else:
                    verified_records.append(record)

        except LogSourceError:
            retrieval_error = "Log source retrieval failed"

        # Calculate returned count regardless of source failure
        returned_count = (
            len(verified_records)
            + len(unverified_records)
        )

        # Determine retrieval metadata
        if retrieval_error is None:

            retrieval_status = RetrivalStatus.COMPLETED
            total_available_count = observed_count
            is_truncated = observed_count > returned_count

        else:

            total_available_count = None

            if returned_count == 0:
                retrieval_status = RetrivalStatus.FAILED
                is_truncated = None

            else:
                retrieval_status = RetrivalStatus.PARTIAL
                is_truncated = (
                    True if observed_count > returned_count else None
                )

        # Construct the final response once
        return IncidentLogEvidence(
            incident_id=incident_id,
            query=query,
            verified_records=verified_records,
            unverified_records=unverified_records,
            retrieved_at=datetime.now(timezone.utc),
            total_available_count=total_available_count,
            is_truncated=is_truncated,
            retrieval_status=retrieval_status,
            retrieval_error=retrieval_error,
        )