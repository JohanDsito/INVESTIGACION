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

## Procesador: uso

```powershell
.venv\Scripts\python -m processor procesar "ruta\al\libro.pdf" --salida salida --doc-id DOC-001
```

Opciones: `--ajuste ajuste.json` (ajuste manual de páginas), `--idiomas spa+eng+fra`, `--dpi 300`,
`--tamano 1000` y `--solapamiento 200` (fragmentos, en caracteres).

- Genera `salida/<nombre del PDF>.json`. Esquema: [docs/esquema_json.md](docs/esquema_json.md).
- Si se interrumpe (Ctrl+C, apagón), repetir el mismo comando continúa donde quedó.
- El OCR necesita Tesseract y los datos de idioma (ver CLAUDE.md §12).
