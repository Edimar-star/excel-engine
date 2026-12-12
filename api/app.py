from __future__ import annotations
import io
import os
import tempfile
from pathlib import Path
from typing import Any, Dict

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
    title="Excel Automation Engine — edmarod.com",
    description="Declarative YAML + Python engine for validating and transforming Excel pipelines.",
    version="1.0.0",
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


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "excel-engine", "version": "1.0.0"}


@app.get("/api/presets")
def list_presets():
    return {
        "presets": [
            {
                "id": p["id"],
                "title": p["title"],
                "description": p["description"],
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
        raise HTTPException(status_code=400, detail="Only .xlsx files are supported in demo mode")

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
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Excel Automation Engine — excel.edmarod.com</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #f8f7f4;
      --surface: #ffffff;
      --surface-soft: #f3f1eb;
      --border: #e5e1d8;
      --border-strong: #d3cdc0;
      --ink: #111827;
      --ink-body: #374151;
      --ink-muted: #6b7280;
      --navy: #1e3a5f;
      --navy-hover: #152b47;
      --terracotta: #c2410c;
      --emerald: #059669;
      --font-sans: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
      --font-mono: 'JetBrains Mono', ui-monospace, monospace;
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }
    a { color: var(--navy); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .container { max-width: 1200px; margin: 0 auto; padding: 0 24px; }

    /* Sticky Ecosystem Header */
    .topbar {
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(248, 247, 244, 0.9);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
    }
    .topbar-inner {
      display: flex;
      align-items: center;
      justify-content: space-between;
      min-height: 64px;
      gap: 16px;
      flex-wrap: wrap;
      padding: 8px 0;
    }
    .brand { display: inline-flex; align-items: center; gap: 10px; font-weight: 800; font-size: 15px; color: var(--ink); }
    .brand:hover { text-decoration: none; }
    .brand-badge {
      width: 32px; height: 32px; border-radius: 8px;
      background: var(--navy); color: #ffffff;
      font-family: var(--font-mono); font-weight: 700; font-size: 12.5px;
      display: grid; place-items: center;
    }
    .brand-slash { color: var(--ink-muted); font-weight: 500; margin: 0 2px; }
    .nav-links { display: flex; align-items: center; gap: 20px; font-size: 13.5px; font-weight: 600; flex-wrap: wrap; }
    .nav-links a { color: var(--ink-body); padding: 4px 0; }
    .nav-links a.is-active { color: var(--navy); border-bottom: 2px solid var(--navy); }
    .nav-links a:hover { color: var(--navy); text-decoration: none; }
    .top-actions { display: flex; align-items: center; gap: 8px; }

    main { padding: 26px 0 48px; display: flex; flex-direction: column; gap: 20px; }

    /* 4-Stage Pipeline Stepper */
    .stepper {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 14px 20px;
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      box-shadow: 0 1px 2px rgba(17, 24, 39, 0.03);
    }
    .step-item { display: flex; align-items: center; gap: 11px; min-width: 0; }
    .step-num {
      width: 28px; height: 28px; border-radius: 50%;
      font-family: var(--font-mono); font-size: 11.5px; font-weight: 700;
      display: grid; place-items: center; flex-shrink: 0;
      background: var(--surface-soft); border: 1px solid var(--border-strong); color: var(--ink-muted);
    }
    .step-item.is-done .step-num { background: #ecfdf5; border-color: #a7f3d0; color: var(--emerald); }
    .step-item.is-active .step-num { background: var(--navy); border-color: var(--navy); color: #ffffff; }
    .step-meta small { display: block; font-family: var(--font-mono); font-size: 10px; font-weight: 700; letter-spacing: 0.06em; color: var(--ink-muted); }
    .step-item.is-done .step-meta small { color: var(--emerald); }
    .step-item.is-active .step-meta small { color: var(--navy); }
    .step-meta strong { display: block; font-size: 13px; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    /* 2-Column Workbench */
    .workbench {
      display: grid;
      grid-template-columns: minmax(320px, 410px) minmax(0, 1fr);
      gap: 20px;
      align-items: start;
    }
    .col-stack { display: flex; flex-direction: column; gap: 16px; min-width: 0; }

    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 20px;
      box-shadow: 0 1px 2px rgba(17, 24, 39, 0.03);
    }
    .card-head {
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      margin-bottom: 12px; flex-wrap: wrap;
    }
    .card-head h2 { margin: 0; font-size: 15px; font-weight: 800; color: var(--ink); }
    .kicker-pill {
      font-family: var(--font-mono); font-size: 10.5px; font-weight: 700;
      padding: 2px 8px; border-radius: 999px;
      background: var(--surface-soft); border: 1px solid var(--border); color: var(--ink-body);
    }
    .kicker-pill.is-green { background: #ecfdf5; border-color: #a7f3d0; color: var(--emerald); }

    /* Dropzone */
    .dropzone {
      border: 1.5px dashed var(--border-strong);
      border-radius: 12px;
      padding: 18px 16px;
      text-align: center;
      background: #fbfaf7;
      cursor: pointer;
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    .dropzone:hover, .dropzone.is-drag { border-color: var(--navy); background: #f0f4f8; }
    .dropzone strong { display: block; font-size: 13.5px; color: var(--ink); margin-top: 6px; }
    .dropzone span { display: block; font-size: 12px; color: var(--ink-muted); margin-top: 2px; }
    .dropzone input { display: none; }

    /* Controls */
    select, button {
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 700;
      padding: 8px 13px;
      border-radius: 9px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--ink);
      cursor: pointer;
      transition: border-color 0.14s ease, background 0.14s ease, transform 0.12s ease;
    }
    select { width: 100%; font-weight: 600; }
    button:hover { border-color: var(--navy); color: var(--navy); }
    button.btn-primary { background: var(--navy); border-color: var(--navy); color: #ffffff; }
    button.btn-primary:hover { background: var(--navy-hover); color: #ffffff; transform: translateY(-1px); }
    button.btn-accent { background: #fff7ed; border-color: #fed7aa; color: var(--terracotta); }
    button.btn-accent:hover { border-color: var(--terracotta); color: var(--terracotta); }

    textarea#yamlEditor {
      width: 100%;
      min-height: 310px;
      background: #fbfaf7;
      color: #1f2937;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
      font-family: var(--font-mono);
      font-size: 12px;
      line-height: 1.5;
      resize: vertical;
    }
    textarea#yamlEditor:focus { outline: 2px solid rgba(30, 58, 95, 0.25); border-color: var(--navy); }

    /* Right Inspector KPI Strip */
    .kpi-strip {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
    }
    .kpi-box {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 13px 15px;
    }
    .kpi-box span { display: block; font-size: 11.5px; color: var(--ink-muted); font-weight: 600; }
    .kpi-box strong { display: block; font-family: var(--font-mono); font-size: 18px; font-weight: 700; margin-top: 3px; color: var(--ink); }
    .kpi-box strong.is-green { color: var(--emerald); }
    .kpi-box strong.is-warn { color: var(--terracotta); }

    /* Tabs & Spreadsheet Grid */
    .tab-group {
      display: inline-flex;
      padding: 3px;
      border-radius: 9px;
      background: var(--surface-soft);
      border: 1px solid var(--border);
      gap: 2px;
    }
    .tab-btn {
      border: none;
      background: transparent;
      color: var(--ink-body);
      font-family: var(--font-mono);
      font-size: 11.5px;
      padding: 5px 10px;
      border-radius: 7px;
    }
    .tab-btn.is-active { background: var(--navy); color: #ffffff; }
    .tab-btn.is-active:hover { color: #ffffff; }

    .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { border-bottom: 1px solid var(--border); padding: 9px 11px; text-align: left; white-space: nowrap; }
    tr:last-child td { border-bottom: none; }
    th {
      background: var(--surface-soft);
      color: var(--ink-body);
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    tbody tr:hover { background: #fbfaf7; }
    .type-tag {
      margin-left: 5px;
      padding: 1px 5px;
      border-radius: 4px;
      background: #ffffff;
      border: 1px solid var(--border);
      font-size: 9.5px;
      color: var(--ink-muted);
    }
    .status-ok {
      display: inline-block;
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 999px;
      background: #ecfdf5;
      color: var(--emerald);
      border: 1px solid #a7f3d0;
    }
    pre.plan-pre {
      margin: 0;
      padding: 14px;
      background: #fbfaf7;
      font-family: var(--font-mono);
      font-size: 11.5px;
      line-height: 1.5;
      color: var(--ink-body);
      overflow-x: auto;
    }

    .msg {
      padding: 10px 14px;
      border-radius: 10px;
      font-size: 13px;
      font-weight: 600;
      display: none;
    }
    .msg.ok { display: block; background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; }
    .msg.err { display: block; background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }

    .action-bar {
      display: flex;
      justify-content: flex-end;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
      margin-top: 14px;
    }
    .muted { color: var(--ink-muted); font-size: 12.5px; }

    footer {
      border-top: 1px solid var(--border);
      background: var(--surface);
      padding: 20px 0;
      font-size: 12.5px;
      color: var(--ink-muted);
    }
    .footer-inner { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
    .footer-links { display: flex; gap: 16px; flex-wrap: wrap; }
    .footer-links a { color: var(--ink-body); font-weight: 600; }

    @media (max-width: 960px) {
      .stepper, .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .workbench { grid-template-columns: 1fr; }
    }
    @media (max-width: 600px) {
      .container { padding: 0 16px; }
      .nav-links { display: none; }
      .stepper, .kpi-strip { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="container topbar-inner">
      <a class="brand" href="/">
        <span class="brand-badge">ER</span>
        <span>edmarod.com<span class="brand-slash">/</span>Excel Engine</span>
      </a>
      <nav class="nav-links" aria-label="Ecosystem navigation">
        <a href="https://edmarod.com">Portfolio</a>
        <a href="https://docs.edmarod.com">Docs</a>
        <a href="/" class="is-active">Excel</a>
        <a href="https://data.edmarod.com">Data</a>
        <a href="https://support.edmarod.com">Support</a>
      </nav>
      <div class="top-actions">
        <a href="/docs" style="font-family:var(--font-mono);font-size:12px;font-weight:700;">Swagger API ↗</a>
        <button type="button" onclick="loadNextPreset()">Try Sample Workbook</button>
      </div>
    </div>
  </header>

  <main class="container">
    <!-- 4-Stage Pipeline Stepper -->
    <section class="stepper" aria-label="Pipeline stages">
      <div class="step-item is-done" id="step-1">
        <span class="step-num">✓</span>
        <div class="step-meta"><small>01 · COMPLETED</small><strong>Load Workbook / Preset</strong></div>
      </div>
      <div class="step-item is-active" id="step-2">
        <span class="step-num">02</span>
        <div class="step-meta"><small>02 · VALIDATION</small><strong>Schema &amp; YAML Rules</strong></div>
      </div>
      <div class="step-item" id="step-3">
        <span class="step-num">03</span>
        <div class="step-meta"><small>03 · PIPELINE</small><strong>Transform &amp; Normalize</strong></div>
      </div>
      <div class="step-item" id="step-4">
        <span class="step-num">04</span>
        <div class="step-meta"><small>04 · OUTPUT</small><strong>Export Clean .xlsx / CSV</strong></div>
      </div>
    </section>

    <div id="statusBox" class="msg"></div>

    <div class="workbench">
      <!-- Left Ingestion & YAML Rules Panel -->
      <div class="col-stack">
        <section class="card">
          <div class="card-head">
            <h2>Workbook Source</h2>
            <span class="kicker-pill is-green" id="sourceBadge">● Sample Loaded</span>
          </div>
          <label for="presetSelect" class="muted" style="display:block;margin-bottom:6px;font-weight:600;">Built-in Demo Preset</label>
          <select id="presetSelect"></select>
          <p id="presetDesc" class="muted" style="margin:8px 0 14px;"></p>

          <label class="dropzone" id="dropzone">
            <input type="file" id="xlsxFileInput" accept=".xlsx" />
            <div style="font-size:20px;">📄</div>
            <strong>Upload your own .xlsx workbook</strong>
            <span id="uploadFileName">Max 5 MB · Runs POST /api/transform with your YAML below</span>
          </label>
          <div id="uploadActionWrap" style="display:none;margin-top:10px;">
            <button type="button" class="btn-primary" style="width:100%;" onclick="transformUploadedFile()">Transform Uploaded .xlsx &amp; Download</button>
          </div>
        </section>

        <section class="card">
          <div class="card-head">
            <h2>Declarative YAML Rules</h2>
            <span class="kicker-pill">Safe AST Eval</span>
          </div>
          <textarea id="yamlEditor" spellcheck="false" aria-label="YAML Pipeline Configuration"></textarea>
          <div class="action-bar" style="justify-content:space-between;margin-top:12px;">
            <button type="button" onclick="validateYaml()">Validate &amp; Explain</button>
            <button type="button" class="btn-primary" onclick="runPreset()">Run Transformation ▶</button>
          </div>
        </section>
      </div>

      <!-- Right Inspector & Preview Grid -->
      <div class="col-stack">
        <section class="kpi-strip">
          <div class="kpi-box"><span>Input Rows</span><strong id="kpiInputRows">—</strong></div>
          <div class="kpi-box"><span>Clean Output Rows</span><strong id="kpiOutputRows" class="is-green">—</strong></div>
          <div class="kpi-box"><span>Output Columns</span><strong id="kpiCols">—</strong></div>
          <div class="kpi-box"><span>Schema Status</span><strong id="kpiState" class="is-green">Ready</strong></div>
        </section>

        <section class="card">
          <div class="card-head">
            <div>
              <h2>Data Preview &amp; Transformation Grid</h2>
              <div class="muted" id="gridSubtitle">Interactive preview of declarative Python + YAML pipeline execution</div>
            </div>
            <div class="tab-group" role="tablist">
              <button type="button" class="tab-btn is-active" id="tab-output" onclick="switchTab('output')">Transformed Output</button>
              <button type="button" class="tab-btn" id="tab-input" onclick="switchTab('input')">Input Sample</button>
              <button type="button" class="tab-btn" id="tab-plan" onclick="switchTab('plan')">Execution Plan</button>
            </div>
          </div>

          <div id="panel-output" class="table-wrap"></div>
          <div id="panel-input" class="table-wrap" style="display:none;"></div>
          <div id="panel-plan" class="table-wrap" style="display:none;">
            <pre class="plan-pre" id="planJsonPre">Run Validate or Transformation to inspect the execution plan.</pre>
          </div>

          <div class="action-bar">
            <button type="button" onclick="switchTab('plan')">View Execution Plan</button>
            <button type="button" onclick="downloadCsv()">Download Validated CSV</button>
            <button type="button" class="btn-primary" onclick="downloadExcel()">↓ Export Clean XLSX</button>
          </div>
        </section>
      </div>
    </div>
  </main>

  <footer>
    <div class="container footer-inner">
      <span><strong>edmarod.com</strong> · Declarative Python + YAML Excel Automation Engine (Zero-RCE Safe AST)</span>
      <div class="footer-links">
        <a href="https://edmarod.com">Portfolio</a>
        <a href="https://docs.edmarod.com">Docs</a>
        <a href="https://status.edmarod.com">Status</a>
        <a href="https://data.edmarod.com">Data</a>
        <a href="https://support.edmarod.com">Support</a>
        <a href="/docs">OpenAPI</a>
      </div>
    </div>
  </footer>

<script>
  let presets = [];
  let lastOutputRows = [];
  let lastPlan = null;
  let uploadedFile = null;

  function esc(v) {
    return String(v ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }

  function inferType(val) {
    if (typeof val === 'number') return Number.isInteger(val) ? 'INT' : 'DECIMAL';
    if (typeof val === 'string' && /^\\d{4}-\\d{2}-\\d{2}/.test(val)) return 'ISO_DATE';
    return 'STRING';
  }

  function setStage(stage) {
    for (let i = 1; i <= 4; i++) {
      const el = document.getElementById('step-' + i);
      el.classList.remove('is-done', 'is-active');
      const num = el.querySelector('.step-num');
      if (i < stage) { el.classList.add('is-done'); num.textContent = '✓'; }
      else if (i === stage) { el.classList.add('is-active'); num.textContent = '0' + i; }
      else { num.textContent = '0' + i; }
    }
  }

  function switchTab(tab) {
    ['output', 'input', 'plan'].forEach(t => {
      document.getElementById('panel-' + t).style.display = t === tab ? 'block' : 'none';
      document.getElementById('tab-' + t).classList.toggle('is-active', t === tab);
    });
  }

  function renderTable(containerId, rows, withStatus) {
    const el = document.getElementById(containerId);
    if (!rows || !rows.length) {
      el.innerHTML = '<div style="padding:18px;" class="muted">No rows available yet.</div>';
      return;
    }
    const cols = Object.keys(rows[0]);
    const head = '<tr><th>#</th>' + cols.map(c => '<th>' + esc(c) + '<span class="type-tag">' + inferType(rows[0][c]) + '</span></th>').join('') + (withStatus ? '<th>STATUS</th>' : '') + '</tr>';
    const body = rows.map((r, idx) =>
      '<tr><td style="font-family:var(--font-mono);color:var(--ink-muted);">00' + (idx + 1) + '</td>' +
      cols.map(c => '<td style="font-family:' + (typeof r[c] === 'number' ? 'var(--font-mono)' : 'inherit') + ';">' + esc(r[c]) + '</td>').join('') +
      (withStatus ? '<td><span class="status-ok">✓ Valid</span></td>' : '') +
      '</tr>'
    ).join('');
    el.innerHTML = '<table><thead>' + head + '</thead><tbody>' + body + '</tbody></table>';
  }

  function showMsg(ok, text) {
    const box = document.getElementById('statusBox');
    box.className = 'msg ' + (ok ? 'ok' : 'err');
    box.textContent = text;
    const kpi = document.getElementById('kpiState');
    kpi.textContent = ok ? 'Validated' : 'Error';
    kpi.className = ok ? 'is-green' : 'is-warn';
  }

  function selectPreset(id) {
    const p = presets.find(x => x.id === id) || presets[0];
    if (!p) return;
    document.getElementById('presetSelect').value = p.id;
    document.getElementById('presetDesc').textContent = p.description;
    document.getElementById('yamlEditor').value = p.config_yaml;
    document.getElementById('kpiInputRows').textContent = String((p.sample_rows || []).length);
    renderTable('panel-input', p.sample_rows, false);
    setStage(2);
  }

  function loadNextPreset() {
    if (!presets.length) return;
    const cur = document.getElementById('presetSelect').value;
    const idx = presets.findIndex(x => x.id === cur);
    const next = presets[(idx + 1) % presets.length];
    selectPreset(next.id);
    runPreset();
  }

  async function validateYaml() {
    const res = await fetch('/api/validate', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    const data = await res.json();
    if (!res.ok) return showMsg(false, 'Validation error: ' + (data.detail || 'Invalid YAML config'));
    lastPlan = data.plans;
    document.getElementById('planJsonPre').textContent = JSON.stringify(data.plans, null, 2);
    setStage(2);
    showMsg(true, 'YAML schema valid · Planned outputs: ' + data.plans.map(p => p.name + ' (' + p.columns.length + ' columns)').join(', '));
  }

  async function runPreset() {
    const id = document.getElementById('presetSelect').value;
    const res = await fetch('/api/presets/' + id + '/run', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    const data = await res.json();
    if (!res.ok) return showMsg(false, 'Execution error: ' + (data.detail || 'Pipeline failed'));
    lastOutputRows = data.rows || [];
    lastPlan = data.plan;
    document.getElementById('kpiOutputRows').textContent = String(lastOutputRows.length);
    document.getElementById('kpiCols').textContent = String((data.columns || []).length);
    document.getElementById('gridSubtitle').textContent = 'Output "' + data.output_name + '" · ' + lastOutputRows.length + ' clean rows generated';
    document.getElementById('planJsonPre').textContent = JSON.stringify(data.plan, null, 2);
    renderTable('panel-output', lastOutputRows, true);
    switchTab('output');
    setStage(3);
    showMsg(true, 'Pipeline executed cleanly (' + lastOutputRows.length + ' transformed rows ready to export).');
  }

  function downloadCsv() {
    if (!lastOutputRows.length) return showMsg(false, 'Run a transformation first to export CSV.');
    const cols = Object.keys(lastOutputRows[0]);
    const csv = [cols.join(',')].concat(
      lastOutputRows.map(r => cols.map(c => '"' + String(r[c] ?? '').replace(/"/g, '""') + '"').join(','))
    ).join('\\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = 'validated_output.csv'; a.click();
    URL.revokeObjectURL(url);
    setStage(4);
    showMsg(true, 'Validated CSV exported cleanly.');
  }

  async function downloadExcel() {
    const id = document.getElementById('presetSelect').value;
    const res = await fetch('/api/presets/' + id + '/download', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    if (!res.ok) { const d = await res.json(); return showMsg(false, 'Export error: ' + (d.detail || 'Could not generate .xlsx')); }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = id + '_transformed.xlsx'; a.click();
    URL.revokeObjectURL(url);
    setStage(4);
    showMsg(true, 'Clean .xlsx workbook generated and downloaded.');
  }

  async function transformUploadedFile() {
    if (!uploadedFile) return showMsg(false, 'Select an .xlsx file first.');
    const form = new FormData();
    form.append('file', uploadedFile);
    form.append('config_yaml', document.getElementById('yamlEditor').value);
    const res = await fetch('/api/transform', { method: 'POST', body: form });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      return showMsg(false, 'Upload transform error: ' + (d.detail || res.statusText));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = 'transformed_output.xlsx'; a.click();
    URL.revokeObjectURL(url);
    setStage(4);
    showMsg(true, 'Uploaded workbook transformed and downloaded as transformed_output.xlsx.');
  }

  // Bind dropzone & file picker
  const fileInput = document.getElementById('xlsxFileInput');
  const dropzone = document.getElementById('dropzone');
  function handleFile(f) {
    if (!f) return;
    uploadedFile = f;
    document.getElementById('uploadFileName').textContent = f.name + ' (' + (f.size / 1024).toFixed(1) + ' KB)';
    document.getElementById('sourceBadge').textContent = '● Custom .xlsx';
    document.getElementById('uploadActionWrap').style.display = 'block';
  }
  fileInput.addEventListener('change', (e) => handleFile(e.target.files[0]));
  dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('is-drag'); });
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('is-drag'));
  dropzone.addEventListener('drop', (e) => {
    e.preventDefault(); dropzone.classList.remove('is-drag');
    if (e.dataTransfer && e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
  });

  (async () => {
    const res = await fetch('/api/presets');
    const data = await res.json();
    presets = data.presets || [];
    const sel = document.getElementById('presetSelect');
    sel.innerHTML = presets.map(p => '<option value="' + p.id + '">' + esc(p.title) + '</option>').join('');
    sel.addEventListener('change', () => { selectPreset(sel.value); runPreset(); });
    if (presets.length) { selectPreset(presets[0].id); runPreset(); }
  })();
</script>
</body>
</html>"""