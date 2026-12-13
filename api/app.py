from __future__ import annotations
import io
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
import pandas as pd
import yaml
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from api.presets import PRESETS, preset_dataframe
from engine.exceptions import EngineError
from engine.executor.pipeline_executor import PipelineExecutor
from engine.loader.excel_loader import ExcelLoader
from engine.validation.validator import validate_config
from engine.writer.excel_writer import ExcelWriter

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "5"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

app = FastAPI(
    title="Excel Automation Engine — excel.edmarod.com",
    description="Declarative YAML + Python engine for validating and transforming Excel pipelines.",
    version="2.0.0",
)


class ValidateRequest(BaseModel):
    config_yaml: str


class RunPresetRequest(BaseModel):
    config_yaml: str


def _parse_and_validate(config_yaml: str) -> Dict[str, Any]:
    try:
        config = yaml.safe_load(config_yaml)
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid YAML syntax: {exc}") from exc

    try:
        validate_config(config)
    except EngineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return config


def _build_starter_yaml(filename: str, sheet_name: str, columns: List[str]) -> str:
    cols_yaml = []
    for idx, col in enumerate(columns[:12]):
        safe_name = str(col).strip().lower().replace(" ", "_") or f"col_{idx + 1}"
        cols_yaml.append(
            f'      - name: "{safe_name}"\n'
            f'        steps:\n'
            f'          - id: "s_{idx + 1}"\n'
            f'            operation: "copy"\n'
            f'            input:\n'
            f'              dataset: "uploaded"\n'
            f'              column: "{col}"'
        )
    joined_cols = "\n".join(cols_yaml)
    return (
        f"sources:\n"
        f"  uploaded:\n"
        f'    file: "{filename}"\n'
        f'    sheet: "{sheet_name}"\n'
        f"    header_row: 0\n\n"
        f"outputs:\n"
        f'  - name: "cleaned_workbook"\n'
        f"    target:\n"
        f'      path: "output.xlsx"\n'
        f'      sheet: "CleanOutput"\n'
        f'      write_mode: "overwrite"\n'
        f"    columns:\n"
        f"{joined_cols}\n"
    )


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "excel-engine", "version": "2.0.0"}


@app.get("/api/presets")
def list_presets():
    return {
        "presets": [
            {
                "id": p["id"],
                "filename": p.get("filename", f'{p["id"]}.xlsx'),
                "title": p["title"],
                "description": p["description"],
                "sheet_name": p.get("sheet_name", "Sheet1"),
                "key_column": p.get("key_column"),
                "date_column": p.get("date_column"),
                "numeric_column": p.get("numeric_column"),
                "sample_rows": p["sample_rows"],
                "config_yaml": p["config_yaml"],
            }
            for p in PRESETS.values()
        ]
    }


@app.post("/api/validate")
def validate_yaml(req: ValidateRequest):
    config = _parse_and_validate(req.config_yaml)
    plans = [PipelineExecutor({}, out).explain() for out in config["outputs"]]
    return {"valid": True, "plans": plans}


@app.post("/api/inspect")
async def inspect_uploaded_workbook(
    file: UploadFile = File(...),
    sheet: Optional[str] = Form(None),
):
    fname = file.filename or "workbook.xlsx"
    lower = fname.lower()
    if not (lower.endswith(".xlsx") or lower.endswith(".csv")):
        raise HTTPException(status_code=400, detail="Only .xlsx and .csv files are supported")

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB limit")

    try:
        if lower.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw_bytes))
            sheets = ["CSV_Data"]
            active_sheet = "CSV_Data"
        else:
            wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
            sheets = list(wb.sheetnames) or ["Sheet1"]
            wb.close()
            active_sheet = sheet if (sheet and sheet in sheets) else sheets[0]
            df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=active_sheet)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse workbook: {exc}") from exc

    total_rows = int(len(df))
    preview_df = df.head(200).fillna("")
    columns = [str(c) for c in preview_df.columns]
    rows = preview_df.to_dict(orient="records")

    return {
        "filename": fname,
        "size_bytes": len(raw_bytes),
        "sheets": sheets,
        "active_sheet": active_sheet,
        "total_rows": total_rows,
        "columns": columns,
        "rows": rows,
        "starter_yaml": _build_starter_yaml(fname, active_sheet, columns),
    }


@app.post("/api/presets/{preset_id}/run")
def run_preset(preset_id: str, req: RunPresetRequest):
    if preset_id not in PRESETS:
        raise HTTPException(status_code=404, detail="Preset not found")

    preset = PRESETS[preset_id]
    config = _parse_and_validate(req.config_yaml)
    df_in = preset_dataframe(preset_id)
    datasets = {preset["dataset_name"]: df_in}

    try:
        output_cfg = config["outputs"][0]
        executor = PipelineExecutor(datasets, output_cfg)
        plan = executor.explain()
        result_df = executor.execute()
    except EngineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "output_name": output_cfg["name"],
        "plan": plan,
        "columns": list(result_df.columns),
        "rows": result_df.fillna("").to_dict(orient="records"),
    }


@app.post("/api/presets/{preset_id}/download")
def download_preset_excel(preset_id: str, req: RunPresetRequest):
    if preset_id not in PRESETS:
        raise HTTPException(status_code=404, detail="Preset not found")

    preset = PRESETS[preset_id]
    config = _parse_and_validate(req.config_yaml)
    datasets = {preset["dataset_name"]: preset_dataframe(preset_id)}

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "transformed.xlsx"
        output_cfg = dict(config["outputs"][0])
        output_cfg["template"] = None
        output_cfg["target"] = {
            "path": str(out_path),
            "sheet": output_cfg.get("target", {}).get("sheet", "Output"),
            "write_mode": "overwrite",
        }
        try:
            result_df = PipelineExecutor(datasets, output_cfg).execute()
            ExcelWriter(output_config=output_cfg).write(result_df)
        except EngineError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        payload = out_path.read_bytes()

    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{preset_id}_transformed.xlsx"'},
    )


@app.post("/api/transform")
async def transform_uploaded_excel(
    file: UploadFile = File(...),
    config_yaml: str = Form(...),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx files are supported for binary transform")

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB limit")

    config = _parse_and_validate(config_yaml)
    sources = config.get("sources") or {}
    if len(sources) != 1:
        raise HTTPException(status_code=400, detail="Upload demo supports single-source YAML configs")

    source_alias, source_cfg = next(iter(sources.items()))

    with tempfile.TemporaryDirectory() as tmpdir:
        in_path = Path(tmpdir) / "input.xlsx"
        out_path = Path(tmpdir) / "output.xlsx"
        in_path.write_bytes(raw_bytes)

        safe_sources = {
            source_alias: {
                "file": str(in_path),
                "sheet": source_cfg.get("sheet", 0),
                "header_row": source_cfg.get("header_row", 0),
                "start_row": source_cfg.get("start_row"),
                "start_col": source_cfg.get("start_col", 0),
            }
        }
        try:
            datasets = ExcelLoader(safe_sources).load()
            output_cfg = dict(config["outputs"][0])
            output_cfg["template"] = None
            output_cfg["target"] = {
                "path": str(out_path),
                "sheet": output_cfg.get("target", {}).get("sheet", "Output"),
                "write_mode": "overwrite",
            }
            result_df = PipelineExecutor(datasets, output_cfg).execute()
            ExcelWriter(output_config=output_cfg).write(result_df)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        payload = out_path.read_bytes()

    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="transformed_output.xlsx"'},
    )


@app.get("/", response_class=HTMLResponse)
def demo_ui():
    return r"""<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Excel Automation Engine — excel.edmarod.com</title>
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%23107c41'/%3E%3Crect x='7' y='8' width='18' height='16' rx='2' fill='none' stroke='%23ffffff' stroke-width='2'/%3E%3Cline x1='7' y1='13.5' x2='25' y2='13.5' stroke='%23ffffff' stroke-width='1.8'/%3E%3Cline x1='14' y1='13.5' x2='14' y2='24' stroke='%23ffffff' stroke-width='1.8'/%3E%3C/svg%3E" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <script>
    (function(){
      try {
        var t = localStorage.getItem('edmarod-excel-theme');
        if (t === 'dark' || t === 'light') document.documentElement.setAttribute('data-theme', t);
      } catch (e) {}
    })();
  </script>
  <style>
    /* Signature Palette: Spreadsheet Forest Emerald & Crisp Sage Paper */
    :root, [data-theme="light"] {
      color-scheme: light;
      --bg: #f2f6f3;
      --surface: #ffffff;
      --surface-2: #f7faf8;
      --surface-3: #eaf1ec;
      --border: #d8e4dc;
      --border-strong: #bfd2c6;
      --ink: #0f1f17;
      --ink-2: #2d4237;
      --muted: #5b7265;
      --brand: #107c41;
      --brand-hover: #0b5e30;
      --brand-soft: #e6f6ed;
      --brand-border: #a7e0bf;
      --teal: #0f766e;
      --warn: #b45309;
      --warn-soft: #fef3c7;
      --warn-border: #fcd34d;
      --err: #c81e1e;
      --err-soft: #fef2f2;
      --err-row: #fff5f5;
      --err-border: #fecaca;
      --shadow-card: 0 1px 3px rgba(15, 31, 23, 0.04), 0 1px 2px rgba(15, 31, 23, 0.03);
      --code-bg: #f6faf7;
    }

    [data-theme="dark"] {
      color-scheme: dark;
      --bg: #0b120e;
      --surface: #111b16;
      --surface-2: #16231c;
      --surface-3: #1d2e25;
      --border: #23382d;
      --border-strong: #324f40;
      --ink: #edf7f1;
      --ink-2: #c4d9cc;
      --muted: #84a190;
      --brand: #22c55e;
      --brand-hover: #16a34a;
      --brand-soft: rgba(34, 197, 94, 0.14);
      --brand-border: rgba(34, 197, 94, 0.35);
      --teal: #2dd4bf;
      --warn: #fbbf24;
      --warn-soft: rgba(251, 191, 36, 0.14);
      --warn-border: rgba(251, 191, 36, 0.35);
      --err: #f87171;
      --err-soft: rgba(248, 113, 113, 0.14);
      --err-row: rgba(239, 68, 68, 0.09);
      --err-border: rgba(248, 113, 113, 0.36);
      --shadow-card: 0 8px 24px -10px rgba(0, 0, 0, 0.55);
      --code-bg: #0c1410;
    }

    *, *::before, *::after { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; }
    body {
      background: var(--bg);
      color: var(--ink);
      font-family: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
    }
    a { color: var(--brand); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .mono { font-family: 'JetBrains Mono', ui-monospace, monospace; }

    /* Dedicated Standalone App Topbar (NO ecosystem nav clutter) */
    .topbar {
      position: sticky;
      top: 0;
      z-index: 25;
      background: color-mix(in srgb, var(--surface) 90%, transparent);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
    }
    .topbar-inner {
      max-width: 1240px;
      margin: 0 auto;
      padding: 13px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand-group { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .brand {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      color: var(--ink);
      font-weight: 800;
      font-size: 15.5px;
      letter-spacing: -0.015em;
    }
    .brand:hover { text-decoration: none; }
    .brand-mark {
      width: 34px;
      height: 34px;
      border-radius: 9px;
      background: var(--brand);
      color: #ffffff;
      display: grid;
      place-items: center;
      flex-shrink: 0;
      box-shadow: 0 2px 6px rgba(16, 124, 65, 0.25);
    }
    .brand-slash { color: var(--muted); font-weight: 500; margin: 0 3px; }
    .engine-pill {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      font-weight: 600;
      padding: 3px 9px;
      border-radius: 999px;
      background: var(--brand-soft);
      border: 1px solid var(--brand-border);
      color: var(--brand);
    }
    .topbar-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

    /* Buttons */
    .btn {
      appearance: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 7px;
      padding: 8px 14px;
      border-radius: 9px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--ink);
      font-family: 'Plus Jakarta Sans', sans-serif;
      font-size: 13px;
      font-weight: 700;
      cursor: pointer;
      transition: border-color 0.14s ease, background 0.14s ease, color 0.14s ease, transform 0.1s ease;
    }
    .btn:hover { border-color: var(--brand); color: var(--brand); text-decoration: none; }
    .btn:active { transform: translateY(1px); }
    .btn.btn-primary {
      background: var(--brand);
      border-color: var(--brand);
      color: #ffffff;
    }
    [data-theme="dark"] .btn.btn-primary { color: #052010; }
    .btn.btn-primary:hover { background: var(--brand-hover); border-color: var(--brand-hover); color: #ffffff; }
    [data-theme="dark"] .btn.btn-primary:hover { color: #052010; }
    .btn.btn-mono { font-family: 'JetBrains Mono', monospace; font-size: 11.5px; padding: 7px 11px; }
    .btn svg { width: 15px; height: 15px; flex-shrink: 0; }

    /* Generous Workspace Margins (fixes tight top spacing!) */
    main.workspace {
      flex: 1;
      width: 100%;
      max-width: 1240px;
      margin: 0 auto;
      padding: 32px 24px 56px;
      display: flex;
      flex-direction: column;
      gap: 22px;
    }

    /* Stitch 4-Stage Pipeline Stepper with subtle dividers */
    .stepper {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 16px 8px;
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      box-shadow: var(--shadow-card);
    }
    .step-item {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 2px 18px;
      border-right: 1px solid var(--border);
      min-width: 0;
    }
    .step-item:last-child { border-right: none; }
    .step-num {
      width: 30px;
      height: 30px;
      border-radius: 50%;
      font-family: 'JetBrains Mono', monospace;
      font-size: 11.5px;
      font-weight: 700;
      display: grid;
      place-items: center;
      flex-shrink: 0;
      background: var(--surface-2);
      border: 1px solid var(--border-strong);
      color: var(--muted);
    }
    .step-item.is-done .step-num {
      background: var(--brand-soft);
      border-color: var(--brand-border);
      color: var(--brand);
    }
    .step-item.is-active .step-num {
      background: var(--brand);
      border-color: var(--brand);
      color: #ffffff;
    }
    [data-theme="dark"] .step-item.is-active .step-num { color: #052010; }
    .step-meta { min-width: 0; }
    .step-meta small {
      display: block;
      font-family: 'JetBrains Mono', monospace;
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.06em;
      color: var(--muted);
      text-transform: uppercase;
    }
    .step-item.is-done .step-meta small,
    .step-item.is-active .step-meta small { color: var(--brand); }
    .step-meta strong {
      display: block;
      font-size: 13.5px;
      font-weight: 700;
      color: var(--ink);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .step-item.is-pending .step-meta strong { color: var(--muted); font-weight: 600; }

    /* Toast / Feedback Banner */
    .toast {
      display: none;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 11px 16px;
      border-radius: 11px;
      font-size: 13px;
      font-weight: 600;
    }
    .toast.is-ok { display: flex; background: var(--brand-soft); border: 1px solid var(--brand-border); color: var(--brand); }
    .toast.is-err { display: flex; background: var(--err-soft); border: 1px solid var(--err-border); color: var(--err); }

    /* Stitch 2-Column Main Workbench */
    .workbench {
      display: grid;
      grid-template-columns: 356px minmax(0, 1fr);
      gap: 22px;
      align-items: start;
    }
    .rail-stack, .main-stack {
      display: flex;
      flex-direction: column;
      gap: 18px;
      min-width: 0;
    }

    /* Card 1: Clean Dashed Dropzone (exact Stitch look) */
    .dropzone {
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      padding: 26px 20px;
      border-radius: 14px;
      border: 1.5px dashed var(--border-strong);
      background: var(--surface);
      cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    .dropzone:hover, .dropzone.is-drag {
      border-color: var(--brand);
      background: var(--brand-soft);
    }
    .dropzone input { display: none; }
    .drop-icon {
      width: 40px;
      height: 40px;
      border-radius: 10px;
      background: var(--surface-3);
      border: 1px solid var(--border);
      color: var(--brand);
      display: grid;
      place-items: center;
      margin-bottom: 10px;
    }
    .dropzone strong { font-size: 14px; font-weight: 800; color: var(--ink); }
    .dropzone span { font-size: 12px; color: var(--muted); margin-top: 3px; }

    /* Standard Surface Card */
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: var(--shadow-card);
      overflow: hidden;
    }
    .card-pad { padding: 18px; }
    .card.file-card { overflow: visible; }

    /* Card 2: Parsed Workbook Inspector (exact Stitch structure) */
    .file-head {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 10px;
    }
    .file-ident { display: flex; align-items: center; gap: 11px; min-width: 0; }
    .file-icon {
      width: 38px;
      height: 38px;
      border-radius: 10px;
      background: var(--brand-soft);
      border: 1px solid var(--brand-border);
      color: var(--brand);
      display: grid;
      place-items: center;
      flex-shrink: 0;
    }
    .file-name {
      font-family: 'JetBrains Mono', monospace;
      font-size: 12.5px;
      font-weight: 700;
      color: var(--ink);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .file-meta {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      color: var(--muted);
      margin-top: 2px;
    }
    .parsed-pill {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 999px;
      background: var(--brand-soft);
      color: var(--brand);
      border: 1px solid var(--brand-border);
      flex-shrink: 0;
    }
    .file-props {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 14px;
    }
    .prop-box {
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 9px 11px;
      position: relative;
    }
    .prop-box span { display: block; font-size: 11px; color: var(--muted); font-weight: 600; }
    .prop-box strong {
      display: block;
      margin-top: 2px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      font-weight: 700;
      color: var(--ink);
    }
    .sheet-dd-btn {
      appearance: none;
      width: 100%;
      margin-top: 2px;
      padding: 0;
      border: none;
      background: transparent;
      color: var(--ink);
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      cursor: pointer;
      text-align: left;
    }
    .sheet-dd-btn:hover { color: var(--brand); }
    .sheet-dd-label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .sheet-dd-chev { width: 14px; height: 14px; color: var(--muted); flex-shrink: 0; transition: transform 0.14s ease; }
    .sheet-dd.is-open .sheet-dd-chev { transform: rotate(180deg); color: var(--brand); }
    .sheet-dd-menu {
      position: absolute;
      left: 0;
      right: 0;
      top: calc(100% + 6px);
      z-index: 40;
      background: var(--surface);
      border: 1px solid var(--border-strong);
      border-radius: 10px;
      padding: 5px;
      box-shadow: 0 12px 28px rgba(0, 0, 0, 0.22);
      display: none;
      flex-direction: column;
      gap: 2px;
      min-width: 170px;
    }
    .sheet-dd.is-open .sheet-dd-menu { display: flex; }
    .sheet-dd-opt {
      appearance: none;
      width: 100%;
      border: none;
      background: transparent;
      color: var(--ink);
      font-family: 'JetBrains Mono', monospace;
      font-size: 11.5px;
      font-weight: 600;
      padding: 7px 9px;
      border-radius: 7px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      cursor: pointer;
      text-align: left;
    }
    .sheet-dd-opt:hover { background: var(--brand-soft); color: var(--brand); }
    .sheet-dd-opt.is-selected { background: var(--brand-soft); color: var(--brand); font-weight: 700; }
    .preset-pills {
      display: flex;
      gap: 6px;
      margin-top: 12px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
      flex-wrap: wrap;
    }
    .preset-chip {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--ink-2);
      font-family: 'JetBrains Mono', monospace;
      font-size: 10.5px;
      font-weight: 600;
      padding: 4px 9px;
      border-radius: 7px;
      cursor: pointer;
    }
    .preset-chip:hover { border-color: var(--brand); color: var(--brand); }
    .preset-chip.is-active {
      background: var(--brand);
      border-color: var(--brand);
      color: #ffffff;
    }
    [data-theme="dark"] .preset-chip.is-active { color: #052010; }

    /* Card 3: Interactive Validation Rules Checklist (exact Stitch design) */
    .rules-head {
      padding: 15px 18px 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-bottom: 1px solid var(--border);
    }
    .rules-head h2 { margin: 0; font-size: 14.5px; font-weight: 800; color: var(--ink); }
    .rules-count {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 6px;
      background: var(--surface-3);
      color: var(--ink-2);
    }
    .rule-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 13px 18px;
      border-bottom: 1px solid var(--border);
      cursor: pointer;
      transition: background 0.12s ease;
    }
    .rule-item:last-child { border-bottom: none; }
    .rule-item:hover { background: var(--surface-2); }
    .rule-info { min-width: 0; }
    .rule-title-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .rule-title { font-size: 13px; font-weight: 700; color: var(--ink); }
    .rule-badge {
      font-family: 'JetBrains Mono', monospace;
      font-size: 10px;
      font-weight: 700;
      padding: 1px 7px;
      border-radius: 5px;
    }
    .rule-badge.pass { background: var(--brand-soft); color: var(--brand); }
    .rule-badge.warn { background: var(--err-soft); color: var(--err); }
    .rule-badge.off { background: var(--surface-3); color: var(--muted); }
    .rule-desc {
      margin-top: 2px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      color: var(--muted);
    }
    .rule-check {
      width: 18px;
      height: 18px;
      accent-color: var(--brand);
      cursor: pointer;
      flex-shrink: 0;
    }

    /* Right Column: 4 KPI Cards (exact Stitch proportions) */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
    }
    .kpi-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 13px;
      padding: 15px 17px;
      box-shadow: var(--shadow-card);
    }
    .kpi-card span { display: block; font-size: 12px; font-weight: 600; color: var(--muted); }
    .kpi-card strong {
      display: block;
      margin-top: 6px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 21px;
      font-weight: 700;
      color: var(--ink);
      letter-spacing: -0.02em;
    }
    .kpi-card strong.ok { color: var(--brand); }
    .kpi-card strong.warn { color: var(--err); }

    /* Right Column: Data Preview & Validation Grid Card */
    .grid-head {
      padding: 15px 18px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: nowrap;
    }
    .grid-title-wrap { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1 1 auto; }
    .grid-title-col { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
    .grid-title-wrap h2 { margin: 0; font-size: 14.5px; font-weight: 800; color: var(--ink); line-height: 1.25; }
    .grid-sub { font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .seg-tabs {
      display: inline-flex;
      padding: 3px;
      border-radius: 9px;
      background: var(--surface-3);
      border: 1px solid var(--border);
      gap: 2px;
      flex-shrink: 0;
      flex-wrap: nowrap;
    }
    @media (max-width: 780px) {
      .grid-head { flex-wrap: wrap; }
      .seg-tabs { flex-wrap: wrap; }
    }
    .seg-btn {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--ink-2);
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      font-weight: 700;
      padding: 5px 10px;
      border-radius: 7px;
      cursor: pointer;
    }
    .seg-btn.is-active {
      background: var(--brand);
      color: #ffffff;
    }
    [data-theme="dark"] .seg-btn.is-active { color: #052010; }

    .table-scroll { overflow-x: auto; }
    table.sheet-grid {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
    }
    table.sheet-grid th {
      background: var(--surface-2);
      color: var(--muted);
      font-family: 'JetBrains Mono', monospace;
      font-size: 10.5px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      white-space: nowrap;
    }
    table.sheet-grid th.num, table.sheet-grid td.num { text-align: right; }
    table.sheet-grid td {
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      color: var(--ink);
      white-space: nowrap;
    }
    table.sheet-grid tbody tr:last-child td { border-bottom: none; }
    table.sheet-grid tbody tr:hover { background: var(--surface-2); }
    table.sheet-grid tbody tr.is-flagged { background: var(--err-row); }
    table.sheet-grid tbody tr.is-flagged td.row-idx { color: var(--err); font-weight: 700; }
    td.row-idx { color: var(--muted); width: 54px; }
    .type-pill {
      margin-left: 6px;
      padding: 1px 5px;
      border-radius: 4px;
      background: var(--surface);
      border: 1px solid var(--border);
      font-size: 9px;
      font-weight: 600;
      color: var(--muted);
      vertical-align: middle;
    }
    .cell-bad {
      color: var(--err);
      font-weight: 700;
      text-decoration: underline dotted var(--err);
      text-underline-offset: 4px;
    }
    .status-pill {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 10.5px;
      font-weight: 700;
      padding: 3px 9px;
      border-radius: 999px;
    }
    .status-pill.ok { background: var(--brand-soft); color: var(--brand); border: 1px solid var(--brand-border); }
    .status-pill.err { background: var(--err-soft); color: var(--err); border: 1px solid var(--err-border); }

    /* YAML Editor Tab inside Right Card */
    .yaml-wrap { padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; }
    .yaml-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
    textarea#yamlEditor {
      width: 100%;
      min-height: 330px;
      background: var(--code-bg);
      color: var(--ink);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 12px;
      line-height: 1.55;
      resize: vertical;
    }
    textarea#yamlEditor:focus { outline: 2px solid var(--brand-border); border-color: var(--brand); }

    /* Bottom Action Trio (exact Stitch alignment) */
    .export-bar {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 10px;
      flex-wrap: wrap;
    }

    /* JSON Metadata / Execution Plan Modal */
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 60;
      background: rgba(15, 31, 23, 0.52);
      backdrop-filter: blur(4px);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .modal-backdrop.is-open { display: flex; }
    .modal-box {
      width: 100%;
      max-width: 740px;
      max-height: 82vh;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.28);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .modal-head {
      padding: 14px 18px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .modal-head h3 { margin: 0; font-size: 14.5px; font-weight: 800; }
    pre.modal-pre {
      margin: 0;
      padding: 16px 18px;
      background: var(--code-bg);
      color: var(--ink-2);
      font-family: 'JetBrains Mono', monospace;
      font-size: 11.5px;
      line-height: 1.55;
      overflow: auto;
      flex: 1;
    }

    /* Minimal Technical Footer (NO ecosystem link bar!) */
    footer.site-footer {
      border-top: 1px solid var(--border);
      background: var(--surface);
      padding: 18px 0;
      font-family: 'JetBrains Mono', monospace;
      font-size: 11.5px;
      color: var(--muted);
    }
    .footer-inner {
      max-width: 1240px;
      margin: 0 auto;
      padding: 0 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .footer-links { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
    .footer-links a { color: var(--ink-2); font-weight: 600; }

    @media (max-width: 1040px) {
      .workbench { grid-template-columns: 1fr; }
      .stepper { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 14px; }
      .step-item:nth-child(2) { border-right: none; }
      .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 620px) {
      main.workspace { padding: 20px 14px 40px; }
      .topbar-inner { padding: 11px 14px; }
      .stepper, .kpi-grid { grid-template-columns: 1fr; }
      .step-item { border-right: none; border-bottom: 1px solid var(--border); padding-bottom: 10px; }
      .step-item:last-child { border-bottom: none; padding-bottom: 2px; }
      .export-bar { justify-content: stretch; }
      .export-bar .btn { flex: 1 1 auto; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand-group">
        <a class="brand" href="/">
          <span class="brand-mark" aria-hidden="true">
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="9" x2="9" y2="21"/>
            </svg>
          </span>
          <span>Excel Automation Engine</span>
        </a>
        <span class="engine-pill">Python + YAML · Safe AST</span>
      </div>

      <div class="topbar-actions">
        <button type="button" class="btn" id="btnSampleCycle">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="21" x2="9" y2="9"/></svg>
          Try Sample Workbook
        </button>
        <button type="button" class="btn btn-mono" id="btnTheme">☾ Dark</button>
        <a class="btn btn-mono" href="/docs" target="_blank" rel="noopener">Swagger API ↗</a>
      </div>
    </div>
  </header>

  <main class="workspace">
    <!-- 4-Stage Pipeline Stepper (Stitch Layout) -->
    <section class="stepper" aria-label="Pipeline stages">
      <div class="step-item is-done" id="step-1">
        <span class="step-num">✓</span>
        <div class="step-meta"><small>01 · COMPLETED</small><strong>Upload Workbook</strong></div>
      </div>
      <div class="step-item is-active" id="step-2">
        <span class="step-num">02</span>
        <div class="step-meta"><small>02 · ACTIVE STAGE</small><strong>Schema &amp; Rule Validation</strong></div>
      </div>
      <div class="step-item is-pending" id="step-3">
        <span class="step-num">03</span>
        <div class="step-meta"><small>03 · PENDING</small><strong>Transform &amp; Normalize</strong></div>
      </div>
      <div class="step-item is-pending" id="step-4">
        <span class="step-num">04</span>
        <div class="step-meta"><small>04 · PENDING</small><strong>Export Clean Dataset</strong></div>
      </div>
    </section>

    <div id="toastBox" class="toast" role="status">
      <span id="toastText"></span>
      <button type="button" class="btn btn-mono" style="padding:2px 8px;" onclick="document.getElementById('toastBox').className='toast'">✕</button>
    </div>

    <div class="workbench">
      <!-- Left Rail: Dropzone + Parsed Workbook + Interactive Validation Rules -->
      <aside class="rail-stack">
        <label class="dropzone" id="dropzone">
          <input type="file" id="fileInput" accept=".xlsx,.csv" />
          <span class="drop-icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 12 15 15"/>
            </svg>
          </span>
          <strong>Drop .xlsx or .csv workbook</strong>
          <span>Max 5 MB · Auto-detects sheets &amp; header rows</span>
        </label>

        <section class="card card-pad file-card">
          <div class="file-head">
            <div class="file-ident">
              <span class="file-icon" aria-hidden="true">
                <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="9" x2="9" y2="21"/></svg>
              </span>
              <div style="min-width:0;">
                <div class="file-name" id="fileName">inventory_painting_Q4.xlsx</div>
                <div class="file-meta" id="fileMeta">1 sheet · 8 rows · Sample</div>
              </div>
            </div>
            <span class="parsed-pill" id="parsedBadge">● Parsed</span>
          </div>

          <div class="file-props">
            <div class="prop-box sheet-dd" id="sheetDd">
              <span>Active Sheet</span>
              <button type="button" class="sheet-dd-btn" id="sheetDdBtn" aria-haspopup="listbox" aria-expanded="false">
                <span class="sheet-dd-label" id="sheetDdLabel">Q4_SKU_Ledger</span>
                <svg class="sheet-dd-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>
              </button>
              <div class="sheet-dd-menu" id="sheetDdMenu" role="listbox"></div>
            </div>
            <div class="prop-box">
              <span>Encoding</span>
              <strong>UTF-8 · Strict</strong>
            </div>
          </div>

          <div class="preset-pills" id="presetPills" aria-label="Sample workbooks"></div>
        </section>

        <section class="card">
          <div class="rules-head">
            <h2>Validation Rules</h2>
            <span class="rules-count" id="rulesCountPill">4 / 4 ON</span>
          </div>
          <div id="rulesList"></div>
        </section>
      </aside>

      <!-- Right Main Stage: 4 KPIs + Data Preview & Validation Grid + Bottom Export Trio -->
      <section class="main-stack">
        <div class="kpi-grid">
          <div class="kpi-card"><span>Clean Rows</span><strong id="kpiCleanPct" class="ok">—</strong></div>
          <div class="kpi-card"><span>Metadata Extracted</span><strong id="kpiFields">—</strong></div>
          <div class="kpi-card"><span>Flagged Rows</span><strong id="kpiFlagged" class="warn">—</strong></div>
          <div class="kpi-card"><span>Active Rules</span><strong id="kpiRules">4 / 4</strong></div>
        </div>

        <section class="card">
          <div class="grid-head">
            <div class="grid-title-wrap">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="var(--brand)" stroke-width="2.2" style="flex-shrink:0;"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="9" x2="9" y2="21"/></svg>
              <div class="grid-title-col">
                <h2>Data Preview &amp; Validation Grid</h2>
                <span class="grid-sub" id="gridCounter">Loading...</span>
              </div>
            </div>
            <div class="seg-tabs" role="tablist">
              <button type="button" class="seg-btn is-active" data-view="all">All Rows</button>
              <button type="button" class="seg-btn" data-view="flagged" id="tabFlagged">Flagged (0)</button>
              <button type="button" class="seg-btn" data-view="transformed">Transformed</button>
              <button type="button" class="seg-btn" data-view="yaml">YAML Rules</button>
            </div>
          </div>

          <div id="gridTableWrap" class="table-scroll"></div>

          <div id="yamlPanel" class="yaml-wrap" style="display:none;">
            <div class="yaml-toolbar">
              <span class="mono" style="font-size:11.5px;color:var(--muted);">Declarative Pipeline YAML · Validated via Safe AST (Zero-RCE)</span>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="button" class="btn btn-mono" onclick="validateYamlOnly()">Validate YAML</button>
                <button type="button" class="btn btn-primary btn-mono" onclick="runTransformation()">▶ Run Pipeline</button>
              </div>
            </div>
            <textarea id="yamlEditor" spellcheck="false" aria-label="YAML Pipeline Configuration"></textarea>
          </div>
        </section>

        <div class="export-bar">
          <button type="button" class="btn" onclick="openMetadataModal()">
            <span class="mono" style="font-size:12px;">{ }</span> View JSON Metadata
          </button>
          <button type="button" class="btn" id="btnRunTransform" onclick="runTransformation()">
            ▶ Transform &amp; Normalize
          </button>
          <button type="button" class="btn" onclick="downloadCsv()">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
            Download Validated CSV
          </button>
          <button type="button" class="btn btn-primary" onclick="exportCleanXlsx()">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            Export Clean XLSX
          </button>
        </div>
      </section>
    </div>
  </main>

  <div id="metaModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="metaModalTitle">
    <div class="modal-box">
      <div class="modal-head">
        <h3 id="metaModalTitle">Workbook Metadata &amp; Execution Plan (JSON)</h3>
        <div style="display:flex;gap:8px;">
          <button type="button" class="btn btn-mono" id="btnCopyMeta">Copy JSON</button>
          <button type="button" class="btn btn-mono" onclick="closeMetadataModal()">Close ✕</button>
        </div>
      </div>
      <pre class="modal-pre" id="metaJsonPre"></pre>
    </div>
  </div>

  <footer class="site-footer">
    <div class="footer-inner">
      <span><strong>Excel Automation Engine</strong> · Declarative Python + YAML · Zero-RCE Safe AST</span>
      <div class="footer-links">
        <a href="/docs">/docs</a>
        <a href="/health">/health</a>
        <a href="https://edmarod.com">← edmarod.com</a>
      </div>
    </div>
  </footer>

<script>
  var state = {
    presets: [],
    mode: 'preset', // 'preset' | 'upload'
    presetId: null,
    uploadedFile: null,
    filename: '',
    sizeBytes: 0,
    sheets: ['Sheet1'],
    activeSheet: 'Sheet1',
    keyCol: null,
    dateCol: null,
    numCol: null,
    rawRows: [],
    transformedRows: [],
    lastPlan: null,
    activeView: 'all', // 'all' | 'flagged' | 'transformed' | 'yaml'
    rules: {
      required: true,
      isoDate: true,
      bounds: true,
      duplicates: true
    }
  };

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function isIsoDate(val) {
    return typeof val === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(val.trim());
  }

  function looksLikeDate(val) {
    if (typeof val !== 'string') return false;
    var s = val.trim();
    return /^\d{4}-\d{2}-\d{2}$/.test(s) || /^\d{1,2}\/\d{1,2}\/\d{2,4}$/.test(s);
  }

  function inferColType(rows, col) {
    for (var i = 0; i < rows.length; i++) {
      var v = rows[i][col];
      if (v === '' || v == null) continue;
      if (typeof v === 'number') return Number.isInteger(v) ? 'INT' : 'DECIMAL';
      if (looksLikeDate(v)) return 'ISO_DATE';
      return 'STRING';
    }
    return 'STRING';
  }

  function isNumericCol(rows, col) {
    var t = inferColType(rows, col);
    return t === 'INT' || t === 'DECIMAL';
  }

  function formatCell(v, type) {
    if (typeof v === 'number' && type === 'DECIMAL') return v.toFixed(2);
    return esc(v);
  }

  function showToast(ok, msg) {
    var box = document.getElementById('toastBox');
    var txt = document.getElementById('toastText');
    box.className = 'toast ' + (ok ? 'is-ok' : 'is-err');
    txt.textContent = msg;
  }

  function setStage(stage) {
    for (var i = 1; i <= 4; i++) {
      var el = document.getElementById('step-' + i);
      var num = el.querySelector('.step-num');
      var sm = el.querySelector('small');
      el.classList.remove('is-done', 'is-active', 'is-pending');
      if (i < stage) {
        el.classList.add('is-done');
        num.textContent = '✓';
        sm.textContent = '0' + i + ' · COMPLETED';
      } else if (i === stage) {
        el.classList.add('is-active');
        num.textContent = '0' + i;
        sm.textContent = '0' + i + ' · ACTIVE STAGE';
      } else {
        el.classList.add('is-pending');
        num.textContent = '0' + i;
        sm.textContent = '0' + i + ' · PENDING';
      }
    }
  }

  function detectColumns(rows) {
    if (!rows.length) return { keyCol: null, dateCol: null, numCol: null };
    var cols = Object.keys(rows[0]);
    var keyCol = cols[0];
    var dateCol = cols.find(function (c) { return /date/i.test(c) || rows.some(function (r) { return looksLikeDate(r[c]); }); }) || null;
    var numCol = cols.find(function (c) { return /cost|amount|salary|price/i.test(c) || typeof rows[0][c] === 'number'; }) || null;
    return { keyCol: keyCol, dateCol: dateCol, numCol: numCol };
  }

  function evaluateValidation() {
    var rows = state.rawRows || [];
    var cols = rows.length ? Object.keys(rows[0]) : [];
    var keyCol = state.keyCol || (cols[0] || null);
    var dateCol = state.dateCol;
    var numCol = state.numCol;

    var seenKeys = {};
    var counts = { requiredFail: 0, dateFail: 0, boundsFail: 0, dupFail: 0 };
    var rowMeta = [];

    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var issues = [];
      var badCols = {};

      if (state.rules.required) {
        for (var c = 0; c < cols.length; c++) {
          var v = r[cols[c]];
          if (v === '' || v == null) {
            issues.push('Missing Value');
            badCols[cols[c]] = true;
            counts.requiredFail++;
            break;
          }
        }
      }

      if (state.rules.isoDate && dateCol && r[dateCol] != null && r[dateCol] !== '') {
        if (!isIsoDate(String(r[dateCol]))) {
          issues.push('Non-ISO Date');
          badCols[dateCol] = true;
          counts.dateFail++;
        }
      }

      if (state.rules.bounds && numCol && r[numCol] != null && r[numCol] !== '') {
        var n = Number(r[numCol]);
        if (isNaN(n) || n <= 0 || n > 25000) {
          issues.push('Out-of-Bounds');
          badCols[numCol] = true;
          counts.boundsFail++;
        }
      }

      if (state.rules.duplicates && keyCol && r[keyCol] != null && r[keyCol] !== '') {
        var k = String(r[keyCol]).trim();
        if (seenKeys[k]) {
          issues.push('Duplicate ' + keyCol.replace(/_ID$/i, ''));
          badCols[keyCol] = true;
          counts.dupFail++;
        } else {
          seenKeys[k] = true;
        }
      }

      rowMeta.push({ idx: i, row: r, issues: issues, badCols: badCols });
    }

    var flagged = rowMeta.filter(function (x) { return x.issues.length > 0; });
    return {
      cols: cols,
      keyCol: keyCol,
      dateCol: dateCol,
      numCol: numCol,
      rowMeta: rowMeta,
      flaggedCount: flagged.length,
      cleanCount: rows.length - flagged.length,
      counts: counts
    };
  }

  function renderRulesPanel(evalRes) {
    var activeOn = Object.values(state.rules).filter(Boolean).length;
    document.getElementById('rulesCountPill').textContent = activeOn + ' / 4 ON';
    document.getElementById('kpiRules').textContent = activeOn + ' / 4';

    var total = state.rawRows.length;
    var items = [
      {
        key: 'required',
        title: 'Required columns',
        desc: 'Enforce non-empty values across ' + (evalRes.cols.slice(0, 4).join(', ') || 'all fields'),
        fails: evalRes.counts.requiredFail
      },
      {
        key: 'isoDate',
        title: 'Date ISO normalization',
        desc: evalRes.dateCol ? ('Validate ' + evalRes.dateCol + ' as YYYY-MM-DD (flag MM/DD/YYYY)') : 'Auto-detect & enforce ISO-8601 dates',
        fails: evalRes.counts.dateFail
      },
      {
        key: 'bounds',
        title: 'Numeric bounds',
        desc: evalRes.numCol ? (evalRes.numCol + ' > 0.00 and <= 25,000.00') : 'Positive numeric bounds check',
        fails: evalRes.counts.boundsFail
      },
      {
        key: 'duplicates',
        title: 'Duplicate key check',
        desc: evalRes.keyCol ? ('Flag colliding ' + evalRes.keyCol + ' entries') : 'Flag duplicate primary keys',
        fails: evalRes.counts.dupFail
      }
    ];

    var html = items.map(function (it) {
      var on = !!state.rules[it.key];
      var badgeCls = !on ? 'off' : (it.fails > 0 ? 'warn' : 'pass');
      var badgeTxt = !on ? 'off' : (it.fails > 0 ? (it.fails + ' warn') : (total + ' pass'));
      return '<label class="rule-item">' +
        '<div class="rule-info">' +
          '<div class="rule-title-row"><span class="rule-title">' + esc(it.title) + '</span><span class="rule-badge ' + badgeCls + '">' + esc(badgeTxt) + '</span></div>' +
          '<div class="rule-desc">' + esc(it.desc) + '</div>' +
        '</div>' +
        '<input type="checkbox" class="rule-check" data-rule="' + it.key + '" ' + (on ? 'checked' : '') + ' />' +
      '</label>';
    }).join('');

    var wrap = document.getElementById('rulesList');
    wrap.innerHTML = html;
    wrap.querySelectorAll('.rule-check').forEach(function (chk) {
      chk.addEventListener('change', function () {
        state.rules[this.getAttribute('data-rule')] = this.checked;
        renderWorkspace();
      });
    });
  }

  function renderGrid(evalRes) {
    var tableWrap = document.getElementById('gridTableWrap');
    var yamlPanel = document.getElementById('yamlPanel');
    var counter = document.getElementById('gridCounter');

    if (state.activeView === 'yaml') {
      tableWrap.style.display = 'none';
      yamlPanel.style.display = 'flex';
      counter.textContent = 'Editing declarative YAML config';
      return;
    }

    tableWrap.style.display = 'block';
    yamlPanel.style.display = 'none';

    if (state.activeView === 'transformed') {
      var tRows = state.transformedRows || [];
      if (!tRows.length) {
        counter.textContent = 'Click "Transform & Normalize" to run the Python YAML engine';
        tableWrap.innerHTML = '<div style="padding:36px 20px;text-align:center;color:var(--muted);font-family:JetBrains Mono,monospace;font-size:12.5px;">No transformed output yet — click <strong>▶ Transform &amp; Normalize</strong> below to execute the YAML pipeline.</div>';
        return;
      }
      var tCols = Object.keys(tRows[0]);
      counter.textContent = 'Showing ' + tRows.length + ' transformed rows';
      var tHead = '<tr><th>ROW</th>' + tCols.map(function (c) {
        var tp = inferColType(tRows, c);
        var numCls = (tp === 'INT' || tp === 'DECIMAL') ? ' class="num"' : '';
        return '<th' + numCls + '>' + esc(c) + '<span class="type-pill">' + tp + '</span></th>';
      }).join('') + '<th>STATUS</th></tr>';
      var tBody = tRows.map(function (r, idx) {
        var rowNum = String(idx + 1).padStart(3, '0');
        return '<tr><td class="row-idx">' + rowNum + '</td>' +
          tCols.map(function (c) {
            var tp = inferColType(tRows, c);
            var numCls = (tp === 'INT' || tp === 'DECIMAL') ? ' class="num"' : '';
            return '<td' + numCls + '>' + formatCell(r[c], tp) + '</td>';
          }).join('') +
          '<td><span class="status-pill ok">✓ Clean</span></td></tr>';
      }).join('');
      tableWrap.innerHTML = '<table class="sheet-grid"><thead>' + tHead + '</thead><tbody>' + tBody + '</tbody></table>';
      return;
    }

    var list = state.activeView === 'flagged'
      ? evalRes.rowMeta.filter(function (x) { return x.issues.length > 0; })
      : evalRes.rowMeta;

    counter.textContent = 'Showing rows 1–' + list.length + ' of ' + state.rawRows.length;

    if (!list.length) {
      tableWrap.innerHTML = '<div style="padding:36px 20px;text-align:center;color:var(--brand);font-family:JetBrains Mono,monospace;font-size:12.5px;">✓ Zero flagged rows under active validation rules.</div>';
      return;
    }

    var cols = evalRes.cols;
    var types = {};
    cols.forEach(function (c) { types[c] = inferColType(state.rawRows, c); });

    var head = '<tr><th>ROW</th>' + cols.map(function (c) {
      var numCls = (types[c] === 'INT' || types[c] === 'DECIMAL') ? ' class="num"' : '';
      return '<th' + numCls + '>' + esc(c) + '<span class="type-pill">' + types[c] + '</span></th>';
    }).join('') + '<th>STATUS</th></tr>';

    var body = list.map(function (item) {
      var rowNum = String(item.idx + 1).padStart(3, '0');
      var isFlag = item.issues.length > 0;
      var statusCell = isFlag
        ? '<span class="status-pill err">⚠ ' + esc(item.issues[0]) + '</span>'
        : '<span class="status-pill ok">✓ Valid</span>';
      return '<tr class="' + (isFlag ? 'is-flagged' : '') + '"><td class="row-idx">' + rowNum + '</td>' +
        cols.map(function (c) {
          var numCls = (types[c] === 'INT' || types[c] === 'DECIMAL') ? 'num' : '';
          var cellTxt = formatCell(item.row[c], types[c]);
          var inner = item.badCols[c] ? '<span class="cell-bad">' + cellTxt + '</span>' : cellTxt;
          return '<td class="' + numCls + '">' + inner + '</td>';
        }).join('') +
        '<td>' + statusCell + '</td></tr>';
    }).join('');

    tableWrap.innerHTML = '<table class="sheet-grid"><thead>' + head + '</thead><tbody>' + body + '</tbody></table>';
  }

  function renderWorkspace() {
    var evalRes = evaluateValidation();
    var total = state.rawRows.length;
    var cleanPct = total ? ((evalRes.cleanCount / total) * 100).toFixed(1) + '%' : '—';

    document.getElementById('kpiCleanPct').textContent = cleanPct;
    document.getElementById('kpiFields').textContent = evalRes.cols.length + ' fields';
    var flEl = document.getElementById('kpiFlagged');
    flEl.textContent = evalRes.flaggedCount + (evalRes.flaggedCount === 1 ? ' row' : ' rows');
    flEl.className = evalRes.flaggedCount > 0 ? 'warn' : 'ok';

    document.getElementById('tabFlagged').textContent = 'Flagged (' + evalRes.flaggedCount + ')';

    renderRulesPanel(evalRes);
    renderGrid(evalRes);
  }

  function renderPresetPills() {
    var wrap = document.getElementById('presetPills');
    wrap.innerHTML = state.presets.map(function (p) {
      var active = (state.mode === 'preset' && state.presetId === p.id) ? ' is-active' : '';
      var shortLabel = p.id === 'painting-inventory' ? 'Painting Q4' : p.id === 'ecommerce-sales' ? 'E-Commerce' : 'HR Payroll';
      return '<button type="button" class="preset-chip' + active + '" data-pid="' + esc(p.id) + '">' + esc(shortLabel) + '</button>';
    }).join('');
    wrap.querySelectorAll('.preset-chip').forEach(function (btn) {
      btn.addEventListener('click', function () {
        loadPreset(this.getAttribute('data-pid'));
      });
    });
  }

  function loadPreset(id) {
    var p = state.presets.find(function (x) { return x.id === id; }) || state.presets[0];
    if (!p) return;
    state.mode = 'preset';
    state.presetId = p.id;
    state.uploadedFile = null;
    state.filename = p.filename || (p.id + '.xlsx');
    state.sheets = [p.sheet_name || 'Sheet1'];
    state.activeSheet = p.sheet_name || 'Sheet1';
    state.rawRows = p.sample_rows || [];
    state.transformedRows = [];
    state.lastPlan = null;
    state.keyCol = p.key_column;
    state.dateCol = p.date_column;
    state.numCol = p.numeric_column;

    document.getElementById('fileName').textContent = state.filename;
    document.getElementById('fileMeta').textContent = '1 sheet · ' + state.rawRows.length + ' rows · Built-in sample';
    document.getElementById('parsedBadge').textContent = '● Parsed';
    renderSheetDropdown();
    document.getElementById('yamlEditor').value = p.config_yaml;

    if (state.activeView === 'transformed') {
      state.activeView = 'all';
      syncViewTabs();
    }
    setStage(2);
    renderPresetPills();
    renderWorkspace();
  }

  function syncViewTabs() {
    document.querySelectorAll('[data-view]').forEach(function (btn) {
      btn.classList.toggle('is-active', btn.getAttribute('data-view') === state.activeView);
    });
  }

  async function validateYamlOnly() {
    var res = await fetch('/api/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    var data = await res.json();
    if (!res.ok) return showToast(false, 'YAML validation error: ' + (data.detail || 'Invalid config'));
    state.lastPlan = data.plans;
    showToast(true, 'YAML schema valid · ' + data.plans.map(function (p) { return p.name + ' (' + p.columns.length + ' cols)'; }).join(', '));
  }

  async function runTransformation() {
    if (state.mode === 'upload' && state.uploadedFile) {
      await exportCleanXlsx();
      return;
    }
    var res = await fetch('/api/presets/' + state.presetId + '/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    var data = await res.json();
    if (!res.ok) return showToast(false, 'Pipeline error: ' + (data.detail || 'Execution failed'));
    state.transformedRows = data.rows || [];
    state.lastPlan = data.plan;
    state.activeView = 'transformed';
    syncViewTabs();
    setStage(3);
    renderWorkspace();
    showToast(true, 'Pipeline executed cleanly · ' + state.transformedRows.length + ' normalized rows ready to export.');
  }

  function downloadCsv() {
    var rows = state.transformedRows.length ? state.transformedRows : state.rawRows;
    if (!rows.length) return showToast(false, 'No rows available to export.');
    var cols = Object.keys(rows[0]);
    var csv = [cols.join(',')].concat(
      rows.map(function (r) {
        return cols.map(function (c) { return '"' + String(r[c] == null ? '' : r[c]).replace(/"/g, '""') + '"'; }).join(',');
      })
    ).join('\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = (state.filename.replace(/\.(xlsx|csv)$/i, '') || 'dataset') + '_validated.csv';
    a.click();
    URL.revokeObjectURL(url);
    setStage(4);
    showToast(true, 'Validated CSV exported cleanly (' + rows.length + ' rows).');
  }

  async function exportCleanXlsx() {
    if (state.mode === 'upload' && state.uploadedFile) {
      if (!state.uploadedFile.name.toLowerCase().endsWith('.xlsx')) {
        return downloadCsv();
      }
      var form = new FormData();
      form.append('file', state.uploadedFile);
      form.append('config_yaml', document.getElementById('yamlEditor').value);
      var upRes = await fetch('/api/transform', { method: 'POST', body: form });
      if (!upRes.ok) {
        var err = await upRes.json().catch(function () { return {}; });
        return showToast(false, 'Transform error: ' + (err.detail || upRes.statusText));
      }
      var upBlob = await upRes.blob();
      var upUrl = URL.createObjectURL(upBlob);
      var ua = document.createElement('a');
      ua.href = upUrl;
      ua.download = state.filename.replace(/\.xlsx$/i, '') + '_clean.xlsx';
      ua.click();
      URL.revokeObjectURL(upUrl);
      setStage(4);
      showToast(true, 'Uploaded workbook transformed via Python engine and downloaded.');
      return;
    }

    var res = await fetch('/api/presets/' + state.presetId + '/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    if (!res.ok) {
      var d = await res.json().catch(function () { return {}; });
      return showToast(false, 'Export error: ' + (d.detail || 'Could not generate .xlsx'));
    }
    var blob = await res.blob();
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = state.presetId + '_clean.xlsx';
    a.click();
    URL.revokeObjectURL(url);
    setStage(4);
    showToast(true, 'Clean .xlsx workbook generated and downloaded.');
  }

  async function inspectUploadedFile(file, requestedSheet) {
    if (!file) return;
    var form = new FormData();
    form.append('file', file);
    if (requestedSheet) form.append('sheet', requestedSheet);

    var res = await fetch('/api/inspect', { method: 'POST', body: form });
    var data = await res.json();
    if (!res.ok) return showToast(false, 'Parse error: ' + (data.detail || 'Invalid workbook'));

    state.mode = 'upload';
    state.uploadedFile = file;
    state.filename = data.filename;
    state.sizeBytes = data.size_bytes;
    state.sheets = data.sheets;
    state.activeSheet = data.active_sheet;
    state.rawRows = data.rows || [];
    state.transformedRows = [];
    state.lastPlan = null;

    var detected = detectColumns(state.rawRows);
    state.keyCol = detected.keyCol;
    state.dateCol = detected.dateCol;
    state.numCol = detected.numCol;

    var kb = (data.size_bytes / 1024).toFixed(1) + ' KB';
    document.getElementById('fileName').textContent = data.filename;
    document.getElementById('fileMeta').textContent = data.sheets.length + (data.sheets.length === 1 ? ' sheet' : ' sheets') + ' · ' + data.total_rows + ' rows · ' + kb;
    document.getElementById('parsedBadge').textContent = '● Uploaded';
    renderSheetDropdown();
    document.getElementById('yamlEditor').value = data.starter_yaml;

    state.activeView = 'all';
    syncViewTabs();
    setStage(2);
    renderPresetPills();
    renderWorkspace();
    showToast(true, 'Parsed "' + data.filename + '" (' + data.total_rows + ' rows · sheet "' + data.active_sheet + '").');
  }

  function openMetadataModal() {
    var evalRes = evaluateValidation();
    var meta = {
      workbook: {
        filename: state.filename,
        mode: state.mode,
        active_sheet: state.activeSheet,
        sheets: state.sheets,
        total_rows: state.rawRows.length,
        columns: evalRes.cols,
        clean_rows: evalRes.cleanCount,
        flagged_rows: evalRes.flaggedCount,
        active_rules: state.rules
      },
      execution_plan: state.lastPlan || 'Click "Transform & Normalize" or "Validate YAML" to generate the step execution plan.'
    };
    document.getElementById('metaJsonPre').textContent = JSON.stringify(meta, null, 2);
    document.getElementById('metaModal').classList.add('is-open');
  }

  function closeMetadataModal() {
    document.getElementById('metaModal').classList.remove('is-open');
  }

  // Event wiring
  document.querySelectorAll('[data-view]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      state.activeView = this.getAttribute('data-view');
      syncViewTabs();
      renderWorkspace();
    });
  });

  document.getElementById('btnSampleCycle').addEventListener('click', function () {
    if (!state.presets.length) return;
    var idx = state.presets.findIndex(function (p) { return p.id === state.presetId; });
    var next = state.presets[(idx + 1) % state.presets.length];
    loadPreset(next.id);
    showToast(true, 'Loaded sample workbook: ' + next.filename);
  });

  function renderSheetDropdown() {
    var lbl = document.getElementById('sheetDdLabel');
    var menu = document.getElementById('sheetDdMenu');
    if (!lbl || !menu) return;
    lbl.textContent = state.activeSheet || 'Sheet1';
    menu.innerHTML = (state.sheets || ['Sheet1']).map(function (sh) {
      var sel = sh === state.activeSheet;
      return '<button type="button" class="sheet-dd-opt' + (sel ? ' is-selected' : '') + '" data-sheet="' + esc(sh) + '" role="option" aria-selected="' + (sel ? 'true' : 'false') + '">' +
        '<span>' + esc(sh) + '</span>' + (sel ? '<span>✓</span>' : '') +
      '</button>';
    }).join('');
    menu.querySelectorAll('.sheet-dd-opt').forEach(function (opt) {
      opt.addEventListener('click', function () {
        var picked = this.getAttribute('data-sheet');
        closeSheetDropdown();
        if (picked && picked !== state.activeSheet && state.mode === 'upload' && state.uploadedFile) {
          inspectUploadedFile(state.uploadedFile, picked);
        }
      });
    });
  }

  function closeSheetDropdown() {
    var dd = document.getElementById('sheetDd');
    var btn = document.getElementById('sheetDdBtn');
    if (dd) dd.classList.remove('is-open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }

  document.getElementById('sheetDdBtn').addEventListener('click', function (e) {
    e.stopPropagation();
    var dd = document.getElementById('sheetDd');
    var willOpen = !dd.classList.contains('is-open');
    dd.classList.toggle('is-open', willOpen);
    this.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
  });
  document.addEventListener('click', function (e) {
    var dd = document.getElementById('sheetDd');
    if (dd && !dd.contains(e.target)) closeSheetDropdown();
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { closeSheetDropdown(); closeMetadataModal(); }
  });

  var dropzone = document.getElementById('dropzone');
  var fileInput = document.getElementById('fileInput');
  fileInput.addEventListener('change', function (e) { inspectUploadedFile(e.target.files[0]); });
  dropzone.addEventListener('dragover', function (e) { e.preventDefault(); dropzone.classList.add('is-drag'); });
  dropzone.addEventListener('dragleave', function () { dropzone.classList.remove('is-drag'); });
  dropzone.addEventListener('drop', function (e) {
    e.preventDefault();
    dropzone.classList.remove('is-drag');
    if (e.dataTransfer.files && e.dataTransfer.files[0]) inspectUploadedFile(e.dataTransfer.files[0]);
  });

  document.getElementById('btnCopyMeta').addEventListener('click', function () {
    var btn = this;
    var txt = document.getElementById('metaJsonPre').textContent || '';
    if (navigator.clipboard) {
      navigator.clipboard.writeText(txt).then(function () {
        btn.textContent = 'Copied!';
        setTimeout(function () { btn.textContent = 'Copy JSON'; }, 1400);
      });
    }
  });
  document.getElementById('metaModal').addEventListener('click', function (e) {
    if (e.target === this) closeMetadataModal();
  });

  function syncThemeBtn() {
    var cur = document.documentElement.getAttribute('data-theme') || 'light';
    document.getElementById('btnTheme').textContent = cur === 'dark' ? '☀ Light' : '☾ Dark';
  }
  document.getElementById('btnTheme').addEventListener('click', function () {
    var cur = document.documentElement.getAttribute('data-theme') || 'light';
    var next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('edmarod-excel-theme', next); } catch (e) {}
    syncThemeBtn();
  });
  syncThemeBtn();

  // Boot
  (async function () {
    var res = await fetch('/api/presets');
    var data = await res.json();
    state.presets = data.presets || [];
    if (state.presets.length) loadPreset(state.presets[0].id);
  })();
</script>
</body>
</html>"""
