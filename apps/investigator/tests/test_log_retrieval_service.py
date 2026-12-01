from datetime import datetime, timezone
from uuid import uuid4
import pytest
from aegis_contracts.log_query import LogQuery
from aegis_contracts.log_level import LogLevel

from aegis_investigator.logs.sources.file_source import (LocalFileSource,)
from collections.abc import Iterator

from aegis_contracts.log_query import LogQuery
from aegis_contracts.retrival_status import RetrivalStatus
from aegis_investigator.logs.model import RawLogEntry
from aegis_investigator.logs.exceptions import LogSourceError
from aegis_investigator.logs.service import LogRetrievalService
from aegis_investigator.logs.parsers.plain_text import PlainTextParser


def test_retrieve_log_evidence(tmp_path):

    log_file = tmp_path / "payment.log"

    log_file.write_text(
        "2026-11-28T08:55:00Z INFO Service started\n"
        "2026-11-28T09:05:00Z INFO Request received\n"
        "2026-11-28T09:10:00Z ERROR Database timeout\n"
        "2026-11-28T09:15:00Z WARNING High latency\n"
        "ERROR Connection pool exhausted\n"
        "2026-11-28T09:30:00Z ERROR Request failed\n"
        "2026-11-28T10:00:00Z ERROR Service unavailable\n"
        "2026-11-28T10:05:00Z INFO Service recovered\n",
        encoding="utf-8",
    )

    query = LogQuery(
        source="local-payments",
        service="payment-service",
        start_time=datetime(
            2026, 11, 28, 9, 0, tzinfo=timezone.utc
        ),
        end_time=datetime(
            2026, 11, 28, 10, 0, tzinfo=timezone.utc
        ),
        level=LogLevel.ERROR,
        limit=100,
    )

    service = LogRetrievalService(
        source=LocalFileSource(log_file),
        parser=PlainTextParser(),
    )

    incident_id = uuid4()

    evidence = service.retrieve(
        incident_id=incident_id,
        query=query,
    )

    assert evidence.incident_id == incident_id
    assert evidence.query == query

    assert evidence.verified_count == 2
    assert evidence.unverified_count == 1
    assert evidence.returned_count == 3

    assert evidence.total_available_count == 3
    assert evidence.is_truncated is False

    assert [
        record.message
        for record in evidence.verified_records
    ] == [
        "Database timeout",
        "Request failed",
    ]

    assert (
        evidence.unverified_records[0].message
        == "Connection pool exhausted"
    )

def test_retention_limit(tmp_path):
    log_file = tmp_path / "payment.log"
    log_file.write_text(
            "2026-11-28T09:00:00Z INFO Service started\n"
            "2026-11-28T09:05:00Z ERROR Request received\n"
            "2026-11-28T09:10:00Z ERROR Database timeout\n"
            "2026-11-28T09:10:00Z ERROR Database timeout\n"
            "2026-11-28T09:10:00Z ERROR Database timeout\n",

            encoding="utf-8",
        )

    query = LogQuery(source="payment-log",service="payment-service",
                     start_time=datetime(
                    2026, 11, 28, 9, 0, tzinfo=timezone.utc
                    ),
                    end_time=datetime(
                        2026, 11, 28, 10, 0, tzinfo=timezone.utc
                    ),
                    level=LogLevel.ERROR,
                    limit=2,)

    service = LogRetrievalService(
            source=LocalFileSource(log_file),
            parser=PlainTextParser(),
        )
    incident_id = uuid4()
    evidence = service.retrieve(incident_id=incident_id,query=query)

    assert len(evidence.verified_records)+len(evidence.unverified_records)==2
    assert evidence.total_available_count == 4
    assert evidence.is_truncated == True


@pytest.mark.parametrize(
    "raw, level, search_text, limit, expected_verified, "
    "expected_unverified, expected_total, expected_truncated",
    [
        # Exact retention limit
        (
            "2026-11-28T09:10:00Z ERROR Failed\n" * 3,
            LogLevel.ERROR, None, 3,
            3, 0, 3, False,
        ),

        # Empty log file
        (
            "",
            None, None, 10,
            0, 0, 0, False,
        ),

        # No matching records
        (
            "2026-11-28T08:30:00Z ERROR Failed\n"
            "2026-11-28T10:30:00Z ERROR Failed\n",
            None, None, 10,
            0, 0, 0, False,
        ),

        # Case-insensitive search
        (
            "2026-11-28T09:10:00Z ERROR Database failed\n"
            "2026-11-28T09:20:00Z ERROR DATABASE timeout\n"
            "2026-11-28T09:30:00Z ERROR database unavailable\n"
            "2026-11-28T09:40:00Z ERROR Network failed\n",
            None, "DATABASE", 10,
            3, 0, 3, False,
        ),

        # Combined filters
        (
            "2026-11-28T08:30:00Z ERROR Database failed\n"
            "2026-11-28T09:10:00Z INFO Database connected\n"
            "2026-11-28T09:20:00Z ERROR Network failed\n"
            "2026-11-28T09:30:00Z ERROR Database failed\n",
            LogLevel.ERROR, "database", 10,
            1, 0, 1, False,
        ),

        # Time window boundaries
        (
            "2026-11-28T08:59:59Z ERROR Failed\n"
            "2026-11-28T09:00:00Z ERROR Failed\n"
            "2026-11-28T09:59:59Z ERROR Failed\n"
            "2026-11-28T10:00:00Z ERROR Failed\n",
            None, None, 10,
            2, 0, 2, False,
        ),

        # Shared retention budget
        (
            "2026-11-28T09:10:00Z ERROR Failed\n"
            "ERROR Connection failed\n"
            "2026-11-28T09:20:00Z ERROR Timeout\n"
            "ERROR Database unavailable\n"
            "2026-11-28T09:30:00Z ERROR Failed\n",
            LogLevel.ERROR, None, 3,
            2, 1, 5, True,
        ),

        # Only unverified records
        (
            "ERROR Connection failed\n"
            "ERROR Database unavailable\n",
            LogLevel.ERROR, None, 10,
            0, 2, 2, False,
        ),

        # Unverified records must also satisfy filters
        (
            "ERROR Database failed\n"
            "INFO Database connected\n"
            "ERROR Network failed\n",
            LogLevel.ERROR, "database", 10,
            0, 1, 1, False,
        ),
    ],
    ids=[
        "exact_retention_limit",
        "empty_source",
        "no_matching_records",
        "case_insensitive_search",
        "combined_filters",
        "time_window_boundaries",
        "shared_retention_budget",
        "only_unverified_records",
        "unverified_record_filtering",
    ],
)
def test_retrieval_scenarios(
    tmp_path,
    raw,
    level,
    search_text,
    limit,
    expected_verified,
    expected_unverified,
    expected_total,
    expected_truncated,
):
    log_file = tmp_path / "payment.log"
    log_file.write_text(raw, encoding="utf-8")

    query = LogQuery(
        source="payment-log",
        service="payment-service",
        start_time=datetime(
            2026, 11, 28, 9, 0, tzinfo=timezone.utc
        ),
        end_time=datetime(
            2026, 11, 28, 10, 0, tzinfo=timezone.utc
        ),
        level=level,
        search_text=search_text,
        limit=limit,
    )

    service = LogRetrievalService(
        source=LocalFileSource(log_file),
        parser=PlainTextParser(),
    )

    incident_id = uuid4()

    evidence = service.retrieve(
        incident_id=incident_id,
        query=query,
    )

    assert evidence.incident_id == incident_id
    assert evidence.query == query

    assert evidence.verified_count == expected_verified
    assert evidence.unverified_count == expected_unverified

    assert evidence.returned_count == (
        expected_verified + expected_unverified
    )

    assert evidence.total_available_count == expected_total
    assert evidence.is_truncated is expected_truncated

    for record in evidence.verified_records:
        assert query.start_time <= record.timestamp < query.end_time

    for record in evidence.unverified_records:
        assert record.timestamp is None

    for record in (
        evidence.verified_records + evidence.unverified_records
    ):
        if level is not None:
            assert record.level is level

        if search_text is not None:
            assert search_text.casefold() in record.message.casefold()

class FailingLogSource:

    def __init__(self, lines: list[str]):
        self.lines = lines

    def fetch(self, query: LogQuery) -> Iterator[RawLogEntry]:

        for line in self.lines:
            yield RawLogEntry(
                source=query.source,
                service=query.service,
                raw=line,
            )

        raise LogSourceError("Simulated source failure")

from uuid import uuid4

import pytest


@pytest.mark.parametrize(
    (
        "lines",
        "limit",
        "expected_status",
        "expected_verified",
        "expected_unverified",
        "expected_truncated",
    ),
    [
        pytest.param(
            [],
            5,
            RetrivalStatus.FAILED,
            0,
            0,
            None,
            id="failure-before-first-record",
        ),
        pytest.param(
            [
                "2026-11-25T09:15:00Z INFO Service started",
            ],
            5,
            RetrivalStatus.FAILED,
            0,
            0,
            None,
            id="failure-after-non-matching-records",
        ),
        pytest.param(
            [
                "2026-11-25T09:15:00Z ERROR Connection failed",
            ],
            5,
            RetrivalStatus.PARTIAL,
            1,
            0,
            None,
            id="partial-below-retention-limit",
        ),
        pytest.param(
            [
                "2026-11-25T09:15:00Z ERROR Connection failed",
                "2026-11-25T09:16:00Z ERROR Request failed",
            ],
            2,
            RetrivalStatus.PARTIAL,
            2,
            0,
            None,
            id="partial-at-retention-limit",
        ),
        pytest.param(
            [
                "2026-11-25T09:15:00Z ERROR Connection failed",
                "2026-11-25T09:16:00Z ERROR Request failed",
                "2026-11-25T09:17:00Z ERROR Database unavailable",
            ],
            2,
            RetrivalStatus.PARTIAL,
            2,
            0,
            True,
            id="partial-above-retention-limit",
        ),
        pytest.param(
            [
                "ERROR Database connection failed",
            ],
            5,
            RetrivalStatus.PARTIAL,
            0,
            1,
            None,
            id="partial-unverified-evidence",
        ),
    ],
)
def test_retrieve_source_failure(
    lines,
    limit,
    expected_status,
    expected_verified,
    expected_unverified,
    expected_truncated,
):
    query = LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
        level=LogLevel.ERROR,
        limit=limit,
    )

    incident_id = uuid4()

    service = LogRetrievalService(
        source=FailingLogSource(lines),
        parser=PlainTextParser(),
    )

    evidence = service.retrieve(incident_id, query)

    assert evidence.incident_id == incident_id
    assert evidence.query == query

    assert evidence.retrieval_status == expected_status
    assert evidence.verified_count == expected_verified
    assert evidence.unverified_count == expected_unverified

    assert evidence.returned_count == (
        expected_verified + expected_unverified
    )

    assert evidence.total_available_count is None
    assert evidence.is_truncated is expected_truncated

    assert evidence.retrieval_error == (
        "Log source retrieval failed"
    )
class ImmediatelyFailingLogSource:

    def fetch(self, query: LogQuery) -> Iterator[RawLogEntry]:
        raise LogSourceError("Connection unavailable")

def test_retrieve_immediate_source_failure():

    query = LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
    )

    service = LogRetrievalService(
        source=ImmediatelyFailingLogSource(),
        parser=PlainTextParser(),
    )

    evidence = service.retrieve(uuid4(), query)

    assert evidence.retrieval_status == RetrivalStatus.FAILED
    assert evidence.returned_count == 0
    assert evidence.total_available_count is None
    assert evidence.is_truncated is None
    assert evidence.retrieval_error == "Log source retrieval failed"

class BrokenParser:

    def parse(self, entry: RawLogEntry):
        raise RuntimeError("Unexpected parser error")

def test_retrieve_does_not_swallow_parser_errors():

    query = LogQuery(
        source="payment-logs",
        service="payment-service",
        start_time="2026-11-25T09:00:00Z",
        end_time="2026-11-25T09:30:00Z",
    )

    source = FailingLogSource(
        [
            "2026-11-25T09:15:00Z ERROR Connection failed",
        ]
    )

    service = LogRetrievalService(
        source=source,
        parser=BrokenParser(),
    )

    with pytest.raises(
        RuntimeError,
        match="Unexpected parser error",
    ):
        service.retrieve(uuid4(), query)