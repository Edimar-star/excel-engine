from engine.operations.base import BaseOperation, OperationError
from engine.helpers.safe_eval import safe_eval_expression
import pandas as pd


class ConditionalOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data
        rules = self.params.get("rules")

        if not rules:
            raise OperationError("conditional operation requires 'rules'")

        result = pd.Series(index=series.index, dtype="object")
        assigned = pd.Series(False, index=series.index)

        for rule in rules:
            if "when" in rule:
                expr = rule["when"]
                try:
                    mask = safe_eval_expression(expr, {"arg0": series})
                except Exception as exc:
                    raise OperationError(f"Invalid conditional expression: {expr}") from exc

                mask = mask & ~assigned
                result.loc[mask] = rule["then"]
                assigned |= mask

            elif "else" in rule:
                result.loc[~assigned] = rule["else"]

        return result