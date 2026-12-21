# Sistema de apoyo a la investigación doctoral

Contexto completo del proyecto: [CLAUDE.md](CLAUDE.md).

| Carpeta | Contenido | Estado |
|---|---|---|
| `procesador/` | Procesador local (Python): texto por página, OCR, página impresa, fragmentos | Fase 1 · Paso 1, terminado |
| `db/` | Migraciones SQL del modelo de datos (Supabase / PostgreSQL) | Fase 1 · Paso 2, en curso |
| `backend/` | Paquete `api`: herramientas de base de datos (Paso 2) y API FastAPI (Paso 3) | Fase 1 · Paso 2, en curso |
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

## Base de datos: migraciones (backend)

Tablas, correspondencia con la matriz, reglas de ID y espacio: [docs/modelo_datos.md](docs/modelo_datos.md).

```powershell
.venv\Scripts\python -m pip install -e "backend[dev]"
.venv\Scripts\python -m pytest backend
.venv\Scripts\python -m api.db migrar
```

- La conexión sale de `DATABASE_URL` (variable de entorno o archivo `.env` de la raíz, que no se versiona).
  No se pasa por la línea de comandos y el comando nunca la imprime.
- `cargar-json ARCHIVO [--doc-id DOC-NNN] [--reemplazar]` carga el JSON del procesador (páginas y fragmentos).
  Sin DOC_ID, el sistema asigna el siguiente libre (después de DOC-063); un documento que ya está en la matriz
  se carga con su DOC_ID (`--doc-id DOC-012`).
  El mismo PDF no entra dos veces; `--reemplazar` sustituye sus páginas y fragmentos y conserva el DOC_ID.
  Después de cada carga muestra el espacio usado y avisa si se pasó del 80 % del límite.
- `sincronizar-ids [MATRIZ.xlsx]` lee la matriz **en modo solo lectura** y sube los contadores de DOC_ID y EVID_ID
  al número más alto que encuentre (hojas 01 y 09). Nunca los baja ni escribe en el Excel.
- `cargar-codigos [MATRIZ.xlsx]` carga los códigos teóricos (hoja 02) y los riesgos epistemológicos (hoja 12) desde
  la matriz, en modo solo lectura. Son material del cliente: no están en el repositorio.
- `uso` muestra el espacio usado frente al límite del plan gratis de Supabase (0,5 GB) y el tamaño de cada
  tabla. Avisa al pasar el 80 %. El límite y el umbral están en `admin.storage_settings`
  (p. ej. `UPDATE admin.storage_settings SET limit_bytes = 1000000000`).
- `migrar` aplica en orden las migraciones pendientes de `db/migrations/` y se detiene si una ya aplicada
  fue modificada, renombrada o borrada. Control en `admin.schema_migrations`.
- Las pruebas crean un clúster PostgreSQL desechable con `initdb` (busca los programas en `PG_BIN`, en el PATH
  o en `C:\Program Files\PostgreSQL`). No tocan el servicio instalado ni Supabase.
- El procesador no se conecta nunca a la base de datos: psycopg va solo en el backend.
