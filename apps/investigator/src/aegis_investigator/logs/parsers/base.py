from typing import Protocol

from aegis_contracts.log_record import LogRecord
from aegis_investigator.logs.model import RawLogEntry


class LogParser(Protocol):

    def parse(self, entry: RawLogEntry) -> LogRecord:
        """Normalize a raw log entry into a standard LogRecord.

        Perform best-effort parsing and preserve the original
        raw content and source provenance.

        Record expected parsing issues without discarding
        malformed log entries.

        Return a normalized LogRecord containing the
        available information.
        """
        ...