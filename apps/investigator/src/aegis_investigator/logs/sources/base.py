from typing import Protocol
from aegis_contracts.log_query import LogQuery
from collections.abc import Iterator
from aegis_investigator.logs.model import RawLogEntry


class LogSource(Protocol):

    def fetch(self, query: LogQuery) -> Iterator[RawLogEntry]:
        """Retrieve raw log entries incrementally.

        Preserve relevant provider metadata.

        Empty iteration indicates successful retrieval
        with no matching records.

        Raises:
            LogSourceError: If retrieval fails, including
                failures during iteration.
        """
        ...