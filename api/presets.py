"""Fictitious demo presets for excel.edmarod.com (zero real/private data)."""
from __future__ import annotations
from typing import Any, Dict, List
import pandas as pd

PRESETS: Dict[str, Dict[str, Any]] = {
    "ecommerce-sales": {
        "id": "ecommerce-sales",
        "title": "E-Commerce Sales Normalization",
        "description": "Normaliza códigos de país, formatea fechas, calcula total con impuesto y clasifica clientes por tier.",
        "dataset_name": "orders",
        "sheet_name": "Orders",
        "sample_rows": [
            {"OrderID": "ORD-1001", "CountryCode": "co", "OrderDate": "2026-03-14", "Amount": 1250, "Tax": 125},
            {"OrderID": "ORD-1002", "CountryCode": "US", "OrderDate": "2026-03-15", "Amount": 480, "Tax": 48},
            {"OrderID": "ORD-1003", "CountryCode": "es", "OrderDate": "2026-03-16", "Amount": 190, "Tax": 19},
            {"OrderID": "ORD-1004", "CountryCode": "MX", "OrderDate": "2026-03-18", "Amount": 920, "Tax": 92},
        ],
        "config_yaml": """sources:
  orders:
    file: "input.xlsx"
    sheet: "Orders"
    header_row: 0

outputs:
  - name: "sales_clean_report"
    target:
      path: "output.xlsx"
      sheet: "CleanSales"
      write_mode: "overwrite"
    columns:
      - name: "order_id"
        steps:
          - id: "s_id"
            operation: "copy"
            input:
              dataset: "orders"
              column: "OrderID"
      - name: "country"
        steps:
          - id: "s_country_raw"
            operation: "copy"
            input:
              dataset: "orders"
              column: "CountryCode"
          - id: "s_country"
            operation: "map"
            input:
              step: "s_country_raw"
            params:
              case_insensitive: true
              mapping:
                co: "Colombia"
                us: "United States"
                es: "Spain"
                mx: "Mexico"
      - name: "order_date_eu"
        steps:
          - id: "s_date_raw"
            operation: "copy"
            input:
              dataset: "orders"
              column: "OrderDate"
          - id: "s_date"
            operation: "datetime_format"
            input:
              step: "s_date_raw"
            params:
              input_format: "%Y-%m-%d"
              output_format: "%d/%m/%Y"
      - name: "gross_total"
        steps:
          - id: "s_amt"
            operation: "copy"
            input:
              dataset: "orders"
              column: "Amount"
          - id: "s_tax"
            operation: "copy"
            input:
              dataset: "orders"
              column: "Tax"
          - id: "s_gross"
            operation: "compute"
            input:
              - step: "s_amt"
              - step: "s_tax"
            params:
              expression: "arg0 + arg1"
      - name: "customer_tier"
        steps:
          - id: "s_tier"
            operation: "conditional"
            input:
              step: "s_gross"
            params:
              rules:
                - when: "arg0 >= 1000"
                  then: "ENTERPRISE"
                - when: "arg0 >= 400"
                  then: "GROWTH"
                - else: "STARTER"
""",
    },
    "hr-payroll": {
        "id": "hr-payroll",
        "title": "HR Payroll & Bonus Engine (Fictitious)",
        "description": "Calcula salario anualizado, prefijos de código de empleado y banda salarial con reglas declarativas YAML.",
        "dataset_name": "employees",
        "sheet_name": "Payroll",
        "sample_rows": [
            {"EmpCode": "042", "Department": "eng", "MonthlySalary": 4200, "BonusPct": 0.15},
            {"EmpCode": "087", "Department": "ops", "MonthlySalary": 2900, "BonusPct": 0.10},
            {"EmpCode": "103", "Department": "data", "MonthlySalary": 5100, "BonusPct": 0.20},
        ],
        "config_yaml": """sources:
  employees:
    file: "input.xlsx"
    sheet: "Payroll"
    header_row: 0

outputs:
  - name: "payroll_summary"
    target:
      path: "output.xlsx"
      sheet: "Summary"
      write_mode: "overwrite"
    columns:
      - name: "employee_tag"
        steps:
          - id: "e_code"
            operation: "copy"
            input:
              dataset: "employees"
              column: "EmpCode"
          - id: "e_tag"
            operation: "add_affix"
            input:
              step: "e_code"
            params:
              prefix: "EMP-"
      - name: "department"
        steps:
          - id: "e_dept_raw"
            operation: "copy"
            input:
              dataset: "employees"
              column: "Department"
          - id: "e_dept"
            operation: "map"
            input:
              step: "e_dept_raw"
            params:
              case_insensitive: true
              mapping:
                eng: "Engineering"
                ops: "Platform Ops"
                data: "Data & ML"
      - name: "total_compensation"
        steps:
          - id: "e_sal"
            operation: "copy"
            input:
              dataset: "employees"
              column: "MonthlySalary"
          - id: "e_bon"
            operation: "copy"
            input:
              dataset: "employees"
              column: "BonusPct"
          - id: "e_total"
            operation: "compute"
            input:
              - step: "e_sal"
              - step: "e_bon"
            params:
              expression: "arg0 * 12 * (1 + arg1)"
      - name: "band"
        steps:
          - id: "e_band"
            operation: "conditional"
            input:
              step: "e_total"
            params:
              rules:
                - when: "arg0 >= 60000"
                  then: "SENIOR"
                - when: "arg0 >= 40000"
                  then: "MID"
                - else: "JUNIOR"
""",
    },
}


def preset_dataframe(preset_id: str) -> pd.DataFrame:
    return pd.DataFrame(PRESETS[preset_id]["sample_rows"])