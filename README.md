# Excel Automation Engine — `excel.edmarod.com` (Proyecto Piloto)

Motor modular en **Python + YAML** para validar, explicar y transformar archivos Excel, acompañado de una demo web interactiva con **FastAPI** y despliegue reproducible en **GHCR + Coolify**.

- **Demo en vivo:** `https://excel.edmarod.com`
- **API Docs (Swagger):** `https://excel.edmarod.com/docs`
- **Healthcheck:** `https://excel.edmarod.com/health`

## Características principales

- DSL declarativo en YAML con validación de esquema + semántica y modo `explain`.
- 12 operaciones modulares (`copy`, `map`, `compute`, `conditional`, `datetime_format`, `lookup`, `regex_extract`, `add_affix`, `remove_affix`, `filter`, `static`).
- **Seguridad:** evaluador de expresiones basado en **AST restringido** (reemplaza `pd.eval(engine="python")` para prevenir RCE) y procesamiento de subidas en `TemporaryDirectory` aislado (máx. 5 MB).
- **CI/CD:** `pytest` + build Docker en PRs; publicación automática de imagen inmutable `ghcr.io/edimar-star/excel-engine:sha-<commit>` al hacer merge a `main`.