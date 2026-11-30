from engine.operations.base import BaseOperation, OperationError
import pandas as pd


class LookupOperation(BaseOperation):
    def execute(self) -> pd.Series:
        base_series = self.input_data
        lookup_df = self.params.get("lookup_df")
        key = self.params.get("key")
        value = self.params.get("value")

        if lookup_df is None or not key or not value:
            raise OperationError("lookup requires lookup_df, key, and value")

        merged = pd.DataFrame({key: base_series}).merge(
            lookup_df[[key, value]],
            on=key,
            how=self.params.get("how", "left"),
        )

        return merged[value]
