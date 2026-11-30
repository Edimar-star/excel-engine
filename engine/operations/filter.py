from engine.operations.base import BaseOperation, OperationError
from functools import reduce
import pandas as pd
import operator


OPERATORS = {
    "equals": lambda s, v: s == v,
    "not_equals": lambda s, v: s != v,
    "in": lambda s, v: s.isin(v),
    "not_in": lambda s, v: ~s.isin(v),
    "gt": lambda s, v: s > v,
    "gte": lambda s, v: s >= v,
    "lt": lambda s, v: s < v,
    "lte": lambda s, v: s <= v,
    "contains": lambda s, v: s.astype(str).str.contains(v, regex=False),
}


class FilterOperation(BaseOperation):
    """
    Applies one or more filtering conditions to a DataFrame.
    """

    def execute(self) -> pd.DataFrame:
        df: pd.DataFrame = self.input_data

        if not isinstance(df, pd.DataFrame):
            raise OperationError("filter operation requires a DataFrame input")

        conditions = self.params.get("conditions")
        logic = self.params.get("logic", "and").lower()

        if not conditions or not isinstance(conditions, list):
            raise OperationError("filter requires a list of 'conditions'")

        if logic not in {"and", "or"}:
            raise OperationError("filter.logic must be 'and' or 'or'")

        masks = []

        for cond in conditions:
            column = cond.get("column")
            operator_name = cond.get("operator")
            value = cond.get("value")

            if column not in df.columns:
                raise OperationError(f"Filter column not found: {column}")

            if operator_name not in OPERATORS:
                raise OperationError(f"Unsupported filter operator: {operator_name}")

            mask = OPERATORS[operator_name](df[column], value)
            masks.append(mask)

        combine = operator.and_ if logic == "and" else operator.or_
        final_mask = reduce(combine, masks)

        return df.loc[final_mask].reset_index(drop=True)
