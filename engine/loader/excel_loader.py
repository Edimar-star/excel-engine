from typing import Dict, Any, Optional
from pathlib import Path
import pandas as pd


class ExcelLoaderError(Exception):
    pass


class ExcelLoader:
    """
    Loads Excel sources defined in the config and exposes them
    as DataFrames indexed by alias.

    All row/column indexes are 0-based.
    """

    def __init__(self, sources_config: Dict[str, Any]):
        self.sources_config = sources_config or {}

    def load(self) -> Dict[str, pd.DataFrame]:
        datasets: Dict[str, pd.DataFrame] = {}

        for alias, source in self.sources_config.items():
            datasets[alias] = self._load_source(alias, source)

        return datasets

    # -------------------------
    # Internal helpers
    # -------------------------
    def _load_source(self, alias: str, source: Dict[str, Any]) -> pd.DataFrame:
        try:
            file_path = source["file"]
            sheet = source["sheet"]
        except KeyError as exc:
            raise ExcelLoaderError(
                f"Source '{alias}' must define 'file' and 'sheet'"
            ) from exc

        return self.load_excel(
            file_path=file_path,
            sheet=sheet,
            header_row=source.get("header_row", 0),
            start_row=source.get("start_row"),
            start_col=source.get("start_col", 0),
        )

    def load_excel(
        self,
        file_path: str,
        sheet: str,
        header_row: int = 0,
        start_row: Optional[int] = None,
        start_col: int = 0,
    ) -> pd.DataFrame:
        """
        Load an Excel sheet into a DataFrame using explicit header
        and data offsets (supports subheaders).

        All indexes are 0-based.
        """

        path = Path(file_path)
        if not path.exists():
            raise ExcelLoaderError(f"Excel file not found: {file_path}")

        try:
            df = pd.read_excel(
                path,
                sheet_name=sheet,
                header=header_row,
                engine="openpyxl",
            )
        except Exception as exc:
            raise ExcelLoaderError(
                f"Failed to read Excel file '{file_path}', sheet '{sheet}'"
            ) from exc

        # Slice rows AFTER header
        if start_row is not None:
            if start_row < header_row:
                raise ExcelLoaderError(
                    f"start_row ({start_row}) cannot be before header_row ({header_row})"
                )

            df = df.iloc[start_row - header_row :]

        # Slice columns
        if start_col > 0:
            df = df.iloc[:, start_col:]

        # Normalize
        df = df.reset_index(drop=True)
        df.columns = df.columns.astype(str).str.strip()

        return df
