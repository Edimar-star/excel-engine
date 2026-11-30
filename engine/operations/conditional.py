from engine.operations.base import BaseOperation, OperationError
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

                # arg0 representa el valor de la serie
                mask = pd.eval(
                    expr,
                    local_dict={"arg0": series},
                    engine="python",
                )

                mask = mask & ~assigned
                result.loc[mask] = rule["then"]
                assigned |= mask

            elif "else" in rule:
                result.loc[~assigned] = rule["else"]

        return result
