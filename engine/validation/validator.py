from engine.validation.schema import validate_schema
from engine.validation.semantic import validate_semantics


def validate_config(config: dict):
    validate_schema(config)
    validate_semantics(config)
