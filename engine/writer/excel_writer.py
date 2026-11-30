from __future__ import annotations
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.utils import range_boundaries, get_column_letter
from openpyxl.worksheet.table import Table
from engine.exceptions import WriterError
from openpyxl import load_workbook
from pathlib import Path
import pandas as pd
import shutil


class ExcelWriter:
    """
    Responsible for writing a fully materialized output DataFrame
    into an Excel file, handling templates and write modes.
    """

    def __init__(self, output_config: dict):
        self.output_config = output_config

        self.template = output_config.get("template")
        self.target = output_config.get("target")

        if not self.target:
            raise WriterError("Output target configuration is required")

        self.output_path = Path(self.target["path"])
        self.sheet_name = self.target.get("sheet", "Output")
        self.write_mode = self.target.get("write_mode", "overwrite")

        if self.write_mode not in {"overwrite", "append"}:
            raise WriterError(f"Invalid write_mode: {self.write_mode}")

        if self.template and self.write_mode == "append":
            raise WriterError("template cannot be used with write_mode=append")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def write(self, df: pd.DataFrame) -> None:
        if self.write_mode == "overwrite":
            self._write_overwrite(df)
        elif self.write_mode == "append":
            self._write_append(df)

    # ------------------------------------------------------------------
    # Overwrite mode
    # ------------------------------------------------------------------

    def _write_overwrite(self, df: pd.DataFrame) -> None:
        if self.template:
            self._write_using_template(df)
        else:
            self._write_standard(df, mode="w", replace_sheet=True)

    # ------------------------------------------------------------------
    # Append mode
    # ------------------------------------------------------------------

    def _write_append(self, df: pd.DataFrame) -> None:
        if not self.output_path.exists():
            raise WriterError(
                f"Cannot append to non-existing file: {self.output_path}"
            )

        self._write_standard(df, mode="a", replace_sheet=False)

    # ------------------------------------------------------------------
    # Template-based writing (values only)
    # ------------------------------------------------------------------

    def _write_using_template(self, df: pd.DataFrame) -> None:
        """
        Copy template and write ONLY values into it,
        letting Excel propagate formatting (tables, styles, CF).
        """

        self._prepare_from_template()

        wb = load_workbook(self.output_path)
        sheet_name = self.template.get("sheet", self.sheet_name)

        if sheet_name not in wb.sheetnames:
            raise WriterError(f"Template sheet not found: {sheet_name}")

        ws = wb[sheet_name]

        # All indexes are 0-based in config
        start_row = self.template.get("start_row", 0)
        start_col = self.template.get("start_col", 0)

        # --------------------------------------------------
        # 1. Insert rows so Excel propagates formatting
        # --------------------------------------------------
        num_rows = len(df)

        if num_rows > 1:
            ws.insert_rows(start_row + 2, amount=num_rows - 1)

        self._extend_table_range(ws, num_rows=num_rows)

        # --------------------------------------------------
        # 2. Write ONLY values
        # --------------------------------------------------
        for r_offset, row in enumerate(df.itertuples(index=False)):
            excel_row = start_row + r_offset + 1  # to 1-based
            for c_offset, value in enumerate(row):
                excel_col = start_col + c_offset + 1
                ws.cell(row=excel_row, column=excel_col, value=value)

        wb.save(self.output_path)


    # ------------------------------------------------------------------
    # Standard writing (pandas)
    # ------------------------------------------------------------------

    def _write_standard(self, df: pd.DataFrame, mode: str = "w", replace_sheet: bool = True) -> None:
        self._ensure_parent_dir()

        writer_kwargs = {
            "engine": "openpyxl",
            "mode": mode,
        }
        if mode == "a":
            writer_kwargs["if_sheet_exists"] = "replace" if replace_sheet else "overlay"

        with pd.ExcelWriter(self.output_path, **writer_kwargs) as writer:
            df.to_excel(
                writer,
                sheet_name=self.sheet_name,
                index=False,
                header=True,
                startrow=0,
                startcol=0,
            )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _extend_table_range(
        self,
        ws,
        num_rows: int,
    ) -> None:
        """
        Safely extend an existing Excel Table vertically.

        Keeps original header and column boundaries intact.
        """

        if not ws.tables:
            return  # Sheet has no tables

        # Best practice: one table per sheet
        table: Table = next(iter(ws.tables.values()))

        # Parse existing table range
        min_col, min_row, max_col, max_row = range_boundaries(table.ref)

        # Extend only the bottom
        new_max_row = min_row + num_rows

        table.ref = f"{table.ref.split(':')[0]}:{self._cell(max_col, new_max_row)}"

    def _cell(self, col: int, row: int) -> str:
        return f"{get_column_letter(col)}{row}"

    def _prepare_from_template(self) -> None:
        template_path = Path(self.template["path"])
        if not template_path.exists():
            raise WriterError(f"Template file not found: {template_path}")

        self._ensure_parent_dir()
        shutil.copy(template_path, self.output_path)

    def _ensure_parent_dir(self) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

    def _get_or_create_sheet(self, wb) -> Worksheet:
        if self.sheet_name in wb.sheetnames:
            return wb[self.sheet_name]
        return wb.create_sheet(self.sheet_name)
