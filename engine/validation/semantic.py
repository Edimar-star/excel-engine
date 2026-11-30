from engine.operations import OPERATION_REGISTRY
from engine.exceptions import ValidationError


def validate_semantics(config: dict):
    step_ids = set()

    for output in config["outputs"]:
        for column in output["columns"]:
            for step in column["steps"]:
                step_id = step["id"]
                operation = step["operation"]

                if step_id in step_ids:
                    raise ValidationError(f"Duplicated step id: {step_id}")
                step_ids.add(step_id)

                if operation not in OPERATION_REGISTRY:
                    raise ValidationError(f"Unsupported operation: {operation}")

                _validate_input(step.get("input"), step_ids)


def _validate_input(input_spec, known_steps):
    if input_spec is None:
        return

    if isinstance(input_spec, list):
        for i in input_spec:
            _validate_input(i, known_steps)
        return

    if "step" in input_spec:
        if input_spec["step"] not in known_steps:
            raise ValidationError(
                f"Step '{input_spec['step']}' referenced before definition"
            )
