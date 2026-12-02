from pathlib import Path
from typing import Annotated, Literal
import yaml
from pydantic import BaseModel, StringConstraints, ValidationError
from aegis_investigator.logs.exceptions import ConfigurationError

class LogSourceConfig(BaseModel):
    type: Literal["local_file"]
    file_path: Path
    service: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1),
    ]
    parser: Literal["plain_text", "json"]


class LogSourcesConfig(BaseModel):
    log_sources: dict[str, LogSourceConfig]


def load_log_sources_config(config_path: Path,) -> LogSourcesConfig:

    try:
        config_path = config_path.resolve()
        with open(config_path,"r",encoding="utf-8") as file:
            data = yaml.safe_load(file)
        config = LogSourcesConfig.model_validate(data)
        for source in config.log_sources.values():
            source.file_path = (config_path.parent / source.file_path).resolve()
        return config
    except (OSError, ValidationError,UnicodeError,yaml.YAMLError)as exc:
        raise ConfigurationError("Error in loading and parsing yaml config ") from exc


