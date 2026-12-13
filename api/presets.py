"""Fictitious demo presets for excel.edmarod.com (zero real/private data)."""
from __future__ import annotations
from typing import Any, Dict, List
import pandas as pd

PRESETS: Dict[str, Dict[str, Any]] = {
    "painting-inventory": {
        "id": "painting-inventory",
        "filename": "inventory_painting_Q4.xlsx",
        "title": "Industrial Painting Inventory (Q4)",
        "description": "Audita SKUs de pintura industrial, normaliza fechas mixtas a ISO-8601, detecta costos negativos o duplicados y calcula valoración de lote.",
        "dataset_name": "inventory",
        "sheet_name": "Q4_SKU_Ledger",
        "key_column": "SKU_ID",
        "date_column": "BATCH_DATE",
        "numeric_column": "UNIT_COST",
        "sample_rows": [
            {"SKU_ID": "PNT-4401-ALM", "BATCH_DATE": "2025-10-14", "UNIT_COST": 42.50, "QTY": 180},
            {"SKU_ID": "PNT-4402-NVY", "BATCH_DATE": "2025-10-15", "UNIT_COST": 58.00, "QTY": 240},
            {"SKU_ID": "PNT-4409-TER", "BATCH_DATE": "10/18/2025", "UNIT_COST": 64.25, "QTY": 95},
            {"SKU_ID": "PNT-4412-STN", "BATCH_DATE": "2025-10-19", "UNIT_COST": 39.75, "QTY": 310},
            {"SKU_ID": "PNT-4418-GLD", "BATCH_DATE": "2025-10-20", "UNIT_COST": -14.00, "QTY": 60},
            {"SKU_ID": "PNT-4421-CHR", "BATCH_DATE": "2025-10-21", "UNIT_COST": 51.00, "QTY": 140},
            {"SKU_ID": "PNT-4401-ALM", "BATCH_DATE": "2025-10-22", "UNIT_COST": 42.50, "QTY": 180},
            {"SKU_ID": "PNT-4429-SLV", "BATCH_DATE": "2025-10-24", "UNIT_COST": 73.80, "QTY": 215},
        ],
        "config_yaml": """sources:
  inventory:
    file: "inventory_painting_Q4.xlsx"
    sheet: "Q4_SKU_Ledger"
    header_row: 0

outputs:
  - name: "painting_inventory_clean"
    target:
      path: "output.xlsx"
      sheet: "CleanLedger"
      write_mode: "overwrite"
    columns:
      - name: "sku_id"
        steps:
          - id: "p_sku"
            operation: "copy"
            input:
              dataset: "inventory"
              column: "SKU_ID"
      - name: "batch_date_iso"
        steps:
          - id: "p_date_raw"
            operation: "copy"
            input:
              dataset: "inventory"
              column: "BATCH_DATE"
          - id: "p_date_iso"
            operation: "datetime_format"
            input:
              step: "p_date_raw"
            params:
              input_format: "mixed"
              output_format: "%Y-%m-%d"
      - name: "unit_cost"
        steps:
          - id: "p_cost"
            operation: "copy"
            input:
              dataset: "inventory"
              column: "UNIT_COST"
      - name: "qty"
        steps:
          - id: "p_qty"
            operation: "copy"
            input:
              dataset: "inventory"
              column: "QTY"
      - name: "batch_value"
        steps:
          - id: "p_val"
            operation: "compute"
            input:
              - step: "p_cost"
              - step: "p_qty"
            params:
              expression: "arg0 * arg1"
      - name: "audit_class"
        steps:
          - id: "p_class"
            operation: "conditional"
            input:
              step: "p_cost"
            params:
              rules:
                - when: "arg0 <= 0"
                  then: "REVIEW_COST"
                - when: "arg0 >= 60"
                  then: "PREMIUM"
                - else: "STANDARD"
""",
    },
    "ecommerce-sales": {
        "id": "ecommerce-sales",
        "filename": "ecommerce_sales_Q4.xlsx",
        "title": "E-Commerce Sales Normalization",
        "description": "Normaliza códigos de país, formatea fechas, calcula total con impuesto y clasifica clientes por tier.",
        "dataset_name": "orders",
        "sheet_name": "Orders",
        "key_column": "OrderID",
        "date_column": "OrderDate",
        "numeric_column": "Amount",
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
        "filename": "hr_payroll_Q4.xlsx",
        "title": "HR Payroll & Bonus Engine (Fictitious)",
        "description": "Calcula salario anualizado, prefijos de código de empleado y banda salarial con reglas declarativas YAML.",
        "dataset_name": "employees",
        "sheet_name": "Payroll",
        "key_column": "EmpCode",
        "date_column": None,
        "numeric_column": "MonthlySalary",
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