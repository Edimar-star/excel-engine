from engine.loader.excel_loader import load_excel, ExcelLoaderError
import pandas as pd


class SourceRegistryError(Exception):
    pass


class SourceRegistry:
    """
    Central registry for all data sources defined in the DSL.
    """

    def __init__(self):
        self._sources: dict[str, pd.DataFrame] = {}

    def register_sources(self, sources_config: dict) -> None:
        """
        Register all sources defined in the YAML config.

        Args:
            sources_config: Parsed YAML 'sources' section

        Raises:
            SourceRegistryError
        """

        for source_id, cfg in sources_config.items():
            alias = cfg.get("alias")

            if not alias:
                raise SourceRegistryError(
                    f"Source '{source_id}' is missing required field 'alias'"
                )

            if alias in self._sources:
                raise SourceRegistryError(
                    f"Duplicate source alias detected: '{alias}'"
                )

            try:
                df = load_excel(
                    file_path=cfg["file"],
                    sheet=cfg["sheet"],
                    start_row=cfg.get("start_row", 1),
                    start_col=cfg.get("start_col", 1),
                    header=cfg.get("header", True),
                )
            except ExcelLoaderError as exc:
                raise SourceRegistryError(
                    f"Failed to load source '{source_id}' (alias '{alias}')"
                ) from exc

            self._sources[alias] = df

    def get_source(self, alias: str) -> pd.DataFrame:
        """
        Retrieve a registered source by alias.
        """

        if alias not in self._sources:
            raise SourceRegistryError(f"Unknown source alias: '{alias}'")

        return self._sources[alias]

    def get_column(self, reference: str) -> pd.Series:
        """
        Retrieve a column using canonical reference: <alias>.<column>

        Args:
            reference: Canonical column reference

        Returns:
            pd.Series
        """

        try:
            alias, column = reference.split(".", 1)
        except ValueError:
            raise SourceRegistryError(
                f"Invalid column reference format: '{reference}'. "
                "Expected '<alias>.<column>'"
            )

        df = self.get_source(alias)

        if column not in df.columns:
            raise SourceRegistryError(
                f"Column '{column}' not found in source '{alias}'"
            )

        return df[column]

    def list_sources(self) -> dict[str, pd.DataFrame]:
        """
        Returns all registered sources (read-only usage).
        """
        return dict(self._sources)
