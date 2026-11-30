from engine.operations.base import BaseOperation, OperationError
import pandas as pd


class DateTimeFormatOperation(BaseOperation):
    def execute(self) -> pd.Series:
        series = self.input_data

        input_fmt = self.params.get("input_format")
        output_fmt = self.params.get("output_format")

        if not input_fmt or not output_fmt:
            raise OperationError("datetime_format requires input_format and output_format")

        return pd.to_datetime(series, format=input_fmt, errors="coerce").dt.strftime(output_fmt)
