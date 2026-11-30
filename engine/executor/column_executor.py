from engine.executor.step_executor import StepExecutor
from engine.context import ExecutionContext
from typing import Dict, Any
import pandas as pd
import logging

logger = logging.getLogger("excel_engine")

class ColumnExecutionError(Exception):
    pass


class ColumnExecutor:
    """
    Executes all transformation steps for a single output column.
    """

    def __init__(self, context: ExecutionContext):
        self.context = context
        self.step_executor = StepExecutor(context)

    def execute(self, column_config: Dict[str, Any], column_name: str = "") -> pd.Series:
        column_name = column_config.get("name", "")
        steps = column_config.get("steps")

        logger.info(
            "column start",
            extra={
                "step": "-", 
                "column": column_name, 
                "operation": "-"
            },
        )

        if not steps:
            raise ColumnExecutionError("Column has no steps defined")

        last_result = None

        for step in steps:
            last_result = self.step_executor.execute(step, column_name=column_name)

        logger.info(
            "column finished",
            extra={
                "step": "-", 
                "column": column_name, 
                "operation": "-"
            },
        )

        return last_result
