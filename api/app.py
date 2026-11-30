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
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Excel Automation Engine — excel.edmarod.com</title>
  <style>
    :root { color-scheme: dark; --bg:#070b14; --card:#0f172a; --border:#1e293b; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --green:#22c55e; --red:#ef4444; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--text); }
    main { max-width:1100px; margin:0 auto; padding:32px 20px 64px; }
    header { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:24px; border-bottom:1px solid var(--border); padding-bottom:16px; }
    a { color:var(--accent); text-decoration:none; }
    .grid { display:grid; grid-template-columns:1fr 1fr; gap:18px; }
    @media (max-width:860px) { .grid { grid-template-columns:1fr; } }
    .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; }
    textarea { width:100%; min-height:360px; background:#060a12; color:#cbd5e1; border:1px solid var(--border); border-radius:8px; padding:12px; font-family:ui-monospace,Consolas,monospace; font-size:12.5px; line-height:1.45; }
    select, button { padding:9px 14px; border-radius:8px; border:1px solid var(--border); background:#111c33; color:var(--text); font-weight:600; cursor:pointer; }
    button.primary { background:var(--accent); color:#031525; border-color:var(--accent); }
    .actions { display:flex; gap:10px; flex-wrap:wrap; margin:12px 0; }
    table { width:100%; border-collapse:collapse; font-size:13px; margin-top:10px; }
    th, td { border:1px solid var(--border); padding:7px 9px; text-align:left; }
    th { background:#111c33; color:#f8fafc; }
    .msg { padding:10px 12px; border-radius:8px; font-size:13px; margin-top:10px; display:none; }
    .msg.ok { display:block; background:rgba(34,197,94,.12); border:1px solid var(--green); color:#86efac; }
    .msg.err { display:block; background:rgba(239,68,68,.12); border:1px solid var(--red); color:#fca5a5; }
    .muted { color:var(--muted); font-size:13px; }
  </style>
</head>
<body>
<main>
  <header>
    <div>
      <h1 style="margin:0;font-size:1.4rem;">Excel Automation Engine</h1>
      <div class="muted">Motor declarativo Python + YAML · Demo interactiva con datos 100% ficticios</div>
    </div>
    <div style="display:flex;gap:14px;font-size:14px;">
      <a href="/docs">Swagger API ↗</a>
      <a href="/health">/health</a>
      <a href="https://status.edmarod.com">Status</a>
      <a href="https://edmarod.com">← edmarod.com</a>
    </div>
  </header>

  <div class="card" style="margin-bottom:18px;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
      <div>
        <label for="presetSelect" style="font-weight:600;margin-right:8px;">Preset de ejemplo:</label>
        <select id="presetSelect"></select>
      </div>
      <div class="actions" style="margin:0;">
        <button onclick="validateYaml()">Validate &amp; Explain</button>
        <button class="primary" onclick="runPreset()">Run Transformation</button>
        <button onclick="downloadExcel()">Download .xlsx</button>
      </div>
    </div>
    <p id="presetDesc" class="muted" style="margin:10px 0 0;"></p>
    <div id="statusBox" class="msg"></div>
  </div>

  <div class="grid">
    <section class="card">
      <h2 style="margin-top:0;font-size:1rem;">Reglas YAML (editable)</h2>
      <textarea id="yamlEditor" spellcheck="false"></textarea>
    </section>
    <section class="card">
      <h2 style="margin-top:0;font-size:1rem;">Datos de entrada (ficticios)</h2>
      <div id="inputTable" style="overflow-x:auto;"></div>
      <h2 style="margin-top:20px;font-size:1rem;">Resultado transformado</h2>
      <div id="outputTable" style="overflow-x:auto;"><span class="muted">Pulsa "Run Transformation" para ver el resultado.</span></div>
    </section>
  </div>
</main>
<script>
  let presets = [];
  function renderTable(containerId, rows) {
    const el = document.getElementById(containerId);
    if (!rows || !rows.length) { el.innerHTML = '<span class="muted">Sin filas</span>'; return; }
    const cols = Object.keys(rows[0]);
    const head = '<tr>' + cols.map(c => '<th>' + c + '</th>').join('') + '</tr>';
    const body = rows.map(r => '<tr>' + cols.map(c => '<td>' + (r[c] ?? '') + '</td>').join('') + '</tr>').join('');
    el.innerHTML = '<table><thead>' + head + '</thead><tbody>' + body + '</tbody></table>';
  }
  function showMsg(ok, text) {
    const box = document.getElementById('statusBox');
    box.className = 'msg ' + (ok ? 'ok' : 'err');
    box.textContent = text;
  }
  function selectPreset(id) {
    const p = presets.find(x => x.id === id) || presets[0];
    if (!p) return;
    document.getElementById('presetDesc').textContent = p.description;
    document.getElementById('yamlEditor').value = p.config_yaml;
    renderTable('inputTable', p.sample_rows);
    document.getElementById('outputTable').innerHTML = '<span class="muted">Pulsa "Run Transformation" para ver el resultado.</span>';
    document.getElementById('statusBox').className = 'msg';
  }
  async function validateYaml() {
    const res = await fetch('/api/validate', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    const data = await res.json();
    if (!res.ok) return showMsg(false, 'Error: ' + (data.detail || 'Config inválida'));
    showMsg(true, 'YAML válido · Output planificado: ' + data.plans.map(p => p.name + ' (' + p.columns.length + ' columnas)').join(', '));
  }
  async function runPreset() {
    const id = document.getElementById('presetSelect').value;
    const res = await fetch('/api/presets/' + id + '/run', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    const data = await res.json();
    if (!res.ok) return showMsg(false, 'Error: ' + (data.detail || 'Fallo al ejecutar'));
    renderTable('outputTable', data.rows);
    showMsg(true, 'Transformación ejecutada con éxito (' + data.rows.length + ' filas generadas).');
  }
  async function downloadExcel() {
    const id = document.getElementById('presetSelect').value;
    const res = await fetch('/api/presets/' + id + '/download', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ config_yaml: document.getElementById('yamlEditor').value })
    });
    if (!res.ok) { const d = await res.json(); return showMsg(false, 'Error: ' + (d.detail || 'No se pudo generar')); }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = id + '_transformed.xlsx'; a.click();
    URL.revokeObjectURL(url);
    showMsg(true, 'Archivo .xlsx generado y descargado.');
  }
  (async () => {
    const res = await fetch('/api/presets');
    const data = await res.json();
    presets = data.presets || [];
    const sel = document.getElementById('presetSelect');
    sel.innerHTML = presets.map(p => '<option value="' + p.id + '">' + p.title + '</option>').join('');
    sel.addEventListener('change', () => selectPreset(sel.value));
    if (presets.length) { selectPreset(presets[0].id); runPreset(); }
  })();
</script>
</body>
</html>"""