class LogSourceError(Exception):
    """Raised when a log source cannot complete retrieval."""

class RepositoryError(Exception):
    """Raised when the storage operation fails"""

class EvidenceConflictError(RepositoryError):
    """Raised when different evidence content is saved using an existing evidence ID."""

class ConfigurationError(Exception):
    """Raised when there is a config or os error in yaml loading """

class UnknownLogSourceError(Exception):
    """Raised when a requested log source is not registered."""

class LogServiceMismatchError(Exception):
    """Raised when the requested service does not matchthe configured log source service."""