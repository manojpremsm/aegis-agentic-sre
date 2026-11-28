from datetime import datetime, timezone

from aegis_contracts.log_query import LogQuery
from aegis_investigator.logs.sources.file_source import LocalFileSource
from collections.abc import Iterator
from inspect import getgeneratorstate

from aegis_investigator.logs.exceptions import LogSourceError
from aegis_investigator.logs.model import RawLogEntry


import pytest

@pytest.fixture
def query() -> LogQuery:
    return LogQuery(
        source="local-payments",
        service="payment-service",
        start_time=datetime(
            2026, 11, 28, 9, 0, tzinfo=timezone.utc
        ),
        end_time=datetime(
            2026, 11, 28, 10, 0, tzinfo=timezone.utc
        ),
    )

@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_fetch_preserves_line_endings(tmp_path, newline,query):
    log_file = tmp_path / "payment.log"

    raw = f"ERROR Connection failed{newline}"

    log_file.write_text(
        raw,
        encoding="utf-8",
        newline=""
    )

    source = LocalFileSource(file_path=log_file)


    records = list(source.fetch(query))

    assert records[0].raw == raw

def test_fetch_empty_file(tmp_path, query):
    log_file = tmp_path / "empty.log"
    log_file.touch()

    source = LocalFileSource(file_path=log_file)

    assert list(source.fetch(query)) == []

def test_fetch_nonexistent_file(tmp_path, query):
    log_file = tmp_path / "nonexistent.log"

    source = LocalFileSource(file_path=log_file)

    with pytest.raises(LogSourceError) as exc_info:
        list(source.fetch(query))

    assert isinstance(
        exc_info.value.__cause__,
        FileNotFoundError
    )

def test_fetch_invalid_encoding(tmp_path, query):
    log_file = tmp_path / "invalid.log"
    log_file.write_bytes(b"\xff\xfe\xff")

    source = LocalFileSource(file_path=log_file)

    with pytest.raises(LogSourceError) as exc_info:
        list(source.fetch(query))

    assert isinstance(
        exc_info.value.__cause__,
        UnicodeDecodeError
    )

def test_fetch_returns_iterator(tmp_path, query):
    log_file = tmp_path / "payment.log"

    log_file.write_text(
        "Log 1\nLog 2\n",
        encoding="utf-8",
        newline=""
    )

    source = LocalFileSource(file_path=log_file)
    records = source.fetch(query)

    assert isinstance(records, Iterator)
    assert getgeneratorstate(records) == "GEN_CREATED"

    try:
        first_record = next(records)

        assert isinstance(first_record, RawLogEntry)
        assert first_record.raw == "Log 1\n"
        assert getgeneratorstate(records) == "GEN_SUSPENDED"

        second_record = next(records)

        assert second_record.raw == "Log 2\n"

        with pytest.raises(StopIteration):
            next(records)

        assert getgeneratorstate(records) == "GEN_CLOSED"
    finally:
        records.close()

def test_fetch_closes_file_on_early_termination(
    tmp_path, query, monkeypatch
):
    log_file = tmp_path / "payment.log"

    log_file.write_text(
        "Log 1\nLog 2\n",
        encoding="utf-8"
    )

    file_handle = log_file.open(
        mode="r",
        encoding="utf-8",
        newline=""
    )

    monkeypatch.setattr(
        type(log_file),
        "open",
        lambda *args, **kwargs: file_handle
    )

    source = LocalFileSource(file_path=log_file)
    records = source.fetch(query)

    try:
        next(records)
        assert not file_handle.closed
    finally:
        records.close()

    assert file_handle.closed