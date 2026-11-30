from pathlib import Path
import pandas as pd
import pytest

from engine.exceptions import ExecutionError
from engine.executor.pipeline_executor import PipelineExecutor
from engine.helpers.logging import configure_logging
from engine.helpers.safe_eval import UnsafeExpressionError, safe_eval_expression
from engine.validation.validator import validate_config
from engine.writer.excel_writer import ExcelWriter


def _sample_config(output_path: str = "output.xlsx") -> dict:
    return {
        "sources": {},
        "outputs": [
            {
                "name": "sales_report",
                "target": {
                    "path": output_path,
                    "sheet": "Output",
                    "write_mode": "overwrite",
                },
                "columns": [
                    {
                        "name": "customer_id",
                        "steps": [
                            {
                                "id": "s1",
                                "operation": "copy",
                                "input": {"dataset": "main_data", "column": "CustomerID"},
                            }
                        ],
                    },
                    {
                        "name": "country",
                        "steps": [
                            {
                                "id": "s2",
                                "operation": "copy",
                                "input": {"dataset": "main_data", "column": "CountryCode"},
                            },
                            {
                                "id": "s3",
                                "operation": "map",
                                "input": {"step": "s2"},
                                "params": {
                                    "mapping": {"co": "Colombia", "us": "United States"},
                                    "case_insensitive": True,
                                },
                            },
                        ],
                    },
                    {
                        "name": "order_date",
                        "steps": [
                            {
                                "id": "s4",
                                "operation": "copy",
                                "input": {"dataset": "main_data", "column": "OrderDate"},
                            },
                            {
                                "id": "s5",
                                "operation": "datetime_format",
                                "input": {"step": "s4"},
                                "params": {"input_format": "%Y-%m-%d", "output_format": "%d/%m/%Y"},
                            },
                        ],
                    },
                    {
                        "name": "total_with_tax",
                        "steps": [
                            {
                                "id": "s6",
                                "operation": "copy",
                                "input": {"dataset": "main_data", "column": "Amount"},
                            },
                            {
                                "id": "s7",
                                "operation": "compute",
                                "input": [{"step": "s6"}],
                                "params": {"expression": "arg0 * 1.1"},
                            },
                        ],
                    },
                    {
                        "name": "revenue_category",
                        "steps": [
                            {
                                "id": "s8",
                                "operation": "conditional",
                                "input": {"step": "s6"},
                                "params": {
                                    "rules": [
                                        {"when": "arg0 >= 1000", "then": "HIGH"},
                                        {"when": "arg0 >= 500", "then": "MEDIUM"},
                                        {"else": "LOW"},
                                    ]
                                },
                            }
                        ],
                    },
                    {
                        "name": "source_system",
                        "steps": [
                            {
                                "id": "s9",
                                "operation": "static",
                                "params": {"value": "ERP", "length": 3},
                            }
                        ],
                    },
                ],
            }
        ],
    }


def test_full_pipeline_execution_and_writer(tmp_path: Path):
    main_df = pd.DataFrame({
        "CustomerID": [1, 2, 3],
        "CountryCode": ["CO", "US", "co"],
        "OrderDate": ["2025-01-01", "2025-01-05", "2025-01-10"],
        "Amount": [1200, 600, 100],
    })
    out_file = tmp_path / "result.xlsx"
    config = _sample_config(str(out_file))

    configure_logging("INFO")
    validate_config(config)

    output_cfg = config["outputs"][0]
    executor = PipelineExecutor({"main_data": main_df}, output_cfg)
    plan = executor.explain()
    assert plan["name"] == "sales_report"

    result = executor.execute()
    assert result["customer_id"].tolist() == [1, 2, 3]
    assert result["country"].tolist() == ["Colombia", "United States", "Colombia"]
    assert result["order_date"].tolist() == ["01/01/2025", "05/01/2025", "10/01/2025"]
    assert result["revenue_category"].tolist() == ["HIGH", "MEDIUM", "LOW"]
    assert result["source_system"].tolist() == ["ERP", "ERP", "ERP"]

    ExcelWriter(output_config=output_cfg).write(result)
    assert out_file.exists()
    reloaded = pd.read_excel(out_file, sheet_name="Output")
    assert len(reloaded) == 3


def test_safe_eval_blocks_code_injection():
    series = pd.Series([10, 20, 30])
    with pytest.raises(UnsafeExpressionError):
        safe_eval_expression("__import__('os').system('echo hacked')", {"arg0": series})
    with pytest.raises(UnsafeExpressionError):
        safe_eval_expression("arg0.__class__.__mro__", {"arg0": series})


def test_compute_rejects_unsafe_expression():
    df = pd.DataFrame({"Amount": [10, 20]})
    bad_output = {
        "name": "bad",
        "target": {"path": "x.xlsx"},
        "columns": [
            {
                "name": "pwn",
                "steps": [
                    {"id": "s1", "operation": "copy", "input": {"dataset": "d", "column": "Amount"}},
                    {"id": "s2", "operation": "compute", "input": [{"step": "s1"}], "params": {"expression": "open('/etc/passwd')"}},
                ],
            }
        ],
    }
    with pytest.raises(ExecutionError):
        PipelineExecutor({"d": df}, bad_output).execute()