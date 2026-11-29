# Contexto del Repositorio: `excel-engine` (Ecosistema `edmarod.com`)

- **Rol:** Proyecto 4 (PILOTO Fase 4) — Excel Automation Engine (excel.edmarod.com).
- **Stack:** Python modular, reglas declarativas en YAML, validación/transformación de Excel, pytest, Docker, GitHub Actions -> GHCR (sha-<commit>).
- **Foco clave:** Validar todo el flujo CI/CD end-to-end. Exponer GET /health, límites estrictos de subida, datos 100% ficticios en demo y limpieza de temporales.
- **Docs bajo demanda:** README.md, .github/workflows/ci-cd.yml

## Reglas obligatorias (Gemini/Antigravity, Claude Code y OpenCode)
1. **Flujo Git estricto:** nunca trabajar directo sobre `main` ni modificar entornos `dev`/`prod` directamente. Crear rama (`feat/...`, `fix/...`, `docs/...`, `chore/...`) y abrir PR en GitHub.
2. **Commits atómicos y pequeños:** divide el trabajo en varios commits enfocados (< ~300 líneas de lógica por commit). Mensajes cortos en formato Conventional Commits (<=72 chars), ej.: `feat(excel-engine): add health endpoint`.
3. **Seguridad:** jamás leer, imprimir ni commitear `.env`, secretos o datos reales de terceros.
4. **Ahorro de tokens:** lee solo los archivos necesarios para la tarea actual; ignora lockfiles, builds y datasets pesados.
5. **Trazabilidad:** al cerrar un hito o decisión importante, sugiere una breve actualización en `../docs-hub/content/build-log/`.
