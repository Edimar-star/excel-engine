from engine.operations.base import BaseOperation, OperationError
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
            return pd.eval(expression, local_dict=context, engine="python")
        except Exception as exc:
            raise OperationError(f"Failed to evaluate expression: {expression}") from exc
