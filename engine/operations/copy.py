from engine.operations.base import BaseOperation
import pandas as pd


class CopyOperation(BaseOperation):
    def execute(self) -> pd.Series:
        if not isinstance(self.input_data, pd.Series):
            raise TypeError("copy operation expects a pandas Series")

        return self.input_data.copy()
