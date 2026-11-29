# Excel Automation Engine (Proyecto Piloto)

- **Dominio:** `https://excel.edmarod.com`
- **Fase:** Fase 4 (Piloto)
- **Hosting:** VPS (Coolify + Docker + GHCR)

## Resumen

Motor modular en Python + YAML para validacion y transformacion de archivos Excel. Proyecto piloto para validar CI/CD, tags inmutables en GHCR, healthchecks, rollback y Live Status.

## Estandar de despliegue (edmarod.com)

- Endpoint de salud obligatorio: `GET /health` (HTTP 200)
- Secretos gestionados fuera de Git (ver `.env.example`)
- Imagenes publicadas en GHCR con tags inmutables `sha-<commit>` (cuando aplica VPS)
