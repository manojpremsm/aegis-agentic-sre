from enum import Enum

class LogLevel(str,Enum):

     TRACE = "TRACE"
     DEBUG = "DEBUG"
     INFO = "INFO"
     WARNING = "WARNING"
     ERROR = "ERROR"
     FATAL = "FATAL"
     UNKNOWN = "UNKNOWN"
