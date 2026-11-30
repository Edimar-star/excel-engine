from engine.operations.base import BaseOperation, OperationError
import pandas as pd


class RegexExtractOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data
        pattern = self.params.get("pattern")
        group = self.params.get("group", 0)

        if not pattern:
            raise OperationError("regex_extract requires 'pattern'")

        return series.astype(str).str.extract(pattern)[group]
