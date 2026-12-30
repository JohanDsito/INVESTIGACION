# API: despliegue, tiempos y almacenamiento (Paso API)

Rutas, cuentas y comandos: README, sección «API». Plan y decisiones: CLAUDE.md §15. Este
documento recoge cómo está publicada la API, la llamada contra la pausa de Supabase, los tiempos
medidos en Render y el almacenamiento de los PDF.

# Despliegue

## Render

| Ajuste | Valor |
|---|---|
| Servicio | `investigacion-y1n1` (Web Service, plan **Free**, región **Virginia (US East)**) |
| Dirección | `https://investigacion-y1n1.onrender.com` |
| Repositorio y rama | este repositorio, `main`; cada push a `main` publica de nuevo |
| Root Directory | vacío (raíz del repositorio) |
| Build Command | `pip install ./backend` hoy. **Desde el Paso 4, tarea 3:** `pip install ./backend && cd frontend && npm ci --include=dev && npm run build` (lo cambia el desarrollador en Render; sin ese cambio la API funciona igual, pero `/` responde 404) |
| Start Command | `python -m api.web --host 0.0.0.0 --puerto $PORT` (sin registro de acceso de uvicorn) |
| Health Check Path | `/health` |
| Variables | `PYTHON_VERSION` = `3.12.2`, `DATABASE_URL` (base real, Session pooler). Opcionales: ver `.env.example`. Las `STORAGE_*` se ponen cuando exista el bucket (ver `docs/guia_b2.md`). |

- La base es el proyecto de Supabase del cliente (`us-east-1`, la misma zona que Render).
- Render gratis se apaga tras 15 min sin tráfico y tarda ~1 min en despertar.
- Los secretos solo están en las variables de Render y en el `.env` local (fuera del
  repositorio).
- **Interfaz (Paso 4):** la sirve la misma API. Render compila el frontend con la versión de Node de
  `.node-version` (24) y `npm ci --include=dev` (la documentación de Render no dice si `NODE_ENV` deja fuera
  las herramientas de compilación). La API busca `frontend/dist` en la carpeta de trabajo (o en
  `FRONTEND_DIR`).

## Llamada contra la pausa de Supabase

Supabase gratis pausa el proyecto tras 7 días sin actividad. El flujo de GitHub Actions
`.github/workflows/anti-pausa.yml` ejecuta `.github/scripts/anti_pausa.py`:

- **Cuándo:** `23 9 */2 * *`, a las 9:23 UTC (4:23 en Colombia) los días impares del mes. Nunca
  pasan más de 2 días entre llamadas; si GitHub descarta una (puede hacerlo con carga alta),
  quedan 4 días de margen. Va fuera de la hora en punto, la de más carga.
- **Qué hace:** llama a `GET /health`, que despierta Render y hace `SELECT 1` en la base. Solo
  cuenta como éxito un 200 con `{"status": "ok", "database": "ok"}`. Mientras Render despierta
  puede responder 502/503 o tardar: hasta 6 intentos, de 90 s como máximo cada uno, con 20 s
  entre ellos.
- **Si falla:** el script termina con código 1 y una anotación de error. La ejecución queda en
  rojo en la pestaña **Actions** y GitHub avisa por correo a quien creó el flujo, si en su
  configuración (Settings → Notifications → Actions) está activado el aviso de fallos. **Esa
  casilla la revisa el desarrollador.**
- **Prueba manual:** Actions → «Anti-pausa de Supabase» → **Run workflow**, o
  `gh workflow run anti-pausa.yml`. El campo `url` permite probar un fallo a propósito (por
  ejemplo, una ruta que no existe).
- **Costo:** 1–2 min de Actions por llamada, unos 15–30 min al mes, dentro de lo gratis de un
  repositorio privado.
- **Salvedades:**
  - Supabase no documenta qué cuenta como actividad; por eso la llamada hace una consulta real.
  - GitHub desactiva los flujos programados tras 60 días sin actividad en el repositorio; la
    documentación lo dice solo para repositorios **públicos**. Si este repositorio pasa 60
    días sin cambios, conviene mirar que el flujo siga activo.

# Tiempos medidos en Render (tarea 4)

Medición del 23 dic. 2026, en un proyecto de Supabase aparte, solo para medir (lo borra el
desarrollador).

## Montaje

- **API:** Render, plan gratis (0,1 CPU, 512 MB), región Virginia.
- **Base:** un **segundo proyecto de Supabase**, solo para medir (plan gratis, `us-east-1`,
  Session pooler). La base del cliente no se tocó.
- **Corpus:** *Don Quijote* (Proyecto Gutenberg n.º 2000, dominio público), convertido al JSON
  del procesador con `backend/tools/medicion_render.py corpus` y cargado 21 veces:
  **14.889 páginas y 66.969 fragmentos, 228,8 MB.**
  - **El tamaño depende de la densidad del texto.** Este corpus da 4,5 fragmentos por página;
    los dos libros de prueba dan 3,6. Con los libros, 15.000 páginas se proyectaban en
    ~195 MB (39 %), y con este corpus ocupan 228,8 MB (46 % de 0,5 GB). La proyección de
    `docs/modelo_datos.md` §8 sigue siendo una estimación: hay que volver a medir con los
    documentos reales del cliente.
  - Sinónimos de prueba: «caballero», «hidalgo» y «caballero andante» (una frase).
- **Método:** `medicion_render.py medir URL --json corpus.json`, mediana de 3.
  - **Servidor:** tiempo dentro de la API (`Server-Timing`), consultas a la base incluidas.
  - **Total:** desde un PC en Colombia hasta Virginia, ida y vuelta incluida.

## Antes y después

Antes: la búsqueda tal como quedó en el Paso 3. Después: decisiones B y D (ver abajo). Mismas
consultas, misma base, mismo servicio. Tiempos en ms.

| Operación | Servidor antes | Servidor después | Total antes | Total después | Resultado después |
|---|---:|---:|---:|---:|---|
| Inicio de sesión (argon2id) | 1.353 | 1.376 | 1.678 | 1.698 | sin cambios (decisión: se deja) |
| `/health` | 10 | 9 | 598 | 384 | |
| «caballero» (sinónimos por defecto) | **10.345** | **183** | 11.896 | 518 | hasta 18.711, sin ordenar |
| «caballero» con sinónimos | **10.088** | **189** | 10.640 | 530 | hasta 18.711, sin ordenar |
| «caballero» sin sinónimos | **5.895** | **173** | 6.752 | 563 | 17.451, sin ordenar |
| Dos palabras («molinos viento») | 283 | 337 | 664 | 1.009 | 252, ordenadas |
| Frase («en un lugar de la Mancha») | 320 | 328 | 649 | 674 | 105, ordenadas |
| Exclusión («Dulcinea -Toboso») | 1.069 | 98 | 1.696 | 439 | 2.814, **sin ordenar** |
| Sin tildes («insula gobernador») | 859 | 79 | 1.217 | 510 | 1.806, **sin ordenar** |
| Con errores, aproximada («Dulsinea del Tovoso señora») | **4.340** | **2.058** | 5.188 | 2.629 | aproximada **cortada**, 0 resultados (antes 20) |
| Sin resultados («xqzw») | 75 | 74 | 431 | 409 | |
| *Nuevo:* «caballero» en un documento | — | 2.277 | — | 2.637 | 891, ordenadas |
| *Nuevo:* aproximada completa en un documento | — | 410 | — | 774 | 20 aproximadas |
| Verificar: cita copiada | 1.080 | 1.277 | 2.614 | 2.600 | coincide, 100 % |
| Verificar: cita copiada (otra) | 1.472 | 1.360 | 1.895 | 1.792 | coincide, 100 % |
| Verificar: OCR dañado al 10 % | 1.065 | 1.265 | 1.701 | 1.905 | revisar, 89,7 % |
| Verificar: cita inventada | 883 | 744 | 1.414 | 1.186 | no encontrada, 38,3 % |

El verificador no cambió: sus diferencias (±200 ms) son variación entre mediciones, igual que
la de «dos palabras».

## Diagnóstico (antes de las decisiones)

Desde el PC, directo a la base de medición, el tiempo se iba casi todo en la CPU de Supabase,
no en Render: ordenar obliga a analizar de nuevo el texto de cada candidato (`es_tsvector` no
se guarda; decisión de espacio del Paso 2).

| Consulta | Tiempo desde el PC | Consultas a la base |
|---|---:|---:|
| «caballero» sin sinónimos | 7.655 ms | 6 |
| «caballero» con sinónimos | 11.683 ms | 13 |
| «Dulsinea del Tovoso señora» | 6.002 ms | 13 |
| «molinos viento» | 1.190 ms | 8 |

## Decisiones (23 dic. 2026)

- **Palabras muy comunes: opción B.** Se descartaron:
  - A (guardar las formas analizadas): 115 MB más, y seguía lenta;
  - C (plan de pago): fuera del presupuesto.
- **Búsqueda aproximada: opción D**, corte a los 2 s con aviso, más lo de la E: si se cortó, la
  respuesta indica que se puede lanzar a propósito, filtrada por documento y sin el corte. En
  la interfaz (Paso 4) será un botón.
- **Inicio de sesión:** argon2id se deja como está. 1,4 s una vez por sesión es aceptable.

### B: umbral de coincidencias

1. Antes de ordenar se cuentan las coincidencias **solo con el índice**, con el `tsquery`, que
   ya incluye los sinónimos. Cuesta 3–52 ms con 15.000 páginas.
   - Contar con la condición completa costaba 3,8 s con sinónimos: un sinónimo de varias
     palabras («caballero andante») obliga a comprobar la frase en cada candidato.
   - Sin frases el recuento es exacto. Con frases es un máximo, y el aviso dice «hasta N».
2. Si pasa del umbral, se toma una muestra (2–130 ms) y se muestra **sin ordenar por
   relevancia**, alternando documentos (desde el Paso 4, tarea 7; antes, por documento y página).
   - `ranked: false`, `order: "library"`, `order_label: "sin ordenar por relevancia (alternando
     documentos)"` y `score: null` en cada resultado.
   - `doc_counts`: coincidencias de cada documento, de más a menos (`doc_id`, `title`,
     `source_file`, `count`; máximos si `total_is_upper_bound`). Sale del mismo recuento del
     paso 1, agrupado por documento. Vacío cuando los resultados están ordenados.
   - Un aviso sugiere cómo afinar: con varias palabras, esas mismas como frase exacta entre
     comillas latinas («calidad de la educación»); con una sola, añadir otra o escribir una
     frase; con una frase, alargarla; siempre, elegir un documento. El ejemplo fijo de antes
     («… Banco Mundial») se quitó: no tenía que ver con la consulta.
   - Probado con «calidad», «educación» y «educativa»; esta última cuenta también los
     fragmentos con «educación», porque coinciden por familia.

**Medición del umbral.** `search()` completo, en la base de medición, sin la red (desde el PC,
descontando 100 ms por consulta):

| Consulta | Documentos | Candidatos | En la base | Por candidato |
|---|---:|---:|---:|---:|
| «caballero» sin sinónimos | 1 | 831 | 855 ms | 1,03 ms |
| «caballero» sin sinónimos | 2 | 1.662 | 1.391 ms | 0,84 ms |
| «caballero» sin sinónimos | 3 | 2.493 | 1.910 ms | 0,77 ms |
| «caballero» con sinónimos | 1 | 891 | 1.339 ms | 1,50 ms |
| «caballero» con sinónimos | 2 | 1.782 | 2.568 ms | 1,44 ms |
| «caballero» con sinónimos | 3 | 2.673 | 3.325 ms | 1,24 ms |
| «señora» | 1 | 1.412 | 2.293–2.500 ms | 1,6–1,8 ms |
| «señora» | 2 | 2.824 | 4.289–4.297 ms | 1,5 ms |

**Umbral fijado: 1.000 coincidencias** (`RANK_LIMIT` en `api.search.engine`; en la API,
`API_RANK_LIMIT`, 0 = ordenar siempre). Con 1.500, «señora» ya pasaba de 2,3 s en la base.

**Salvedades del umbral:**

- **El costo por candidato varía mucho**: de 0,4 ms («Dulcinea -Toboso»: 2.814 candidatos en
  1,07 s antes del cambio) a 2,5 ms («caballero» con sinónimos en un documento: 891 en 2,3 s en
  Render). Un umbral por número de coincidencias es grueso:
  - deja sin ordenar consultas que ya eran rápidas (la exclusión y «sin tildes» de la tabla);
  - deja ordenar algunas que tardan más de 2 s («caballero» con sinónimos en un documento).
- La CPU de Supabase gratis es compartida: los tiempos varían entre mediciones.

### D + E: corte de la búsqueda aproximada

- La consulta aproximada corre en un punto de guardado con un `statement_timeout` local de
  2.000 ms (`APPROXIMATE_TIMEOUT_MS`; en la API, `API_APPROXIMATE_TIMEOUT_MS`, 0 = sin corte).
  Al salir, el límite general (30 s) y el umbral de trigramas vuelven a su valor.
- Si se corta: `approximate_status: "cut"`, `approximate_total: null` y un aviso. Sin
  documentos: «Puedes lanzarla a propósito, sin límite de tiempo, eligiendo uno o más
  documentos». Con documentos: «…en los documentos elegidos».
- `approximate_full=true` (en el comando, `--aproximada-completa`) la hace sin el corte y
  **exige** uno o más `doc`; si no, responde 400. Sigue valiendo el límite general de 30 s.
- Otros estados: `off` (desactivada), `not_needed` (las exactas llenan los puestos) y `done`.
- Con el corte, una búsqueda con errores en toda la biblioteca puede quedar **sin resultados**
  (en la medición, antes daba 20 aproximadas). En un documento, la búsqueda completa tarda
  0,4 s.

## Pendiente de medir

- Con los documentos reales del cliente: tamaño por página y costo por candidato.

# Almacenamiento de archivos (Paso API, tareas 5 y 6)

**Decisión del 24 dic. 2026 (opción c):** el código sirve para cualquier almacenamiento
compatible con S3 (`api.storage.S3Store`). Las pruebas usan un almacén en memoria
(`MemoryStore`) que imita los enlaces firmados y su vencimiento.

**Proveedor (decisión del 24 dic. 2026): Backblaze B2**, salvo que el cliente diga otra cosa. La
cuenta se crearía a nombre del cliente, con acceso del desarrollador. **Pendiente: titularidad de
las cuentas por confirmar con el cliente.** Guía paso a paso: `docs/guia_b2.md`.

## Rutas

- `GET /guia-programa`: **guía del programa del PC para el cliente, pública y sin sesión** (el aviso «hay una
  versión nueva» del programa enlaza aquí). Solo lleva la guía: HTML, estilos y capturas hechas en Windows
  Sandbox con un usuario de prueba, sin datos del servidor ni de usuarios. Archivos en
  `backend/src/api/web/guia/` (datos del paquete `api.web`, para que entren con `pip install ./backend`),
  servidos en `/guia-programa/archivos/…`. Todo lleva `X-Robots-Tag: noindex, nofollow` (y la página,
  `<meta name="robots">`), además de las cabeceras de seguridad de siempre (CSP estricta: la página no tiene
  código ni estilos en línea).
  - Para que el aviso de versión nueva la enlace, en Render: `DESKTOP_GUIDE_URL` =
    `https://<servicio>.onrender.com/guia-programa` (acción del desarrollador).
- `GET /documents/{doc_id}/pdf`, solo con sesión web.
  - Devuelve `{"doc_id", "filename", "url", "expires_in": 300, "expires_at"}`. El enlace abre el
    PDF en el navegador (`inline`, con su nombre de archivo).
  - Responde 404 si el documento no existe o no tiene el PDF guardado, y 503 sin almacenamiento.
  - El registro de acciones anota `pdf_link` con quién, cuándo y `{"doc_id"}`, sin el enlace ni la
    firma (migración 0012, aplicada en la base real el 24 dic. 2026).
- `POST /uploads` y `POST /uploads/{sha256}/complete`, con sesión web o token del procesador.
  Las usa `processor subir`; el detalle está en el README.
  - Los archivos van del PC al almacenamiento sin pasar por Render, con enlaces de subida que
    vencen en 1 hora.
  - Antes de cargar, la API comprueba que los dos archivos existan y midan lo declarado.
  - El registro anota `document_uploaded` o `document_replaced`, con `via: processor`, `web` o
    `desktop`.
- **Programa del PC del cliente** (§20 de `CLAUDE.md`, tarea 1):
  - `POST /auth/desktop/login` (`{username, password, device_name}`): da un token de tipo `desktop`
    que **vence a los 90 días** (se use o no) y **solo sirve para subir**: cualquier otra ruta responde
    403. Mismo bloqueo por intentos fallidos que la entrada web (5 en 15 min, por nombre de usuario,
    compartido con ella). El registro anota `login` con `{"tipo": "desktop", "equipo": …}`; los
    fallidos, `login_failed`.
  - `POST /auth/logout` con ese token lo revoca («Cerrar sesión en este PC»; `logout` con
    `{"tipo": "desktop"}`). El token del procesador no se cierra así (403): se revoca con `revocar`.
    Cambiar la contraseña revoca también los tokens del programa.
  - **Versión:** toda petición con el token del programa, y la entrada, deben traer
    `X-App-Version` igual o mayor que `DESKTOP_MIN_VERSION`. Si falta o es más vieja: 426 «Hay una
    versión nueva del programa. Descárgala e instálala desde <`DESKTOP_GUIDE_URL`>».
  - `GET /uploads/{sha256}`, antes de procesar: `{"status": "new"}` o `already_loaded` con el DOC_ID.
  - **No puede reemplazar** (`replace=true` → 403): reemplazar borra páginas y fragmentos; queda para la
    herramienta del desarrollador.
  - `POST /uploads/{sha256}/complete` acepta la ficha en `metadata` (`title` hasta 1.000 caracteres,
    `authors` 500, `year_period` 100, `institution` 500; texto vacío = sin dato). Un campo que no existe
    o demasiado largo da 400 sin cargar nada. El registro anota los nombres de los campos (`ficha`),
    sin sus valores.
  - **DOC_ID una sola vez:** lo asigna la base al cargar, en la misma transacción. Si la carga falla,
    no se gasta (probado); un reintento después de una carga que sí terminó recibe `already_loaded`
    con el mismo DOC_ID.
- `PATCH /documents/{doc_id}` (solo sesión web): edita la ficha (`title`, `authors`, `year_period`,
  `institution`; texto vacío borra el campo; otro campo → 422). Devuelve `{document, changed}`. El
  registro anota `document_edited` con el DOC_ID y los nombres de los campos cambiados (migración
  0020), y nada si no cambió ninguno.
- `GET /sources/search?q=…&limit=20&source=openalex&source=worldbank&source=eric&source=lareferencia&wb_scope=all`,
  solo con sesión web (Fase 2, «Buscar fuentes»; ERIC y LA Referencia desde el §18 de `CLAUDE.md`).
  - Consulta las fuentes elegidas a la vez (todas por defecto), con un tope común de
    `SOURCES_TIMEOUT_S` segundos (10 por defecto). Si una fuente falla, las demás salen igual y
    `sources[].message` dice por qué.
  - `sources[].status`: `ok`, `error`, `blocked` (la fuente rechazó al programa con 403 o 429, o
    respondió con una página web en vez de datos: puede ser una verificación de bots; **no se esquiva
    ni se reintenta**, y el registro anota «consulta bloqueada», sin la búsqueda) o `disabled` (apagada
    con `SOURCES_DISABLED`; no se consulta).
  - `manual_links` = lista de `{key, label, url}` para buscar a mano en el navegador: el repositorio de
    la CEPAL siempre (su `robots.txt` prohíbe a los programas su API; el sistema nunca abre este enlace)
    y LA Referencia si está bloqueada o desactivada.
  - **ERIC** (`api.sources.eric`): la consulta se arma en Y (ERIC une con O por defecto). `access` =
    `free` con el PDF de ERIC si tiene el texto completo; si no, `not_stated` («Acceso no indicado por
    la fuente»), con la ficha de ERIC en `url` y la página de la editorial en `publisher_url` (o el DOI).
  - **LA Referencia** (`api.sources.lareferencia`): una consulta por búsqueda, sin reintentos.
    `openAccess` → `legal_free_copy` con la copia del repositorio; embargado, restringido o cerrado →
    `no_known_free_copy`; sin dato → `not_stated`.
  - **Nada se une ni se esconde:** `results` trae cada registro de cada fuente, numerado (`number`), con
    `source`, `source_id`, `access` (`free`, `legal_free_copy`, `no_known_free_copy`, `not_stated`;
    `paid` solo si la fuente lo dijera), `publisher_url` (solo ERIC) e `in_library` (DOC_ID si el título coincide con un documento cargado).
  - Un posible duplicado lleva `duplicate` = `{"of": n, "reason": …, "label": …}` y sale justo debajo
    del n.º `n`; `possible_duplicates` los cuenta. Motivos: `same_doi`, `same_title_year`,
    `same_title`, `other_version`, `similar_title` (solo cambian artículos o preposiciones) y
    `title_prefix` (un título es el comienzo del otro). Detalle en `api.sources.duplicates`.
  - **Otras copias:** `other_copies` = lista de `{url, host, name, version}` con las copias abiertas que
    conoce OpenAlex (`locations`), sin la de `free_url` ni la de `url`, hasta 10 (vacía en el Banco
    Mundial). La interfaz añade, sin consultar nada al buscar, un enlace a la Wayback Machine
    (`https://web.archive.org/web/<dirección>`, de la copia gratuita o de la página; nunca de un DOI) y
    la búsqueda del título entre comillas en Google Académico (la hace el investigador en su navegador).
  - **Tipo de documento del Banco Mundial:** cada resultado lleva `doc_group` (`study`,
    `project_evaluation`, `project_admin`, `other`; `null` en OpenAlex) y `doc_group_label`, que salen de
    `docty` y `majdocty` (`api.sources.worldbank`). `wb_scope` elige qué tipos se piden: `all` (por
    defecto), `studies` (filtro `majdocty_exact`) o `studies_evaluations` (dos consultas a la vez, una
    con `majdocty_exact` y otra con `docty_exact`, porque la API no admite exclusiones ni un O entre
    campos; sus resultados se alternan). La respuesta repite `worldbank_scope`. Si una de las dos
    consultas falla, falla el Banco Mundial entero, con su mensaje.
  - Medido en Render (27 dic. 2026, con la clave, 20 por fuente, desde el navegador, solo OpenAlex y el
    Banco Mundial): «calidad de la educación Colombia» 3,1 s la primera vez y 1,5 s después; «education
    quality Colombia» 0,5–0,7 s. Con las cuatro fuentes, en local (API en este PC): 0,8–0,9 s, salvo
    cuando ERIC tarda (2 de 9 consultas llegaron al tope de 10 s).
  - `OPENALEX_API_KEY` va en la cabecera `Authorization`, nunca en la dirección. Sin clave,
    `notes` avisa del límite compartido.
  - Ni la consulta ni la clave llegan a los registros.
  - **Apagar una fuente sin tocar el código:** en Render, `SOURCES_DISABLED=lareferencia` (varias,
    separadas por comas). Un nombre que no existe impide arrancar, con un mensaje en español. Es lo
    previsto si LA Referencia bloquea al servidor (§18 de `CLAUDE.md`).
  - **Español e inglés a la vez** (§19 de `CLAUDE.md`): `english=true` (por defecto) y `q_en=…`
    (opcional, hasta 300 caracteres).
    - Sin `q_en`, la versión en inglés sale del glosario (`api.sources.translate`, con las entradas no
      borradas de `glossary_terms`); con `q_en`, se usa tal como la escribió el investigador.
    - Cada fuente recibe las dos versiones a la vez, con el mismo tope, y `limit` resultados por fuente
      **y por idioma**.
    - `english` = `{query, origin ("glossary" | "edited"), searched, proposed: [{written, term_es,
      term_en}], dropped, kept, notices}`. `proposed`: traducciones del glosario aún «por revisar»;
      `dropped`: palabras que no están en el glosario y no pasaron a inglés (para «Agregar al
      glosario»); `kept`: nombres propios y siglas que se dejaron igual.
    - No se busca en inglés (`searched: false`, con su aviso) si está desactivado, si la versión queda
      vacía, si es igual a la española o si solo quedan nombres propios o siglas que no cambian.
    - `sources[].languages` = lista de `{language, query, status, total, returned, message}`, una por
      versión buscada. `sources[].status` es `ok` si respondió con alguna; `total` y `message` son los
      de la versión en español.
    - Cada resultado lleva `found_with` (`["es"]`, `["en"]` o `["es", "en"]`). En cada fuente se alternan
      los dos idiomas; el mismo registro (misma fuente e identificador) encontrado con las dos versiones
      sale una sola vez (`api.sources.bilingual`).
    - Una fuente que bloquea con cualquiera de las dos versiones tiene su enlace manual.
    - Ni la versión en inglés llega a los registros.
  - **Búsqueda web en sitios institucionales y prensa** (§21 de `CLAUDE.md`, tarea 1; Tavily, con
    Brave de respaldo). Tres grupos más en `source`: `web_gov` (gobierno de Colombia), `web_org`
    (organismos y fundaciones) y `web_press` (prensa y revistas). La lista de sitios de cada grupo
    está en `api.sources.web.GROUPS`.
    - **Solo se busca en la web si la petición nombra sus grupos en `source`**, porque gasta
      créditos. Sin `source` se consultan solo las cuatro fuentes académicas, como antes.
    - Una consulta a Tavily por grupo: `search_depth` básica (1 crédito), `include_domains` con los
      sitios del grupo, hasta 20 resultados, un fragmento por resultado y la fecha de publicación.
      **Nunca** `raw_content`, `extract` ni la respuesta generada (`include_answer`). Una búsqueda con
      los tres grupos gasta 3 créditos; con `web_english=true` (apagado por defecto), 6.
    - Cada resultado web: título, enlace, `snippet` (como mucho 300 caracteres, cortado en una
      palabra), `published` (`AAAA-MM-DD` o nada), `venue` = la plataforma (el nombre del sitio, con
      el subdominio entre paréntesis si lo hay) y `access` = `not_stated`. **Los resultados se
      muestran y no se guardan** (las condiciones de Tavily no dan derecho a guardarlos).
    - Sin `TAVILY_API_KEY` ni `BRAVE_API_KEY`, los grupos web salen `disabled` con «La búsqueda web no
      está configurada en este servidor…».
    - **Sin cupo:** Tavily responde 432 (límite del plan) o 433 (límite de pago por uso). Si hay
      `BRAVE_API_KEY`, la búsqueda pasa a Brave (`provider: "brave"`); si no, los grupos salen con
      `status: "quota"` y `web.notice` = «Se acabaron las búsquedas web de este mes; vuelven el 1.º».
      Las fuentes académicas siguen igual.
    - Bloque `web` de la respuesta: `configured`, `asked`, `english`, `provider`, `quota_exhausted`,
      `notice`, `usage` y `privacy` (aviso de que las consultas van a Tavily, que puede guardarlas y
      usarlas para entrenar).
    - `GET /sources/web` (solo sesión web): `{configured, brave, groups: [{key, label, sites: [{domain,
      name, priority}]}], usage, privacy}`, para la pantalla.
    - **Contador del mes** (`usage`): `used`, `limit`, `remaining_credits`, `credits_per_search` (3),
      `remaining_searches`, `month`, `resets_on` y `origin`.
      - El sistema suma los créditos que gasta en `admin.web_search_usage` (migración 0021: mes,
        proveedor y créditos; **nunca la consulta**). El mes es el de Colombia (`America/Bogota`) y
        vuelve a cero el día 1. Un grupo que no responde a tiempo cuenta 1 crédito, por si Tavily lo
        cobró.
      - **Consulta oficial del uso:** `GET https://api.tavily.com/usage` (con la clave), que da
        `account.plan_usage` y `account.plan_limit`. Se pregunta como mucho cada 5 minutos (su límite
        es 10 consultas cada 10 minutos) y otra vez si cambia el mes; entre una y otra se suman los
        créditos propios, **pero nunca se muestra menos de lo que contó el sistema**: el número oficial
        va atrasado (con la clave real seguía en 0 varios minutos después de gastar 14 créditos; al menos 4).
        `origin: "tavily"` solo si el número de Tavily es el mayor (p. ej., créditos gastados fuera del
        sistema); si no, `origin: "system"`. El límite sale de Tavily o, si no responde, de
        `TAVILY_MONTHLY_CREDITS` (1.000 por defecto). **No verificado:** si esa consulta
        gasta créditos y en qué día empieza el ciclo de facturación de Tavily.
    - **Brave** (`api.sources.brave`): programado y probado, **inactivo sin `BRAVE_API_KEY`**. Una
      consulta por grupo con los sitios como `site:` en O. **Pendiente para activarlo:** su cláusula
      4(c) exige que los usuarios finales acepten unas condiciones por escrito; la web tendría que
      pedirlas la primera vez.
    - Ni la consulta ni las claves llegan a los registros.
- **Pestaña «Vocabulario»** (§19 de `CLAUDE.md`, tarea 4), solo con sesión web (el token del
  procesador recibe 403). Errores en español: 400 dato o acción no válidos, 404 no existe, 422 cuerpo
  mal formado. Cada cambio va al registro de acciones con quién lo hizo, el número y los nombres de
  los campos cambiados, sin los valores.
  - Glosario (`api.glossary`): `GET /glossary` (`deleted=true` incluye las borradas; `proposed` cuenta
    las que faltan por revisar), `POST /glossary` (`{term_es, term_en, note}`), `PATCH /glossary/{id}`
    (los campos que cambian), `POST /glossary/{id}/confirm` y `DELETE /glossary/{id}`.
    - Lo que el investigador agrega o edita queda **confirmado** a su nombre; solo el vocabulario
      inicial entra «propuesto».
    - Borrar marca la entrada, con quién (`deleted_by`): deja de traducir y `cargar-glosario` no la
      vuelve a proponer. Agregar de nuevo un par borrado lo recupera (acción `glossary_restored`).
    - Un mismo par (sin tildes ni mayúsculas) no se repite; un término puede tener varias traducciones.
  - Sinónimos (`api.synonyms`): `GET /synonyms` (grupos con sus términos; `deleted=true` incluye los
    borrados), `POST /synonyms`
    (`{label, note, terms: [{term, period, note}]}`), `PATCH /synonyms/{group_id}`,
    `DELETE /synonyms/{group_id}` (con sus términos), `POST /synonyms/{group_id}/terms`,
    `PATCH /synonyms/terms/{term_id}`, `POST /synonyms/terms/{term_id}/confirm` y
    `DELETE /synonyms/terms/{term_id}`.
    - Borrar marca el grupo o el término, con quién (migración 0019): la búsqueda en la biblioteca
      lo ignora (un grupo borrado, con todos sus términos). Agregar de nuevo un grupo o un término
      borrado lo recupera (`synonym_restored`).
    - La búsqueda en la biblioteca usa los cambios en seguida.

## Configuración

`STORAGE_ENDPOINT`, `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY` y
`STORAGE_REGION` (`auto` por defecto, el valor de R2; **con B2 es obligatoria**: el código de
región del endpoint, p. ej. `us-east-005`). Van todas o ninguna; ver `.env.example`.

- Los enlaces firmados solo firman `host` y, en la subida, `content-type`. No llevan parámetros
  de suma de control (comprobado con boto3 1.45.8), que algunos servicios compatibles con S3
  rechazan.

- boto3 se carga solo si el almacenamiento está configurado. Suma unos 22 MB de memoria de Python
  y 0,7 s la primera vez (medido en local con `tracemalloc`).
- Las claves solo las tiene la API (en Render). El procesador nunca las ve: sube con los enlaces
  firmados que le da la API.

Búsqueda web (opcionales): `TAVILY_API_KEY`, `BRAVE_API_KEY` y `TAVILY_MONTHLY_CREDITS` (1.000 por
defecto, entre 1 y 1.000.000). Las claves van en el `.env` y en Render, nunca en el repositorio; no
salen en `repr` ni en los mensajes. Para apagar un grupo web: `SOURCES_DISABLED=web_press` (o
`web_gov`, `web_org`).

## Proveedores: condiciones verificadas el 24 dic. 2026

Verificado sin crear nada, con búsquedas en las páginas de cada proveedor. Antes de decidir,
conviene volver a mirar las páginas de precios en vivo.

### Cloudflare R2

**Documentación oficial:**
- Para usar R2 hay que activar una «suscripción a R2» con el proceso de compra del panel, aunque
  se use solo lo gratis.
- Gratis cada mes: 10 GB de almacenamiento, 1 millón de operaciones de clase A (escrituras) y 10
  millones de clase B (lecturas). La descarga no se cobra.
- Por encima: 4,50 USD por millón de operaciones A y 0,36 USD por millón de B. El almacenamiento,
  0,015 USD por GB al mes según la página de precios de Workers; la de R2 no da esa cifra.
- **Avisos de gasto:** existen «budget alerts», un correo cuando el gasto por uso de **toda la
  cuenta** pasa de un importe en dólares. Son solo informativos: no pausan ni limitan nada.
  - Solo para cuentas de pago por uso.
  - Los avisos por producto y por métrica piden el plan Professional o superior.
  - **Los límites que bloquean el gasto solo existen para Workers y Durable Objects, no para R2.**

**Foros de Cloudflare (no oficial):**
- Piden tarjeta también para lo gratis.
- Un usuario vio un cargo de 5 USD al añadirla; según otra respuesta del foro, es una retención
  temporal para verificar la tarjeta.
- Sin tope de uso: lo que pase de lo gratis se cobra.
- La página comercial de R2 dice «sin tarjeta», pero es antigua y contradice el proceso actual.

### Backblaze B2

**Documentación oficial:**
- La página de alta dice «No credit card required», y un artículo de ayuda dice que la cuenta no
  necesita medio de pago para empezar.
- Los primeros 10 GB de almacenamiento son gratis siempre. Después, 6,95 USD por TB al mes.
- La descarga es gratis hasta 3 veces el almacenamiento medio del mes; después, 0,01 USD por GB.
- Las operaciones de clase A, B y C son gratis en pago por uso. La clase D cuesta 0,004 USD por
  cada 10.000 llamadas, con 2.500 diarias gratis.
- **Topes y avisos** («Caps & Alerts»; corregido y ampliado el 24 dic. 2026 con las páginas de
  topes):
  - Son topes **diarios en dólares** (los contadores vuelven a cero a las 00:00 GMT).
  - Se ponen en almacenamiento y en las operaciones de clase A, B y C. La ayuda antigua muestra
    también la descarga como categoría.
  - **La clase D no admite tope** (solo la generan las notificaciones de eventos, que el sistema
    no usa).
  - Los avisos llegan **por correo** al 75 % y al 100 % del tope. La documentación no menciona
    SMS: la versión anterior de este documento lo decía por error.
  - **Si se alcanza un tope, B2 bloquea esa operación hasta el día siguiente** (00:00 GMT, 19:00
    en Colombia). Las páginas oficiales de topes revisadas el 24 dic. 2026 no lo describen; se
    toma como regla de operación y se confirma la primera vez que pase.
  - **Si una descarga o una subida falla sin explicación, lo primero que hay que revisar son los
    topes** (B2 Cloud Storage → Caps & Alerts) y el correo de avisos del 75 % y del 100 %.
  - Sin topes el uso (y el cobro) es ilimitado: hay que configurarlos a mano.
- **Regiones:** se elige al crear la cuenta y **no se puede cambiar**. US East está en Reston,
  Virginia. El endpoint S3 tiene la forma `https://s3.<región>.backblazeb2.com` (ejemplo de la
  documentación: `us-east-005`). Admite enlaces firmados (solo firma v4) y direcciones con el
  bucket en la ruta. No documenta `response-content-disposition` ni la duración máxima de un
  enlace firmado: se comprueba en la prueba real.
- **Claves:** la clave maestra no funciona con la API compatible con S3. Las claves normales se
  limitan a un bucket y a un prefijo, y el secreto se muestra una sola vez.
- **Contradicción resuelta en la práctica (26 dic. 2026, panel de la cuenta del proyecto, sin
  tarjeta):** rigen los cupos diarios del artículo de ayuda, no los de la página de precios.
  - Topes de almacenamiento y descarga en **0,00 USD**: 10 GB y **1 GB de descarga al día**.
  - Clase B y clase C: **2.500 al día** cada una. La clase A no aparece.
  - Con topes en 0 USD no se puede cobrar nada: se dejan así. La versión anterior de este
    documento proponía subirlos a 0,01 USD; ya no hace falta.
  - **El límite que más se nota es la descarga:** 1 GB al día son unos 100 PDF de 10 MB.

**Foros (no oficial):** no busqué opiniones de usuarios sobre B2.

### Prueba real con B2 (26 dic. 2026)

Cuenta, bucket, clave y topes: `docs/guia_b2.md`. Bucket `investigacion-docs` (privado,
US East, `us-east-005`), con una clave limitada a ese bucket y a `docs/`.

**Montaje:** la API en este PC con una base desechable (el clúster de prueba), así que el
documento no gastó un DOC_ID de la base real. El documento es el comienzo de *Don Quijote*
(dominio público), hecho con pypdfium2 y pasado por el procesador: 3 páginas, 2 fragmentos.
Prueba manual `backend/tests/integration/test_storage_real_db.py`, que solo corre con
`pytest --almacenamiento-real` (~5 min) y al final borra del bucket todo lo que subió.

| Comprobación | Resultado |
|---|---|
| `processor subir`: PDF y JSON comprimido directo al bucket, base cargada | DOC-064, 3 páginas; en el bucket, 3.134 B y 2.544 B, nombrados por `sha256` |
| Repetir la subida | «ya cargado», sin duplicar |
| JSON completo en el bucket | idéntico al del procesador |
| Abrir el PDF con el enlace de la API | 200, `Content-Type: application/pdf`, `Content-Disposition: inline; filename="Quijote_capitulo_1.pdf"; filename*=UTF-8''Quijote_cap%C3%ADtulo_1.pdf` (nombre con tilde conservado) |
| Sin firma / con la firma alterada | 401 / 403 |
| Subida con otro `Content-Type` (`text/plain`, `application/gzip`, sin cabecera) | 403 en los tres; con el firmado, 200 |
| Vencimiento del enlace (300 s) | a los ~290 s, 200; a los ~305 s, 401 («Request has expired») |
| Clave limitada a `docs/` | listar fuera de `docs/` da «not entitled» |
| Limpieza | 3 versiones borradas; `docs/` queda vacío |

- Todo funcionó con los topes en 0 USD.
- **No verificado:** el contador del panel de B2 seguía mostrando 3 archivos (5,7 KB) justo
  después de la limpieza, aunque la API ya no lista ninguno. Se actualiza con retraso; no medí
  cuánto.

**En Render (26 dic. 2026):** el desarrollador puso las variables `STORAGE_*`. Comprobado con un
token temporal del procesador (creado y revocado enseguida; queda en el registro de acciones):
- `POST /uploads` con un `sha256` inventado responde 200 con los dos enlaces de subida firmados
  hacia `s3.us-east-005.backblazeb2.com/investigacion-docs/docs/<sha256>/…`, con su
  `Content-Type` y 3.600 s de validez;
- esa ruta solo firma: no se subió nada ni cambió la base (0 documentos);
- la API arranca y responde con boto3 cargado; `/health` 200.

# Evidencias y listas (Paso 4, tareas 2 y 6)

Solo con sesión web (el token del procesador recibe 403). La lógica está en `api.evidences`; las rutas, en
`api.web.evidences`. Errores en español como `{"error": "…"}`: 400 si un dato o una acción no son válidos, 404 si no
existe, 422 si el cuerpo no tiene la forma esperada.

| Ruta | Qué hace |
|---|---|
| `GET /lists` | Listas del formulario en el orden de la matriz: estatuto, fuente primaria, verificación, fuerza, hipótesis, riesgos y códigos teóricos con sus textos de la hoja 02 (solo para leer), los nombres de los estatutos (`evidence_statuses`, de la hoja 00; con los subtipos de EC solo como información) y el nombre de cada campo en la hoja 09. |
| `POST /evidences` | Guarda una evidencia (201). Desde un fragmento: `doc_id`, `chunk_index`, `excerpt` (el trozo marcado) y `start` (su posición, si se repite). Desde el verificador: `doc_id`, `quote` y `pdf_page` (donde empieza la aparición elegida). `fields`: lo que elige el investigador. |
| `POST /evidences/locate` | Solo lectura (tarea 6): con `doc_id`, `chunk_index`, `excerpt` y `start` opcional, da la página exacta del trozo marcado (`page_label`, `pages`, `pages_are_sure`) y los mismos avisos que daría guardarlo. No guarda nada, no gasta EVID_ID y no escribe en el registro. |
| `GET /evidences` | Activas por defecto; `include_discarded=true` incluye las descartadas; `doc=DOC-NNN` filtra por documento. |
| `GET /evidences/{evid_id}` | La evidencia con su historial (guardada, editada, descartada, restaurada; quién y cuándo). |
| `PATCH /evidences/{evid_id}` | Cambia los campos enviados (`null` o vacío los vacía). Cita, DOC_ID y páginas: 400. |
| `POST /evidences/{evid_id}/discard` | `{"reason": "…"}`, motivo obligatorio. |
| `POST /evidences/{evid_id}/restore` | `{"note": "…"}`, nota opcional. |
| `GET /export/matrix` | Paso 5 (§23). Lo que falta pasar a la matriz: `documents` (fichas nuevas para la hoja 01: DOC_ID asignado por el sistema y sin confirmar), `new` y `changed` (evidencias activas sin exportar, o cambiadas después: `updated_at > exported_at`), `discarded` (descartadas después de exportarse y sin «Ya actualicé»), `warnings` (fichas sin título, límites de la matriz), `rows` (filas estimadas: número del contador + 3, y los límites 803 y 500) y `snapshot` (cada elemento con su `updated_at`). |
| `POST /export/matrix/file` | Con el `snapshot`, el .xlsx («Cómo pegar», «Para la hoja 01», «Para la hoja 09 (nuevas)», «Para la hoja 09 (cambiaron)», «Descartadas»), `Content-Disposition: attachment; filename="para_mi_matriz_AAAA-MM-DD.xlsx"`. No marca nada. 409 si algo del `snapshot` cambió o ya no está pendiente; 400 si está vacío. Registro `matrix_exported` con los EVID_ID y DOC_ID, sin citas ni valores. |
| `POST /export/matrix/confirm` | «Ya las pegué en mi matriz», con el `snapshot` del archivo. Marca `exported_at` (evidencias) y `form_exported_at` (fichas) solo de lo que no cambió; lo demás va en `skipped` con su aviso. Registro `matrix_pasted`. |
| `POST /export/matrix/discards/ack` | «Ya actualicé mi matriz»: `{"items": [{"evid_id", "discarded_at"}]}`. Solo vale si la fecha del descarte coincide (si se vuelve a descartar, el aviso vuelve). Registro `matrix_discards_acknowledged`, sin el motivo. |

- Las respuestas de guardar, editar, descartar y restaurar llevan `evidence`, `warnings` (página dudosa, cita que
  coincide solo en parte, evidencia ya exportada…), `changed` (campos editados) y `similarity` (solo desde el
  verificador).
- Una evidencia guardada desde el verificador lleva además `verifier_passage` (el pasaje real encontrado) y
  `verifier_similarity` (su parecido, 0–100), junto a la cita tal como la escribió el investigador (`quote`).
  No se editan (migración 0015). Las guardadas desde un fragmento las tienen en `null`.
- Cada página lleva su confianza, `is_sure` y su etiqueta; `pages_are_sure` es verdadero solo si todas son seguras.
- El registro de acciones guarda quién guardó, editó, descartó o restauró, sin la cita, el motivo ni los valores
  editados (solo los nombres de los campos).
- Límite por campo: 20.000 caracteres.

# Interfaz web (Paso 4, tarea 3)

- `GET /` da la página (`frontend/dist/index.html`) y `/assets/…` sus archivos. La página no lleva texto de
  documentos: lo pide después, con la sesión. Sin la interfaz compilada, `/` responde 404 y la API sigue igual.
- Cabeceras en **todas** las respuestas:
  - `Content-Security-Policy`: solo archivos y llamadas al propio servidor, sin código en línea, sin
    `eval`, sin marcos (`frame-ancestors 'none'`), sin `<object>` y sin `<base>`. Se omite solo en `/docs` y
    `/openapi.json` cuando `API_DOCS=1` (la documentación interactiva carga scripts de otro sitio).
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`,
    `Permissions-Policy` (sin cámara, micrófono, ubicación, pagos ni USB), `Cross-Origin-Opener-Policy: same-origin`.
  - `Strict-Transport-Security` (1 año) cuando la petición llegó por HTTPS (`X-Forwarded-Proto` en Render).
- Caché: `/assets/…` se guarda un año (su nombre cambia en cada compilación); todo lo demás, `no-store`.
- Sesión en el navegador: el token va en `sessionStorage` (se conserva al recargar y se borra al cerrar la
  pestaña) y en la cabecera `Authorization`, nunca en la URL ni en una cookie. Un 401 con sesión vuelve al
  inicio de sesión con el aviso.
- Servidor dormido: si una respuesta tarda más de 3 s aparece «Despertando el servidor… La primera vez del día
  puede tardar hasta un minuto». Las lecturas (GET) se reintentan cada 3 s, hasta 90 s, si la red falla o la
  pasarela responde 502/504; las escrituras no se reintentan, para no guardar dos veces. Si Render está
  dormido, **la página misma** tarda en aparecer (ese aviso solo sirve con la página ya cargada).
- Comprobado en Chrome (26 dic. 2026, API y base locales desechables): la página carga con la política activa,
  sin errores en la consola; entrar, recargar (sigue la sesión), foco del teclado visible y cerrar sesión (la
  sesión queda revocada en la base y el registro tiene `login` y `logout`). La ventana estrecha queda por
  comprobar en la tarea 7 (Chrome no dejó achicarla).

# Biblioteca y buscador en la interfaz (Paso 4, tarea 4)

- **Mi biblioteca:** lista de `GET /documents` (pedida una vez al entrar; la usa también el filtro del
  buscador) y ficha de `GET /documents/{doc_id}`, con las páginas impresas por verificar y su confianza en
  texto. «Abrir PDF» pide `GET /documents/{doc_id}/pdf`.
- **Buscar:** `GET /search` con `q`, `limit`, `synonyms`, `approximate`, `doc` (repetible) y, para la
  aproximada cortada, `approximate_full=true` con un documento elegido. Avisos, notas de sinónimos, recuentos y
  orden se muestran tal como los da la API. Las pantallas quedan montadas al cambiar de pestaña: al volver a
  Buscar siguen la consulta y los resultados.
- **Página de cada resultado:** la etiqueta de la API (`page_label`) y la página del PDF. Solo una página con
  `is_sure` se ve segura (borde continuo); las demás llevan borde discontinuo y lo dicen con texto («inferida»,
  «por verificar», «sin página impresa»; si la etiqueta no lo dijera, se añade «no segura»).
- **OCR por verificar** (migración 0017, esquema 1.2 del JSON): cada página de `/search` y `/verify` lleva
  `ocr_review` (verdadero si el OCR dejó líneas con tinta sin leer). Es del texto, no del número: no cambia
  `is_sure` ni la etiqueta. La interfaz lo muestra aparte de la página, con texto y borde punteado: «OCR por
  verificar (PDF N): … puede faltar texto; una cita «no encontrada» puede deberse al escaneo». En el
  verificador va también en «Lo más parecido». Al ubicar o guardar una evidencia en esa página, la API añade
  un aviso. `buscar` y `verificar` (línea de comandos) muestran la misma marca. Las páginas de una evidencia
  no llevan `ocr_review` (se leen de la evidencia, no de la página): ver el punto siguiente.
- **Evidencias desde una página con OCR por verificar** (sin migración): al guardar, si alguna página de la
  evidencia tiene la marca, la entrada `evidence_saved` del registro de acciones lleva `ocr_review_pages`
  (páginas del PDF); si no, no se guarda nada. `GET /evidences/{evid_id}` da entonces `ocr_review_pages` y,
  en el historial, la entrada «saved» con el detalle «Guardada desde una página con OCR por verificar (PDF N)».
  Sin la marca, la respuesta no trae el campo. La interfaz lo muestra arriba del detalle, con texto y borde
  punteado.
- **Abrir PDF en esa página:** `#page=N` con la página **del PDF** de la coincidencia (o la primera del
  fragmento), nunca la impresa. La pestaña se abre en el mismo clic con `window.open("", "_blank")` (sin
  `noopener`, para conservar la referencia), se le pone `opener = null` en seguida y, cuando llega el enlace
  firmado, se le asigna. Si el navegador la bloquea, se muestra el enlace (`rel="noopener noreferrer"`); si la
  API falla, se cierra la pestaña vacía y se muestra el error.
- **Mostrar más** (decisión del 26 dic. 2026): repite la búsqueda hecha (aunque se cambie el formulario) con
  20 más, hasta 200, y agrega debajo solo los que no se mostraban; los anteriores son los mismos nodos, en el
  mismo sitio.
  - **Orden estable en el motor** (`api.search.engine`): las tres vías (por relevancia, sin ordenar y
    aproximada) terminan en el mismo desempate fijo, `length(doc_id), doc_id, chunk_index` (el orden de la
    biblioteca: DOC-200 antes que DOC-1000). Antes, la vía sin ordenar tomaba los candidatos con un `LIMIT`
    sin `ORDER BY` y los primeros 20 podían cambiar al pedir 40. Prueba: `test_search_stable_order_db.py`
    (documentos cargados al revés del orden de la biblioteca, para que el orden físico no lo esconda).
  - La vía sin ordenar ahora va en dos pasos: el índice da todos los candidatos del `tsquery` ya ordenados
    (sin analizar texto) y las frases se comprueban por tandas de 500, en ese orden, hasta llenar los
    puestos. Ordenar después de comprobar las frases en todos los candidatos costaba ~5 veces más.
  - **Medido a 15.000 páginas, en local** (mediana de 3; `pytest --medir-tiempos`, `test_many_results_times`):

    | Consulta | 20 / 40 / 200 resultados |
    |---|---|
    | «campo» sin sinónimos (8.869, sin ordenar) | 115 / 268 / 203 ms |
    | «sociólogo» (16.766, sin ordenar) | 115 / 133 / 228 ms |
    | «campo» con sinónimos de frase (10.403, sin ordenar) | 321 / 333 / 670 ms |
    | «capital cultural» (390, por relevancia) | 149 / 221 / 402 ms |
    | «habitus -campo» (1.477, sin ordenar) | 112 / 125 / 197 ms |

    La respuesta de 200 resultados pesa unos 300 KB. Con el código anterior, «campo» con sinónimos daba
    193 ms con 20 resultados (ahora 321 ms). **No medido en Render y Supabase:** allí la CPU es más lenta (en
    el Paso API el costo por candidato fue de 3 a 7 veces el local), así que 200 resultados con sinónimos de
    frase podrían acercarse a 2–4 s.
- **Estilo** (`frontend/src/styles.css`): colores y medidas de la maqueta (fondo `#F6F6F3`, texto `#1B1D21`,
  azul `#1F5F8B`, bordes `#E2E2DC`), Inter para el texto y Space Grotesk para los títulos. Contraste calculado:
  texto ≥ 4,9:1, bordes y foco ≥ 4,7:1. El contorno de foco pasó del ámbar (2:1 sobre blanco) al azul (6,8:1).
- **Movimiento:** solo CSS, 200 ms con `cubic-bezier(0.23, 1, 0.32, 1)`. La ficha y los resultados nuevos
  entran solo con desplazamiento (6 px), **sin cambiar la opacidad**: las marcas de página nunca pasan por un
  estado transparente. El aviso «Despertando el servidor…» baja desde arriba. Los colores de botones y
  pestañas cambian en 150 ms, solo con ratón. Con «reducir movimiento» del sistema, nada se anima.
- **Comprobado en Chrome** (26 dic. 2026, base y almacén locales desechables con los dos libros; nada se subió
  a B2 ni a Supabase):
  - una frase de la PDF 40 de *Respuestas* da «p. 44 · PDF 40», segura; «Abrir PDF en esa página» abre el visor
    en la página 40 de 176, la que lleva impreso el 44;
  - el título bien escrito de *El oficio* encuentra el pasaje con «nunliiative» (p. 59, PDF 60) como
    aproximada; las páginas inferidas salen con borde discontinuo y «inferida»;
  - «campo»: «Mostrar más» deja 40 resultados, con los primeros 20 como los mismos nodos;
  - ficha, tabla de páginas por verificar, teclado (Tab y Enter) y foco visible; sin errores en la consola.
  - Sin comprobar todavía: ventana estrecha, Edge y «reducir movimiento» (tarea 7).

# Verificador de citas en la interfaz (Paso 4, tarea 5)

- **Pantalla «Verificar cita»:** un área de texto para pegar la cita (hasta 20.000 caracteres, con
  contador) y el filtro por documento, el mismo componente que usa el buscador (`DocFilter`). Envía
  `POST /verify` con `{quote}` o `{quote, doc_ids}`. Una cita vacía o demasiado larga se rechaza en la
  página, sin llamar a la API. Si la API responde con error, se muestra su mensaje y se borra el
  resultado anterior.
- **Resultado:**
  - un panel con el veredicto y el parecido («Coincide · 100,0 %»), qué hacer con él y la nota «El
    verificador no usa sinónimos»; si la cita se partió, «se comparó en N trozos»;
  - cada aparición de 75 % o más, con **su propio veredicto**, su página (la misma etiqueta del buscador:
    una página dudosa nunca se ve segura), el pasaje real y «Abrir PDF en esa página» (`#page=N`, página del
    PDF);
  - si no hay ninguna, «Lo más parecido» aparte, con el aviso «Es solo una pista para buscar a mano: no
    verifica la cita»; si tampoco hay, «No hay ningún pasaje parecido».
- **Veredictos con texto y forma, no solo color:** coincide, borde continuo verde (`#1E5B2E` sobre
  `#E3F1E6`, 6,9:1); revisar, borde discontinuo ámbar (7,3:1); no encontrada, borde punteado rojo (7,3:1). El
  panel lleva el mismo tipo de borde a la izquierda.
- **Teclado:** mientras carga, «Verificar», «Buscar», «Mostrar más» y «Abrir PDF» se marcan con
  `aria-disabled` y no con `disabled`, y no repiten la petición. Un botón con `disabled` pierde el foco y el
  foco salta al principio de la página; visto en Chrome con «Verificar», y con prueba.
- **Fuentes:** Inter (400, 500 y 600) y Space Grotesk (600) se sirven desde `/assets/`, como pide la CSP
  (`font-src 'self'`). Detalle y licencias en `docs/licencias.md`.
- **Comprobado en Chrome** (26 dic. 2026, base y almacén locales desechables con los dos libros):
  - una frase copiada de la PDF 40 de *Respuestas* da «Coincide · 100,0 %», «p. 44 · PDF 40» segura;
    «Abrir PDF en esa página» abre con `#page=40`;
  - el título bien escrito de *El oficio* da las mismas cuatro apariciones que la función: pp. 53, 67 y 97
    «coincide», y p. 59 (la de «nunliiative») «coincide en parte: revisar · 93,0 %»;
  - una cita inventada da «No encontrada: no verificada · 51,4 %» y muestra lo más parecido aparte;
  - las fuentes cargan con la CSP y la consola no muestra errores; el envío con el teclado conserva el
    foco en «Verificar».
  - Sin comprobar todavía: ventana estrecha, Edge y «reducir movimiento» (tarea 7).
- **Fuera de esta tarea:** «Guardar como evidencia» desde una aparición va en la tarea 6.

# Guardar evidencia y Mis evidencias en la interfaz (Paso 4, tarea 6)

- **«Guardar como evidencia»** en cada resultado del buscador y en cada aparición de 75 % o más del
  verificador (no en «Lo más parecido»: no es una cita verificada). Abre una pantalla aparte; «Volver a los
  resultados» deja la búsqueda o la verificación como estaba y devuelve el foco al botón que la abrió.
- **Desde un fragmento:** el investigador marca en el fragmento el trozo que cita (ratón o Mayús + flechas) y
  pulsa «Usar lo marcado», o «Usar todo el fragmento». `POST /evidences/locate` da la página **del trozo**,
  no la del fragmento, con su confianza y sus avisos, sin guardar nada. Una vez guardada, el trozo ya no se
  cambia.
- **Desde el verificador:** se ven la cita tal como se escribió, el pasaje que encontró el verificador, su
  página y su veredicto; se guardan las dos (traza, migración 0015). Por debajo del 95 %, aviso «revisar».
- **Formulario:** todas las columnas de la hoja 09 salvo «Documento» (fórmula), con los nombres de la matriz.
  EVID_ID, DOC_ID, cita, página y localizador se llenan solos; la fecha, si se deja vacía, es la de hoy en
  Colombia. Estatuto como «ED · Evidencia documental directa»; al elegir EC se muestran sus subtipos del
  manual (EC-T, EC-X) **solo como información**: la matriz guarda solo EC.
- **Panel del código teórico:** al elegir un código, sus textos de la hoja 02 (definición, evidencia mínima,
  codificar cuando…, no codificar cuando…, error, estatus permitidos), solo para leer: el sistema no sugiere
  ni comprueba el código.
- **Mis evidencias:** activas por defecto, con «Mostrar también las descartadas» y filtro por documento.
  Detalle con todos los campos, «Abrir PDF en esa página» (`#page=N`, página del PDF) e historial (quién y
  cuándo). Editar (todo salvo cita, DOC_ID y páginas), descartar (motivo obligatorio) y restaurar (nota
  opcional); una descartada se restaura antes de editarla. Las listas de la matriz (`GET /lists`) se piden la
  primera vez que hacen falta.
- **Teclado:** al abrir «Guardar evidencia» el foco va a su título (y la pantalla se ve desde arriba); al
  guardar, a «Ver en Mis evidencias»; al abrir editar, descartar o restaurar, al primer campo; al cerrar el
  formulario, al título de la evidencia. Ningún botón que desaparece deja el foco en el `body`.
- **Comprobado en Chrome** (26 dic. 2026, base y almacén locales desechables con los dos libros y los
  **códigos reales** cargados con `cargar-codigos` desde `fixtures/`, solo en esa base):
  - frase de la PDF 40 de *Respuestas* → el trozo marcado da «p. 44 · PDF 40» → guardada EVID-001 con
    página impresa 44, confianza alta (comprobado en la base) → «Abrir PDF en esa página» abre en `#page=40`;
  - título de *El oficio* en el verificador → aparición de la p. 59 (93,0 %) guardada como EVID-002, con la
    cita escrita y el pasaje «nunliiative» en el detalle y el aviso «revisar»;
  - un trozo de la PDF 9 (p. 12 inferida) se muestra con borde discontinuo, «inferida · por verificar» y el
    aviso de página dudosa;
  - editar, descartar (sin motivo, rechazado), ver las descartadas y restaurar, con el teclado; historial con
    las cuatro decisiones y quién; registro de acciones sin cita, motivo ni valores; consola sin errores;
  - panel del código con textos reales (POS) y estatutos «ED · Evidencia documental directa»; subtipos de EC
    con sus nombres reales.
  - Corregido durante la comprobación: el elemento elegido de una lista se volvía azul oscuro e ilegible al
    pasar el ratón (también en «Mi biblioteca»); el foco se perdía al abrir y cerrar los formularios; la lista
    vacía decía «no hay evidencias» con una descartada; el aviso del servidor decía «93.0 %».
  - Sin comprobar todavía: ventana estrecha, Edge y «reducir movimiento» (tarea 7).
