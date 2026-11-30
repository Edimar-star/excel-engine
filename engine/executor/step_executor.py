from engine.operations.base import BaseOperation
from engine.operations import OPERATION_REGISTRY
from engine.exceptions import ExecutionError
from engine.context import ExecutionContext
from typing import Dict, Union, Any
import pandas as pd
import logging

logger = logging.getLogger("excel_engine")

class StepExecutionError(Exception):
    pass


class StepExecutor:
    """
    Executes a single transformation step.
    """

    def __init__(self, context: ExecutionContext):
        self.context = context

    def execute(self, step: Dict[str, Any], column_name: str = "") -> pd.Series:
        step_id = step["id"]
        operation_name = step["operation"]
        params = step.get("params", {})

        try:
            input_data = self._resolve_input(step.get("input"))

            if operation_name not in OPERATION_REGISTRY:
                raise StepExecutionError(f"Unsupported operation '{operation_name}'")

            operation_cls = OPERATION_REGISTRY[operation_name]
            operation: BaseOperation = operation_cls(
                step_id=step_id,
                input_data=input_data,
                params=params,
            )

            result = operation.execute()
            self.context.set_step_result(step_id, result)

            logger.info(
                "step executed",
                extra={
                    "step": step_id,
                    "column": column_name,
                    "operation": operation_name
                },
            )

            return result
        
        except Exception as exc:
            logger.error(
                "step failed",
                extra={
                    "step": step_id,
                    "column": column_name,
                    "operation": operation_name
                },
            )
            raise ExecutionError(
                f"Failed step '{step_id}' in column '{column_name}'"
            ) from exc


    # -------------------------
    # Input resolution
    # -------------------------
    def _resolve_input(self, input_spec):
        if input_spec is None:
            return None

        # Multiple inputs (for compute, etc.)
        if isinstance(input_spec, list):
            return [self._resolve_input(i) for i in input_spec]

        # Reference to previous step
        if "step" in input_spec:
            return self.context.get_step_result(input_spec["step"])

        # Reference to dataset column
        if "dataset" in input_spec:
            return self._resolve_dataset_input(input_spec)

        raise StepExecutionError(f"Invalid input spec: {input_spec}")
    

    def _resolve_dataset_input(
        self,
        input_spec: Dict[str, Any],
    ) -> Union[pd.DataFrame, pd.Series]:
        dataset_name = input_spec["dataset"]

        df = self.context.get_dataset(dataset_name)

        # ----------------------------------
        # Column slicing (0-based)
        # ----------------------------------
        start_col = input_spec.get("start_col")
        if start_col is not None:
            df = df.iloc[:, start_col:]

        # ----------------------------------
        # Dataset-level input (no column)
        # ----------------------------------
        if "column" not in input_spec:
            # Row slicing for dataset
            start_row = input_spec.get("start_row")
            if start_row is not None:
                df = df.iloc[start_row:]

            return df.reset_index(drop=True)

        # ----------------------------------
        # Column-level input
        # ----------------------------------
        column_name = input_spec["column"]

        if column_name not in df.columns:
            raise StepExecutionError(
                f"Column '{column_name}' not found in dataset '{dataset_name}'"
            )

        series = df[column_name]

        # Row slicing (0-based)
        start_row = input_spec.get("start_row")
        if start_row is not None:
            series = series.iloc[start_row:]

        return series.reset_index(drop=True)

