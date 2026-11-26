from uuid import UUID
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    AwareDatetime,
    AfterValidator,
    Field,
    computed_field,
    model_validator,
)

from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_record import LogRecord
from aegis_contracts.validators import normalize_to_utc


class IncidentLogEvidence(BaseModel):

    incident_id: UUID
    query: LogQuery

    verified_records: list[LogRecord]
    unverified_records: list[LogRecord]

    retrieved_at: Annotated[
        AwareDatetime,
        AfterValidator(normalize_to_utc)
    ]

    total_available_count: Annotated[
        int, Field(strict=True, ge=0)
    ] | None = None

    is_truncated: Annotated[
        bool, Field(strict=True)
    ] | None = None

    @computed_field
    @property
    def verified_count(self) -> int:
        return len(self.verified_records)

    @computed_field
    @property
    def unverified_count(self) -> int:
        return len(self.unverified_records)

    @computed_field
    @property
    def returned_count(self) -> int:
        return self.verified_count + self.unverified_count

    @model_validator(mode="after")
    def validate_retrieval_budget(self) -> Self:

        if self.returned_count > self.query.limit:
            raise ValueError(
                "Returned record count exceeds query limit"
            )

        return self

    @model_validator(mode="after")
    def validate_record_classification(self) -> Self:

        for record in self.verified_records:

            if record.timestamp is None:
                raise ValueError(
                    "Verified records must have a timestamp"
                )

            if not (
                self.query.start_time
                <= record.timestamp
                < self.query.end_time
            ):
                raise ValueError(
                    "Verified record timestamp is outside "
                    "the requested time window"
                )

        for record in self.unverified_records:

            if record.timestamp is not None:
                raise ValueError(
                    "Unverified records must not have a timestamp"
                )

        return self

    @model_validator(mode="after")
    def validate_record_origin(self) -> Self:

        for records in (
            self.verified_records,
            self.unverified_records
        ):
            for record in records:

                if record.source != self.query.source:
                    raise ValueError(
                        "Record source does not match query source"
                    )

                if record.service != self.query.service:
                    raise ValueError(
                        "Record service does not match query service"
                    )

        return self

    @model_validator(mode="after")
    def validate_retrieval_metadata(self) -> Self:

        if self.total_available_count is None:
            return self

        if self.total_available_count < self.returned_count:
            raise ValueError(
                "Total available count cannot be less "
                "than returned count"
            )

        expected_truncation = (
            self.total_available_count > self.returned_count
        )

        if self.is_truncated != expected_truncation:
            raise ValueError(
                "Truncation status is inconsistent "
                "with available and returned counts"
            )

        return self