from engine.exceptions import ValidationError
from typing import Dict, Any, List


def _describe_input(input_spec):
    if input_spec is None:
        return None

    if isinstance(input_spec, list):
        return [_describe_input(i) for i in input_spec]

    if "dataset" in input_spec:
        return {
            "type": "dataset",
            "dataset": input_spec["dataset"],
            "column": input_spec.get("column"),
        }

    if "step" in input_spec:
        return {
            "type": "step",
            "step": input_spec["step"],
        }

    raise ValidationError(f"Invalid input spec: {input_spec}")



def explain_plan(output: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build a dry-run execution plan without executing any operation.
    """
    if not output or "columns" not in output:
        raise ValidationError("Invalid config: output.columns missing")

    known_steps = set()
    plan_columns: List[Dict[str, Any]] = []
    output_name = output.get("name", "output")

    for column in output["columns"]:
        column_name = column["name"]
        steps_plan = []

        for step in column.get("steps", []):
            step_id = step["id"]
            operation = step["operation"]
            input_spec = step.get("input")

            steps_plan.append(
                {
                    "id": step_id,
                    "operation": operation,
                    "input": _describe_input(input_spec),
                }
            )

            known_steps.add(step_id)

        plan_columns.append(
            {
                "name": column_name,
                "steps": steps_plan,
            }
        )

    return {
        "name": output_name,
        "columns": plan_columns
    }