from pathlib import Path
from aegis_contracts.log_query import LogQuery
from collections.abc import Iterator
from aegis_investigator.logs.model import RawLogEntry
from aegis_investigator.logs.exceptions import LogSourceError

class LocalFileSource:

    def __init__(self,file_path:Path):
        self.file_path = file_path

    def fetch(self,query:LogQuery)->Iterator[RawLogEntry]:
        try:
            with self.file_path.open(mode="r",encoding="utf-8",newline="") as file:

               for line_number,line in enumerate(file,start=1):
                   yield RawLogEntry(source=query.source,
                                     service=query.service,
                                     raw =line,
                                     metadata={"line_number":line_number}
                                     )

        except (OSError,UnicodeError) as exc:
            raise LogSourceError(f"Failed to read log file: {self.file_path}") from exc