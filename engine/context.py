from typing import Dict
import pandas as pd


class ExecutionContext:
    """
    Runtime execution context.
    Holds all loaded datasets and intermediate step outputs.
    """

    def __init__(self, datasets: Dict[str, pd.DataFrame]):
        self.datasets = datasets
        self.steps: Dict[str, pd.Series] = {}

    # -------------------------
    # Dataset access
    # -------------------------
    def get_dataset(self, alias: str) -> pd.DataFrame:
        if alias not in self.datasets:
            raise KeyError(f"Dataset alias '{alias}' not found")
        return self.datasets[alias]

    # -------------------------
    # Step results
    # -------------------------
    def set_step_result(self, step_id: str, value: pd.Series):
        self.steps[step_id] = value

    def get_step_result(self, step_id: str) -> pd.Series:
        if step_id not in self.steps:
            raise KeyError(f"Step '{step_id}' has not been executed")
        return self.steps[step_id]

    def has_step(self, step_id: str) -> bool:
        return step_id in self.steps
