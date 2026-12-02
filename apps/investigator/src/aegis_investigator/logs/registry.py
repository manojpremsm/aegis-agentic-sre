from aegis_investigator.logs.config import (
    LogSourceConfig,
    LogSourcesConfig,
)
from aegis_investigator.logs.exceptions import (
    ConfigurationError,
    UnknownLogSourceError,
)
from aegis_investigator.logs.sources.base import LogSource
from aegis_investigator.logs.sources.file_source import LocalFileSource
from aegis_investigator.logs.parsers.base import LogParser
from aegis_investigator.logs.parsers.plain_text import PlainTextParser
from aegis_investigator.logs.parsers.json_parser import JsonParser


class LogSourceRegistry:

    def __init__(self, config: LogSourcesConfig) -> None:
        self.config = config

    def get_config(self, source_id: str) -> LogSourceConfig:
        source_config = self.config.log_sources.get(source_id)

        if source_config is None:
            raise UnknownLogSourceError(
                f"Unknown log source: {source_id}"
            )

        return source_config

    def create_source(self, source_id: str) -> LogSource:
        config = self.get_config(source_id)

        if config.type == "local_file":
            return LocalFileSource(config.file_path)

        raise ConfigurationError(
            f"Unsupported log source type: {config.type}"
        )

    def create_parser(self, source_id: str) -> LogParser:
        config = self.get_config(source_id)

        if config.parser == "plain_text":
            return PlainTextParser()

        if config.parser == "json":
            return JsonParser()

        raise ConfigurationError(
            f"Unsupported parser type: {config.parser}"
        )