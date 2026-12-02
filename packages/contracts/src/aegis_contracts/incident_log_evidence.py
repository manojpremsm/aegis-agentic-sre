from uuid import UUID,uuid4
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    AwareDatetime,
    AfterValidator,
    Field,
    computed_field,
    model_validator,
    StringConstraints
)

from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_record import LogRecord
from aegis_contracts.validators import normalize_to_utc
from aegis_contracts.retrival_status import RetrivalStatus


class IncidentLogEvidence(BaseModel):

    incident_id: UUID
    query: LogQuery
    evidence_id: UUID = Field(default_factory=uuid4)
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

    retrieval_status : RetrivalStatus = RetrivalStatus.COMPLETED
    retrieval_error : Annotated[str ,StringConstraints(strip_whitespace=True,min_length=1)] | None= None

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

    @model_validator(mode="after")
    def validate_retrieval_status(self) -> Self:

        if self.retrieval_status == RetrivalStatus.COMPLETED:

            if self.retrieval_error is not None:
                raise ValueError(
                    "Completed retrieval must not contain a retrieval error"
                )

        else:

            if self.retrieval_error is None:
                raise ValueError(
                    "Unsuccessful retrieval must contain a retrieval error"
                )

            if self.total_available_count is not None:
                raise ValueError(
                    "Total available count must be unknown "
                    "for unsuccessful retrieval"
                )

            if self.retrieval_status == RetrivalStatus.PARTIAL:

                if self.returned_count == 0:
                    raise ValueError(
                        "Partial retrieval must contain at least one record"
                    )

                if self.is_truncated is False:
                    raise ValueError(
                        "Partial retrieval cannot confirm absence of truncation"
                    )

            elif self.retrieval_status == RetrivalStatus.FAILED:

                if self.returned_count != 0:
                    raise ValueError(
                        "Failed retrieval must not contain any records"
                    )

                if self.is_truncated is not None:
                    raise ValueError(
                        "Truncation status must be unknown for failed retrieval"
                    )

        return self
