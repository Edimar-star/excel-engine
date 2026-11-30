from engine.validation.validator import validate_config
from engine.helpers.explain import explain_plan
import json
import yaml
import sys


def main(config_path: str):
    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    validate_config(config)

    output_plans = []
    for output in config["outputs"]:
        plan = explain_plan(output)
        output_plans.append(plan)

    print(json.dumps(output_plans, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
