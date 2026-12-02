class LogSourceError(Exception):
    """Raised when a log source cannot complete retrieval."""

class RepositoryError(Exception):
    """Raised when the storage operation fails"""

class EvidenceConflictError(RepositoryError):
    """Raised when different evidence content is saved using an existing evidence ID."""