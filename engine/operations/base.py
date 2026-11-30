from abc import ABC, abstractmethod
from typing import Any, Dict
import pandas as pd


class OperationError(Exception):
    pass


class BaseOperation(ABC):
    """
    Base contract for all DSL operations.
    """

    def __init__(self, step_id: str, input_data: Any, params: Dict):
        self.step_id = step_id
        self.input_data = input_data
        self.params = params or {}

    @abstractmethod
    def execute(self) -> pd.Series:
        """
        Execute the operation and return a pandas Series.
        """
        raise NotImplementedError
