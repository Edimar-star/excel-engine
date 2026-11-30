# Arquitectura — Excel Automation Engine (`excel.edmarod.com`)

```text
Browser / API Client
        │ HTTPS
        ▼
Cloudflare Edge (WAF / TLS Strict)
        │ Cloudflare Tunnel
        ▼
Traefik / Coolify (VPS Ubuntu 26.04)
        │
        ▼
FastAPI + Uvicorn (non-root container)
   ├── GET /              -> Demo web interactiva (presets 100% ficticios)
   ├── GET /health        -> Healthcheck para Coolify y status.edmarod.com
   ├── GET /docs          -> Swagger / OpenAPI
   ├── POST /api/validate -> Schema + Semantic Validation + Explain plan
   └── POST /api/transform -> Sandbox TemporaryDirectory (max 5 MB, borrado automático)
        │
        ▼
Modular Engine (engine/)
   ├── loader/            -> ExcelLoader (openpyxl + pandas)
   ├── validation/        -> schema.py + semantic.py
   ├── executor/          -> PipelineExecutor -> ColumnExecutor -> StepExecutor
   ├── operations/        -> 12 operaciones + safe_eval AST (sin RCE)
   └── writer/            -> ExcelWriter (overwrite, append, templates)
```