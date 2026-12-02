from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from aegis_investigator.logs.config import (
    LogSourceConfig,
    LogSourcesConfig,
    load_log_sources_config,
)
from aegis_investigator.logs.exceptions import (
    ConfigurationError,
    UnknownLogSourceError,
)
from aegis_investigator.logs.registry import LogSourceRegistry
from aegis_investigator.logs.sources.file_source import LocalFileSource
from aegis_investigator.logs.parsers.plain_text import PlainTextParser
from aegis_investigator.logs.parsers.json_parser import JsonParser


# ============================================================
# Fixtures
# ============================================================


@pytest.fixture
def config_data():
    return {
        "log_sources": {
            "payment-logs": {
                "type": "local_file",
                "file_path": "../logs/payment.log",
                "service": "payment-service",
                "parser": "plain_text",
            },
            "authentication-logs": {
                "type": "local_file",
                "file_path": "../logs/auth.json",
                "service": "authentication-service",
                "parser": "json",
            },
        }
    }


@pytest.fixture
def config_file(tmp_path, config_data):
    config_dir = tmp_path / "config"
    config_dir.mkdir()

    file_path = config_dir / "log_sources.yaml"

    file_path.write_text(
        yaml.safe_dump(config_data),
        encoding="utf-8",
    )

    return file_path


@pytest.fixture
def config(config_data):
    return LogSourcesConfig.model_validate(config_data)


@pytest.fixture
def registry(config):
    return LogSourceRegistry(config)


# ============================================================
# Configuration model tests
# ============================================================


def test_valid_source_config():
    config = LogSourceConfig(
        type="local_file",
        file_path="./logs/payment.log",
        service="payment-service",
        parser="plain_text",
    )

    assert config.type == "local_file"
    assert config.file_path == Path("./logs/payment.log")
    assert config.service == "payment-service"
    assert config.parser == "plain_text"


def test_file_path_converted_to_path():
    config = LogSourceConfig(
        type="local_file",
        file_path="./logs/payment.log",
        service="payment-service",
        parser="plain_text",
    )

    assert isinstance(config.file_path, Path)


def test_service_whitespace_is_stripped():
    config = LogSourceConfig(
        type="local_file",
        file_path="./logs/payment.log",
        service="  payment-service  ",
        parser="plain_text",
    )

    assert config.service == "payment-service"


@pytest.mark.parametrize(
    "field,value",
    [
        ("type", "cloudwatch"),
        ("parser", "xml"),
        ("service", ""),
        ("service", "   "),
        ("file_path", None),
    ],
)
def test_invalid_source_configuration(config_data, field, value):
    source_data = config_data["log_sources"]["payment-logs"]
    source_data[field] = value

    with pytest.raises(ValidationError):
        LogSourceConfig.model_validate(source_data)


@pytest.mark.parametrize(
    "field",
    ["type", "file_path", "service", "parser"],
)
def test_missing_required_source_field(config_data, field):
    source_data = config_data["log_sources"]["payment-logs"]
    del source_data[field]

    with pytest.raises(ValidationError):
        LogSourceConfig.model_validate(source_data)


def test_nested_configuration_models(config_data):
    config = LogSourcesConfig.model_validate(config_data)

    assert len(config.log_sources) == 2

    assert isinstance(
        config.log_sources["payment-logs"],
        LogSourceConfig,
    )

    assert isinstance(
        config.log_sources["authentication-logs"],
        LogSourceConfig,
    )


def test_empty_source_configuration():
    config = LogSourcesConfig.model_validate(
        {"log_sources": {}}
    )

    assert config.log_sources == {}


def test_missing_log_sources_field():
    with pytest.raises(ValidationError):
        LogSourcesConfig.model_validate({})


# ============================================================
# YAML configuration loader tests
# ============================================================


def test_load_valid_yaml_configuration(config_file):
    config = load_log_sources_config(config_file)

    assert isinstance(config, LogSourcesConfig)
    assert len(config.log_sources) == 2

    assert (
        config.log_sources["payment-logs"].service
        == "payment-service"
    )

    assert (
        config.log_sources["authentication-logs"].parser
        == "json"
    )


def test_relative_log_paths_are_resolved(config_file):
    config = load_log_sources_config(config_file)

    expected_path = (
        config_file.parent / "../logs/payment.log"
    ).resolve()

    actual_path = config.log_sources["payment-logs"].file_path

    assert actual_path == expected_path
    assert actual_path.is_absolute()


def test_absolute_log_path_is_preserved(tmp_path, config_data):
    absolute_path = (
        tmp_path / "production" / "payment.log"
    ).resolve()

    config_data["log_sources"]["payment-logs"]["file_path"] = (
        str(absolute_path)
    )

    config_file = tmp_path / "config.yaml"

    config_file.write_text(
        yaml.safe_dump(config_data),
        encoding="utf-8",
    )

    config = load_log_sources_config(config_file)

    assert (
        config.log_sources["payment-logs"].file_path
        == absolute_path
    )


def test_relative_paths_independent_of_working_directory(
    config_file,
    tmp_path,
    monkeypatch,
):
    expected_path = (
        config_file.parent / "../logs/payment.log"
    ).resolve()

    another_directory = tmp_path / "another_directory"
    another_directory.mkdir()

    monkeypatch.chdir(another_directory)

    config = load_log_sources_config(config_file)

    assert (
        config.log_sources["payment-logs"].file_path
        == expected_path
    )


def test_missing_log_file_does_not_prevent_configuration_loading(
    config_file,
):
    config = load_log_sources_config(config_file)

    log_path = config.log_sources["payment-logs"].file_path

    assert not log_path.exists()
    assert isinstance(config, LogSourcesConfig)


def test_missing_configuration_file(tmp_path):
    missing_file = tmp_path / "missing.yaml"

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(missing_file)

    assert isinstance(
        exc_info.value.__cause__,
        FileNotFoundError,
    )


def test_malformed_yaml(tmp_path):
    config_file = tmp_path / "invalid.yaml"

    config_file.write_text(
        "log_sources: [invalid, yaml",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(config_file)

    assert isinstance(
        exc_info.value.__cause__,
        yaml.YAMLError,
    )


def test_invalid_configuration_schema(tmp_path):
    config_file = tmp_path / "invalid_schema.yaml"

    config_file.write_text(
        "log_sources: invalid_value",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(config_file)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )


def test_empty_yaml_file(tmp_path):
    config_file = tmp_path / "empty.yaml"
    config_file.write_text("", encoding="utf-8")

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(config_file)

    assert isinstance(
        exc_info.value.__cause__,
        ValidationError,
    )


def test_invalid_file_encoding(tmp_path):
    config_file = tmp_path / "invalid_encoding.yaml"

    config_file.write_bytes(b"\xff\xfe\xff")

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(config_file)

    assert isinstance(
        exc_info.value.__cause__,
        UnicodeError,
    )


def test_unsafe_yaml_object_is_rejected(tmp_path):
    config_file = tmp_path / "unsafe.yaml"

    config_file.write_text(
        "!!python/tuple [1, 2]",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError) as exc_info:
        load_log_sources_config(config_file)

    assert isinstance(
        exc_info.value.__cause__,
        yaml.YAMLError,
    )


# ============================================================
# Source and parser registry tests
# ============================================================


def test_registry_returns_correct_configuration(registry):
    config = registry.get_config("payment-logs")

    assert isinstance(config, LogSourceConfig)
    assert config.service == "payment-service"
    assert config.parser == "plain_text"


def test_registry_returns_original_configuration(registry, config):
    result = registry.get_config("payment-logs")

    assert result is config.log_sources["payment-logs"]


@pytest.mark.parametrize(
    "method_name",
    ["get_config", "create_source", "create_parser"],
)
def test_unknown_source_raises_error(registry, method_name):
    method = getattr(registry, method_name)

    with pytest.raises(UnknownLogSourceError):
        method("unknown-source")


def test_registry_creates_local_file_source(registry):
    source = registry.create_source("payment-logs")

    assert isinstance(source, LocalFileSource)


def test_registry_passes_correct_file_path(registry, config):
    source = registry.create_source("payment-logs")

    expected_path = config.log_sources["payment-logs"].file_path

    assert source.file_path == expected_path


@pytest.mark.parametrize(
    "source_id,expected_parser",
    [
        ("payment-logs", PlainTextParser),
        ("authentication-logs", JsonParser),
    ],
)
def test_registry_creates_correct_parser(
    registry,
    source_id,
    expected_parser,
):
    parser = registry.create_parser(source_id)

    assert isinstance(parser, expected_parser)


def test_registry_creates_independent_source_instances(registry):
    first = registry.create_source("payment-logs")
    second = registry.create_source("payment-logs")

    assert first is not second
    assert first.file_path == second.file_path


def test_registry_creates_independent_parser_instances(registry):
    first = registry.create_parser("payment-logs")
    second = registry.create_parser("payment-logs")

    assert first is not second


def test_unsupported_source_type_defensive_check(config):
    config.log_sources["payment-logs"].type = "unsupported"

    registry = LogSourceRegistry(config)

    with pytest.raises(ConfigurationError):
        registry.create_source("payment-logs")


def test_unsupported_parser_type_defensive_check(config):
    config.log_sources["payment-logs"].parser = "unsupported"

    registry = LogSourceRegistry(config)

    with pytest.raises(ConfigurationError):
        registry.create_parser("payment-logs")


def test_empty_registry():
    config = LogSourcesConfig(log_sources={})
    registry = LogSourceRegistry(config)

    with pytest.raises(UnknownLogSourceError):
        registry.get_config("payment-logs")


# ============================================================
# Configuration and registry integration tests
# ============================================================


@pytest.mark.parametrize(
    "source_id,expected_parser",
    [
        ("payment-logs", PlainTextParser),
        ("authentication-logs", JsonParser),
    ],
)
def test_yaml_to_source_and_parser_integration(
    config_file,
    source_id,
    expected_parser,
):
    config = load_log_sources_config(config_file)
    registry = LogSourceRegistry(config)

    source = registry.create_source(source_id)
    parser = registry.create_parser(source_id)

    assert isinstance(source, LocalFileSource)
    assert isinstance(parser, expected_parser)
    assert source.file_path.is_absolute()

    assert (
        source.file_path
        == config.log_sources[source_id].file_path
    )