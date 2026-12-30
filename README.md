# Sistema de apoyo a la investigación doctoral

Contexto completo del proyecto: [CLAUDE.md](CLAUDE.md).

**Para el investigador:** cómo usar el sistema, en [docs/guia_uso.md](docs/guia_uso.md).

| Carpeta | Contenido | Estado |
|---|---|---|
| `procesador/` | Procesador local (Python): texto por página, OCR, página impresa, fragmentos | Fase 1 · Paso 1, terminado |
| `db/` | Migraciones SQL: modelo de datos (Paso 2) y búsqueda (Paso 3) | Fase 1 · Pasos 2 y 3, terminados |
| `backend/` | Paquete `api`: herramientas de base de datos (Paso 2), búsqueda y verificador de citas (Paso 3), API FastAPI con inicio de sesión y almacenamiento (Paso API) y evidencias (Paso 4) | Fase 1 · Paso 4 |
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
`--tamano 1000` y `--solapamiento 200` (fragmentos, en caracteres), y `--forzar-ocr 95-119,290`.

- **`--forzar-ocr PÁGINAS`** (páginas **del PDF**, no impresas): el texto de esas páginas sale del OCR aunque
  tengan capa de texto (p. ej., una capa de Google Books con palabras pegadas). La capa se sigue leyendo y
  comprobando; el JSON guarda el parecido entre el OCR y la capa (0–100 %, palabra por palabra) y el largo de
  la capa, **sin su texto**. Comprueba Tesseract y los rangos antes de empezar. Cambiar los rangos rehace solo
  las páginas que entran o salen; quitar la opción las devuelve a su capa de texto.
  - La página impresa de esas páginas se detecta con la capa original; si la capa y el OCR dan números
    distintos, queda nula y por verificar. Si la capa no sirve (vacía, de mala calidad o ilegible), se usa el OCR.
  - Lleva unos 2–3 s por página (unos 47 min para un libro de 1.000 páginas, estimado): conviene hacerlo por
    tramos (`--forzar-ocr 1-200`, luego `1-400`…). Cada tramo reutiliza lo ya hecho, y Ctrl+C se reanuda
    repitiendo el mismo comando.

- Genera `salida/<nombre del PDF>.json`. Esquema: [docs/esquema_json.md](docs/esquema_json.md).
- Si se interrumpe (Ctrl+C, apagón), repetir el mismo comando continúa donde quedó.
- El OCR necesita Tesseract y los datos de idioma (ver CLAUDE.md §12).

**Subir a la biblioteca** (Paso API, tarea 6):

```powershell
$env:PROCESSOR_API_URL = "https://…"   # o en el .env de la carpeta actual
.venv\Scripts\python -m processor subir "salida\libro.json" --pdf "ruta\al\libro.pdf"
```

- Comprueba antes de conectar que el PDF sea el del JSON (`sha256`). Sube el PDF y el JSON completo comprimido
  directo al almacenamiento, y las páginas y fragmentos a la base por la API.
- El token del procesador se lee de `PROCESSOR_TOKEN` (entorno o `.env` de la carpeta actual) o se pide sin
  mostrarlo; nunca como argumento. Solo `https://`, salvo `localhost`.
- Repetirlo no duplica nada: si el PDF ya está cargado, avisa y no sube. `--reemplazar` lo vuelve a cargar
  (conserva el DOC_ID); `--doc-id DOC-NNN` fija el DOC_ID de la matriz.
- Necesita que la API tenga almacenamiento configurado (`STORAGE_*`); el proveedor está por decidir (CLAUDE.md §15).

**Procesar y subir en un paso** (programa del PC del cliente, CLAUDE.md §20, tarea 3):

```powershell
.venv\Scripts\python -m processor enviar "ruta\al\libro.pdf" --titulo "…" --autores "…" --anio "1995" --institucion "…"
```

- Antes de procesar pregunta a la API si el PDF ya está en la biblioteca (por su `sha256`); si está, avisa con su
  DOC_ID y termina.
- Procesa en `%LOCALAPPDATA%\processor\envios\<huella>\`, sube con la ficha y borra esa carpeta al terminar. Si
  falla o se interrumpe, repetir el comando sigue donde quedó; el DOC_ID solo se asigna cuando la carga termina.
- Envía la versión del procesador (`X-App-Version`); con el token del programa del PC, una versión más vieja que
  `DESKTOP_MIN_VERSION` se rechaza antes de procesar. Ese token no puede reemplazar documentos.
- Registro para soporte en `%LOCALAPPDATA%\processor\registro\envios.log` (1 MB como máximo): pasos, páginas, tiempos,
  DOC_ID y errores, sin texto de los documentos, la ficha, el token ni los enlaces firmados.
- Token como en `subir`. La ventana para el cliente (tarea 4) usa la misma función (`processor.send.send`).

**Ventana para el cliente** (CLAUDE.md §20, tarea 4):

```powershell
.venv\Scripts\python -m processor.desktop
```

- Entra con el usuario y la contraseña de la página web y recibe un token que solo sirve para subir y vence a los
  90 días. La sesión se guarda cifrada con la protección de Windows en `%LOCALAPPDATA%\processor\sesion.bin`; la
  contraseña nunca se guarda. «Cerrar sesión en este PC» revoca el token.
- Elegir el PDF, ficha opcional (y su DOC_ID si ya está en la matriz), «Enviar»; avance con «Cancelar». Un envío
  interrumpido queda en `pendiente.json` y la ventana ofrece «Continuar» o «Descartar».
- Usa la API publicada en Render, salvo que `PROCESSOR_API_URL` diga otra (p. ej. `http://127.0.0.1:8000` en pruebas).

## Programa del PC del cliente: armar el instalador

Desde la raíz, en PowerShell, con el entorno `.venv`:

```powershell
.venv\Scripts\python -m pip install -e "procesador[build]"
.venv\Scripts\python procesador\empaquetado\construir.py            # programa e instalador
.venv\Scripts\python procesador\empaquetado\construir.py --sin-instalador
```

- Necesita Inno Setup 6 (instalado solo para el usuario sirve) y los idiomas de Tesseract en
  `%LOCALAPPDATA%\processor\tessdata` (o `--tessdata`). Descarga micromamba y los paquetes de conda-forge de
  `procesador/empaquetado/tesseract.lock` y comprueba la huella de cada uno.
- Lo generado va en `procesador/empaquetado/.trabajo/` y el instalador en `procesador/empaquetado/salida/`
  (fuera de git).
- El armado se detiene si un archivo no tiene licencia, si falla «Comprobar instalación» del programa armado o si
  cambia una huella.
- El instalador no trae Microsoft Visual C++: si al PC le falta (14.44 o más nueva), no instala nada y ofrece abrir la
  página oficial de descarga de Microsoft.
- Pruebas sin ventana del programa instalado: `EnviarAMiBiblioteca.exe --comprobar` (código de salida 0 si todo
  está bien; el detalle queda en `%LOCALAPPDATA%\processor\registro\envios.log`).
- Si Tesseract no arranca, el registro local guarda la causa sin rutas: `causa=codigo_salida_N` (con el
  hexadecimal si no cabe en 0–255, p. ej. `_0xC0000142`) o el error de Windows (`PermissionError_winerror_5`).
- **Guía para el cliente:** la sirve la API en `/guia-programa`, pública y fuera de los buscadores
  (ver [docs/api.md](docs/api.md)). Capturas en `backend/src/api/web/guia/img/`, hechas en Windows Sandbox.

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
- `cargar-codigos [MATRIZ.xlsx]` carga los códigos teóricos (hoja 02), los nombres de los estatutos de evidencia
  (hoja 00) y los riesgos epistemológicos (hoja 12) desde la matriz, en modo solo lectura. Son material del cliente: no están en el repositorio.
- `uso` muestra el espacio usado frente al límite del plan gratis de Supabase (0,5 GB) y el tamaño de cada
  tabla. Avisa al pasar el 80 %. El límite y el umbral están en `admin.storage_settings`
  (p. ej. `UPDATE admin.storage_settings SET limit_bytes = 1000000000`).
- `migrar` aplica en orden las migraciones pendientes de `db/migrations/` y se detiene si una ya aplicada
  fue modificada, renombrada o borrada. Control en `admin.schema_migrations`.
- Las pruebas crean un clúster PostgreSQL desechable con `initdb` (busca los programas en `PG_BIN`, en el PATH
  o en `C:\Program Files\PostgreSQL`). No tocan el servicio instalado ni Supabase.
- El procesador no se conecta nunca a la base de datos: psycopg va solo en el backend.

## API

Plan y decisiones: CLAUDE.md §15. Variables de entorno: [.env.example](.env.example). Despliegue en Render,
llamada contra la pausa de Supabase, tiempos medidos y almacenamiento: [docs/api.md](docs/api.md). Cuenta de
almacenamiento (Backblaze B2): [docs/guia_b2.md](docs/guia_b2.md).

- **Publicada en** `https://investigacion-y1n1.onrender.com` (Render gratis, Virginia), con la base real de Supabase.
  Tarda ~1 min en responder si llevaba 15 min sin uso.
- **Anti-pausa:** GitHub Actions llama a `/health` cada 2 días ([.github/workflows/anti-pausa.yml](.github/workflows/anti-pausa.yml));
  si falla, la ejecución queda en rojo en la pestaña Actions. Prueba manual: `gh workflow run anti-pausa.yml`.
- **Almacenamiento de los PDF:** Backblaze B2 (bucket privado `investigacion-docs`, US East), probado con el bucket real
  desde este PC y configurado en Render (variables `STORAGE_*`). Prueba real repetible (desde `backend/`, ~5 min, borra lo que sube):
  `..\.venv\Scripts\python -m pytest tests/integration/test_storage_real_db.py --almacenamiento-real -s`.

```powershell
.venv\Scripts\python -m api.web            # arranca la API en http://127.0.0.1:8000 (solo este PC)
.venv\Scripts\python -m api.web --puerto 8765
```

- `GET /health` es la única ruta sin sesión: consulta la base y responde `{"status": "ok", "database": "ok"}`, o 503 si la base no
  responde. No devuelve datos.
- Los errores salen en español con la forma `{"error": "mensaje"}`. Todas las respuestas llevan `Cache-Control: no-store`.
- La documentación interactiva (`/docs`) está apagada; se enciende para pruebas locales con `API_DOCS=1`.
- Usa el mismo `DATABASE_URL` que los comandos (variable de entorno o `.env`).

**Cuentas y sesiones.** Toda ruta salvo `/health` y `/auth/login` exige `Authorization: Bearer <token>`.

```powershell
.venv\Scripts\python -m api.db crear-usuario investigador --nombre "Nombre del investigador"   # pide la contraseña dos veces
.venv\Scripts\python -m api.db crear-token-procesador investigador --nombre "PC del investigador"  # se muestra una sola vez
.venv\Scripts\python -m api.db tokens            # tokens del procesador y sesiones web activas, con su número
.venv\Scripts\python -m api.db revocar 3         # o: revocar --usuario investigador (todos los de la cuenta)
.venv\Scripts\python -m api.db cambiar-contrasena investigador   # recuperar una contraseña; cierra sus sesiones web
.venv\Scripts\python -m api.db usuarios
.venv\Scripts\python -m api.db registro          # últimas acciones: quién, qué, cuándo, desde dónde
```

- `POST /auth/login` con `{"username": "...", "password": "..."}` devuelve el token de sesión. La sesión vence a
  las 12 h sin uso y a los 30 días como máximo. `POST /auth/logout` la invalida y `GET /auth/me` dice quién eres.
- Con 5 intentos fallidos en 15 minutos, la cuenta queda bloqueada 15 minutos (respuesta 429). Los mensajes no
  dicen si una cuenta existe.
- El token del procesador solo sirve para subir documentos (con él, la API responde 403 en las demás rutas). No vence:
  vale hasta que se revoca.
- Contraseñas: 12 caracteres como mínimo, guardadas con argon2id. Nunca se pasan como argumento de un comando.

**Rutas de la biblioteca** (sesión web obligatoria):

| Ruta | Qué hace |
|---|---|
| `GET /search?q=…` | Lo mismo que `buscar`. Opciones: `doc` (repetible), `limit` (1–200), `synonyms` y `approximate` (`true`/`false`). Cada resultado trae `page_label`, las páginas con `confidence` e `is_sure`, `source` (`exact`/`approximate`), `text` y `highlights`. |
| `POST /verify` | `{"quote": "…", "doc_ids": […]}`. Lo mismo que `verificar`: `verdict`, `verdict_code` (`match`, `partial`, `not_found`), `similarity` y cada aparición con su propio veredicto. Nunca usa sinónimos. |
| `GET /documents` | Lista de documentos (ficha, páginas, resumen de páginas impresas), sin texto. |
| `GET /documents/{doc_id}` | Ficha de un documento, con su número de fragmentos y las páginas impresas por verificar. |
| `GET /documents/{doc_id}/pdf` | Enlace firmado al PDF (`url`, `expires_in: 300`), que lo abre en el navegador. El registro de acciones anota quién lo pidió, sin el enlace. 503 si no hay almacenamiento configurado. |

**Subida** (sesión web o token del procesador; la usa `processor subir`):

| Ruta | Qué hace |
|---|---|
| `POST /uploads` | `{"sha256", "source_file", "pdf_size", "json_size", "replace"}`. Si el PDF ya está cargado y no se pide reemplazar: `already_loaded`. Si no, enlaces firmados de subida (1 h) para el PDF y el JSON completo. |
| `POST /uploads/{sha256}/complete` | Con `pdf_size`, `json_size`, `replace` y `doc_id` en la consulta y el JSON sin `lines` ni `ocr` en el cuerpo. Comprueba los archivos, carga la base, registra la subida y avisa del espacio. |

- El registro de acceso de la API guarda método, ruta, código y milisegundos, **sin la consulta**: las búsquedas y
  las citas no quedan en los registros. `python -m api.web` apaga el registro de acceso de uvicorn por eso.

## Interfaz web (frontend)

React + Vite + TypeScript, en `frontend/`. La sirve la misma API. Necesita Node 24 (`.node-version`).
Los comandos van en **PowerShell**: en Git Bash, Vitest no encuentra las pruebas (la ruta llega con la unidad
en minúscula, `c:`, y carga sus módulos dos veces).

```powershell
cd frontend
npm ci            # instala las versiones exactas de package-lock.json
npm test          # pruebas (Vitest + Testing Library)
npm run build     # comprueba los tipos y compila en frontend/dist
npm run dev       # desarrollo en http://localhost:5173, con la API local en el puerto 8000
```

Con `frontend/dist` compilado, `python -m api.web` (desde la raíz del repositorio) sirve la interfaz en
`http://127.0.0.1:8000/`. Detalle: `docs/api.md` («Interfaz web»).

## Búsqueda y verificador de citas: prueba local

Cómo buscar y leer los resultados: [docs/busqueda.md](docs/busqueda.md). Decisiones técnicas: CLAUDE.md §14.

**Los libros de prueba no se cargan en Supabase** (derechos de autor). Para probar con ellos, usa una
base local y apunta a ella con la variable de entorno, que manda sobre el `.env` (que apunta a Supabase):

```powershell
& "C:\Program Files\PostgreSQL\17\bin\createdb.exe" -U postgres biblioteca_local
$env:DATABASE_URL = "postgresql://postgres@localhost:5432/biblioteca_local"   # solo en esta ventana
.venv\Scripts\python -m api.db migrar
.venv\Scripts\python -m api.db cargar-json "salida\1. C. Bourdieu_respuestas_por_una_antropologia.json" --doc-id DOC-901
.venv\Scripts\python -m api.db buscar 'capital cultural'
.venv\Scripts\python -m api.db verificar 'Some Functions of Qualitative Analysis in Social Research'
Remove-Item Env:DATABASE_URL   # vuelve al .env
```

- `buscar CONSULTA`: palabras sueltas en AND, «frase exacta» y `-palabra` para excluir. Muestra primero
  las coincidencias por palabras y, si quedan puestos, las aproximadas (errores de OCR), cada una con su
  origen, su página impresa (con la marca de confianza) y un extracto con las palabras resaltadas entre `**`.
  Opciones: `--doc DOC-NNN` (repetible), `--limite N` (20 por defecto, hasta 200), `--sin-sinonimos`,
  `--sin-aproximada` y `--completo` (el fragmento entero en vez de un extracto).
- `verificar CITA` o `verificar --archivo cita.txt` (texto UTF-8): veredicto (coincide, coincide en parte:
  revisar, no encontrada: no verificada), parecido y, para cada aparición de 75 % o más, documento, páginas,
  su propio veredicto y el pasaje real. Nunca usa sinónimos. Opción: `--doc DOC-NNN`.
- **Comillas en PowerShell 5.1:** escribe la consulta entre comillas simples. Las comillas dobles dentro
  de un argumento no llegan bien al programa, así que las frases van con comillas latinas o curvas:
  `buscar 'capital «campo científico» -habitus'`. Una consulta que empieza por `-` va después de `--`:
  `buscar -- '-habitus campo'`. Para citas largas o con comillas, usa `--archivo`.
- Si la base no tiene las migraciones de búsqueda (0007–0010), los comandos lo dicen y piden `migrar`.
