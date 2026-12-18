# Sistema de apoyo a la investigación doctoral

Contexto completo del proyecto: [CLAUDE.md](CLAUDE.md).

| Carpeta | Contenido | Estado |
|---|---|---|
| `procesador/` | Procesador local (Python): texto por página, OCR, página impresa, fragmentos | Fase 1 · Paso 1, en curso |
| `db/` | Modelo de datos y migraciones (Supabase / PostgreSQL) | Fase 1 · Paso 2 |
| `backend/` | API (FastAPI) | Fase 1 · Paso 3 |
| `frontend/` | Interfaz web en español | Fase 1 · Paso 4 |
| `docs/` | Decisiones, esquemas, licencias e informes | — |
| `fixtures/` | Documentos de prueba del cliente. **No se versiona** (derechos de autor) | — |

## Procesador: preparar el entorno (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e "procesador[dev]"
.venv\Scripts\python -m pytest procesador
```
