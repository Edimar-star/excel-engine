from engine.executor.pipeline_executor import PipelineExecutor
from engine.validation.validator import validate_config
from engine.helpers.logging import configure_logging
from engine.writer.excel_writer import ExcelWriter
from engine.loader.excel_loader import ExcelLoader
import yaml
import sys


def main(config_path: str, dry_run: bool = False):
    configure_logging("INFO")
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    validate_config(config)

    if dry_run:
        return [PipelineExecutor({}, output).explain() for output in config["outputs"]]

    loader = ExcelLoader(config["sources"])
    datasets = loader.load()

    results = []
    for output in config["outputs"]:
        executor = PipelineExecutor(datasets, output)
        result_df = executor.execute()

        writer = ExcelWriter(output_config=output)
        writer.write(result_df)
        results.append(result_df)
    return results


if __name__ == "__main__":
    main(sys.argv[1])