from enum import Enum

class RetrivalStatus(str,Enum):

    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
