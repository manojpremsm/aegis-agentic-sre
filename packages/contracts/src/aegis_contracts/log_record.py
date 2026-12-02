from pydantic import BaseModel,AwareDatetime,AfterValidator,StringConstraints,JsonValue,Field,computed_field,model_validator
from typing import Annotated,Self
from aegis_contracts.validators import normalize_to_utc
from aegis_contracts.log_level import LogLevel

class LogRecord(BaseModel):
    @computed_field
    @property
    def is_complete(self) -> bool:
        return not self.parsing_issues

    @model_validator(mode="after")
    def track_parsing_issues(self) -> Self:

        if self.timestamp is None:
            if "missing_timestamp" not in self.parsing_issues:
                self.parsing_issues.append("missing_timestamp")

        return self

    timestamp:Annotated[AwareDatetime | None,AfterValidator(normalize_to_utc)] = None
    source : Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
    service : Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
    level : LogLevel
    message : Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
    raw : Annotated[str,StringConstraints(min_length=1)]
    trace_id : Annotated[str  ,StringConstraints(strip_whitespace=True,min_length=1)] | None = None
    attributes: dict[str, JsonValue] = Field(default_factory=dict)
    parsing_issues: list[str] = Field(default_factory=list)


