from engine.operations.base import BaseOperation, OperationError
from engine.helpers.safe_eval import safe_eval_expression
import pandas as pd


class ComputeOperation(BaseOperation):
    def execute(self) -> pd.Series:
        if not isinstance(self.input_data, list):
            raise OperationError("compute operation expects list of Series")

        context = {}
        for idx, series in enumerate(self.input_data):
            context[f"arg{idx}"] = series

        expression = self.params.get("expression")
        if not expression:
            raise OperationError("compute operation requires 'expression'")

        try:
            return safe_eval_expression(expression, context)
        except Exception as exc:
            raise OperationError(f"Failed to evaluate expression: {expression}") from exc