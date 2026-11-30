class EngineError(Exception):
    """Base exception for the engine."""
    pass


class ConfigError(EngineError):
    pass


class ValidationError(EngineError):
    pass


class ExecutionError(EngineError):
    pass


class WriterError(EngineError):
    pass
