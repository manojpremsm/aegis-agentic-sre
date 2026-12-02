from dataclasses import dataclass,field
from pydantic import JsonValue

@dataclass(frozen=True,slots=True)
class RawLogEntry:
    source:str
    service:str
    raw:str
    metadata:dict[str,JsonValue] = field(default_factory=dict)
