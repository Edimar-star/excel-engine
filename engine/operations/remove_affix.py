from engine.operations.base import BaseOperation
import pandas as pd


class RemoveAffixOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data.astype(str)

        prefix = self.params.get("prefix")
        suffix = self.params.get("suffix")

        if prefix:
            series = series.str.removeprefix(prefix)
        if suffix:
            series = series.str.removesuffix(suffix)

        return series
