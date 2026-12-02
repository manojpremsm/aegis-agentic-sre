from pydantic import BaseModel,StringConstraints,AwareDatetime,AfterValidator,Field,model_validator
from typing import Annotated,Self
from aegis_contracts.log_level import LogLevel
from aegis_contracts.validators import normalize_to_utc


class LogQuery(BaseModel):


    @model_validator(mode="after")
    def validate_time_window(self) -> Self:
        if self.start_time >= self.end_time:
            raise ValueError("start time should be before end time")

        return self

    source : Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
    service : Annotated[str,StringConstraints(strip_whitespace=True,min_length=1)]
    start_time : Annotated[AwareDatetime,AfterValidator(normalize_to_utc)]
    end_time : Annotated[AwareDatetime,AfterValidator(normalize_to_utc)]
    level : LogLevel | None = None
    search_text : Annotated[str | None,StringConstraints(strip_whitespace=True,min_length=1)] = None
    limit :  Annotated[int,Field(strict=True,ge=1,le=10000)] = 1000


