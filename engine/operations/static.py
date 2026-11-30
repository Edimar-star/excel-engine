from engine.operations.base import BaseOperation
import pandas as pd


class StaticOperation(BaseOperation):
    def execute(self) -> pd.Series:
        value = self.params.get("value")
        length = self.params.get("length")

        if length is None:
            raise ValueError("static operation requires 'length' param")

        return pd.Series([value] * length)
