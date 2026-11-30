from engine.helpers.explain import explain_plan
from engine.executor.column_executor import ColumnExecutor
from engine.exceptions import ExecutionError
from engine.context import ExecutionContext
import pandas as pd
import logging

logger = logging.getLogger("excel_engine")

class PipelineExecutor:
    """
    Executes the full pipeline and produces the final output DataFrame.
    """

    def __init__(self, datasets: dict, output_config: dict):
        self.output_config = output_config
        self.context = ExecutionContext(datasets)
        self.column_executor = ColumnExecutor(self.context)

    def explain(self) -> dict:
        return explain_plan(self.output_config)

    def execute(self) -> pd.DataFrame:
        logger.info(
            "pipeline started",
            extra={
                "step": "-", 
                "column": "-", 
                "operation": "-"
            },
        )
        
        df = pd.DataFrame()
        
        for column in self.output_config["columns"]:
            col_name = column["name"]
            try:
                df[col_name] = self.column_executor.execute(column, column_name=col_name)
            except Exception as exc:
                raise ExecutionError(
                    f"Failed to build column '{col_name}'"
                ) from exc
            
        logger.info(
            "pipeline finished",
            extra={
                "step": "-", 
                "column": "-", 
                "operation": "-"
            },
        )

        return df
