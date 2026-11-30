from engine.loader.source_registry import SourceRegistry, SourceRegistryError
from typing import List, Dict, Self
import pandas as pd



class DatasetFilterError(Exception):
    pass


class DatasetFilterExecutor:
    """
    Applies dataset-level filters defined in the DSL configuration.
    """

    def __init__(self, source_registry: SourceRegistry):
        self._registry: SourceRegistry = source_registry

    def apply_filters(self: Self, filters_config: List[Dict]) -> None:
        """
        Apply all dataset filters in order.

        Args:
            filters_config: Parsed YAML 'filters' section

        Raises:
            DatasetFilterError
        """

        if not filters_config:
            return

        for filter_cfg in filters_config:
            self._apply_single_filter(filter_cfg)

    def _apply_single_filter(self: Self, filter_cfg: Dict) -> None:
        """
        Apply a single dataset-level filter.
        """

        filter_id       : str = filter_cfg.get("id", "<unknown>")
        source_alias    : str = filter_cfg.get("source")
        condition       : str = filter_cfg.get("condition")

        if not source_alias or not condition:
            raise DatasetFilterError(
                f"Filter '{filter_id}' must define 'source' and 'condition'"
            )

        try:
            df: pd.DataFrame = self._registry.get_source(source_alias)
        except SourceRegistryError as exc:
            raise DatasetFilterError(
                f"Filter '{filter_id}' references unknown source '{source_alias}'"
            ) from exc

        try:
            mask: pd.Series = self._evaluate_condition(df, condition)
        except Exception as exc:
            raise DatasetFilterError(
                f"Failed to evaluate condition for filter '{filter_id}': {condition}"
            ) from exc

        if not isinstance(mask, pd.Series) or mask.dtype != bool:
            raise DatasetFilterError(
                f"Condition for filter '{filter_id}' did not return a boolean mask"
            )

        # Apply filter in-place
        filtered_df: pd.DataFrame               = df.loc[mask].reset_index(drop=True)
        self._registry._sources[source_alias]   = filtered_df

    @staticmethod
    def _evaluate_condition(df: pd.DataFrame, condition: str) -> pd.Series:
        """
        Safely evaluate a condition expression against a DataFrame.

        The condition is evaluated in the context of DataFrame columns.

        Example:
            condition: "status == 'ACTIVE' and amount > 0"
        """

        # pandas.eval is safer and faster than eval
        return df.eval(condition, engine="python")