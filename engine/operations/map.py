from engine.operations.base import BaseOperation
import pandas as pd


class MapOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data
        mapping = self.params.get("mapping", {})
        default = self.params.get("default")
        case_insensitive = self.params.get("case_insensitive", False)

        if case_insensitive:
            mapping = {str(k).lower(): v for k, v in mapping.items()}
            series = series.astype(str).str.lower()

        result = series.map(mapping)
        if default is not None:
            result = result.fillna(default)

        return result
