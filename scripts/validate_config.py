from engine.validation.schema import validate_schema
from engine.validation.semantic import validate_semantics
from engine.validation.validator import validate_config
import yaml
import sys


def main(config_path: str, semantic_only: bool = False):
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if semantic_only:
        validate_semantics(config)
    else:
        validate_config(config)
    return config


if __name__ == "__main__":
    main(sys.argv[1])