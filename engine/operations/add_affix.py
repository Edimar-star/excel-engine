from engine.operations.base import BaseOperation
import pandas as pd


class AddAffixOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data.astype(str)

        prefix = self.params.get("prefix", "")
        suffix = self.params.get("suffix", "")

        return prefix + series + suffix
