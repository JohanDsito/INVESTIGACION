# Modelo de datos (Paso 2)

Base de datos PostgreSQL en Supabase (plan gratis). Este documento describe las tablas, su correspondencia con la
*Matriz Maestra V7*, las reglas de los identificadores y el espacio que ocupa la base. Las decisiones de fondo están en
`CLAUDE.md` §13; aquí se describe cómo quedaron.

## 1. Qué va a la base y qué va a archivos

| Dónde | Qué |
|---|---|
| **Supabase (PostgreSQL)** | Ficha del documento, texto limpio de cada página con su página impresa, fragmentos, evidencias, códigos teóricos, riesgos, hipótesis, sinónimos y contadores de ID. |
| **Cloudflare R2** (Paso 3) | `docs/<sha256>/original.pdf` y `docs/<sha256>/procesado.json.gz` (el JSON completo del procesador, con las líneas y las cajas de palabras del OCR). |
| **Excel del investigador** | Su matriz sigue siendo su fuente de verdad. El sistema la **lee** en modo solo lectura y **nunca** escribe en ella; las filas nuevas se exportan para pegarlas (Paso 5). |

Las líneas originales (`lines`) y las cajas de palabras del OCR no van a la base: ocupan mucho y solo sirven para
resaltar sobre la imagen de la página, cosa que se hará desde el JSON de R2.

## 2. Migraciones

Están en `db/migrations/`, numeradas y solo hacia adelante. `python -m api.db migrar` aplica las que falten y se detiene
si una ya aplicada cambió. El control está en `admin.schema_migrations`.

| Migración | Contenido |
|---|---|
| `0001_extensions.sql` | Esquema `extensions`, `unaccent`, `pg_trgm`; búsqueda en español (`spanish_unaccent`, `f_unaccent`, `es_tsvector`, `es_tsquery`); comprobación del locale. |
| `0002_documents_pages_chunks.sql` | `documents`, `pages`, `chunks` e índices de búsqueda. |
| `0003_ids.sql` | `id_counters`, `next_id()` y asignación automática del DOC_ID. |
| `0004_codes_evidences.sql` | `theory_codes`, `epistemic_risks`, `hypotheses`, `evidences`, `evidence_events`; descartar y restaurar; vistas. |
| `0005_synonyms.sql` | `synonym_groups`, `synonym_terms`. |
| `0006_storage_security.sql` | Espacio usado con aviso del 80 %; RLS y permisos. |
| `0007_search.sql` | Orden de la búsqueda sin inflar por la doble raíz (`es_rank`, `es_query_words`). Paso 3. |
| `0008_phrases.sql` | Frases exactas que unen las dos formas por posición (`es_phrase_words`, `es_phrase_count`). Paso 3. |
| `0009_synonym_rank.sql` | Orden con sinónimos como alternativas de una cláusula (`es_rank_groups`). Paso 3. |
| `0010_synonym_weight.sql` | Sinónimos con menos peso que lo escrito (factor por alternativa en `es_rank_groups`). Paso 3. |
| `0011_auth.sql` | Cuentas, sesiones, bloqueo por intentos fallidos y registro de acciones, en el esquema `admin`. Paso API. |
| `0012_pdf_link_audit.sql` | Acción `pdf_link` en el registro (quién pidió cada enlace de PDF). Paso API. |
| `0013_evidence_who.sql` | Quién descartó o restauró (`evidence_events`); `printed_needs_review` en `evidences`; cita, documento y páginas fijos; acciones de evidencias en el registro. Paso 4. |
| `0014_evidence_statuses.sql` | `evidence_statuses`: nombres de los estatutos de evidencia y sus subtipos (hoja 00). Solo agrega una tabla. Paso 4. |
| `0015_verifier_trace.sql` | `evidences.verifier_passage` y `verifier_similarity`: traza del verificador cuando la cita se guarda desde él; las dos juntas o ninguna, y no se cambian. Paso 4. |
| `0016_unreadable_pages.sql` | `pages.text_source` admite `none` (página fallida) y `text_layer_status` admite `unreadable`; una página `none` es siempre `unreadable` y sin texto. No toca filas. Paso 4, tarea 7 (esquema 1.1 del JSON). |
| `0017_ocr_review.sql` | `pages.ocr_needs_review` (falso por defecto): el OCR dejó líneas con tinta sin leer y puede faltar texto; solo puede ser verdadero en una página `ocr`. Solo agrega una columna y una regla. Paso 4, tarea 7 (esquema 1.2 del JSON). |

## 3. Tablas

Los nombres están en inglés; los valores de las listas, en español e idénticos a la hoja 12 de la matriz.

### `documents` — un documento (un PDF)
- `doc_id` (`DOC-` + 3 o más dígitos, único) y `sha256` (único: el mismo PDF no entra dos veces).
- Metadatos: `title`, `authors`, `year_period`, `source_type`, `institution`, `corpus_category`, `referenced_period`.
- `matrix_extra` (jsonb): el resto de columnas de la hoja 01, hasta el Paso 5.
- Procesamiento: `source_file`, `page_count`, `schema_version`, `processor_version`, `processing_config`,
  `manual_rules`, `printed_page_summary`.
- `r2_pdf_key`, `r2_json_key` (Paso 3); `created_at`, `updated_at`.

### `pages` — una página del PDF
- Clave: (`document_id`, `pdf_page`).
- `text_source` (`pdf_text_layer` u `ocr`), `text_layer_status`.
- Página impresa: `printed_page` (texto para citar: "44", "xii"; nulo si no se sabe), `printed_value`, `printed_style`,
  `printed_confidence` (`high`, `inferred`, `manual`, `none`), `printed_needs_review`, `printed_raw` (lo que se leyó).
  La base impide combinaciones incoherentes: confianza `none` sin número, `high` o `inferred` con número.
- `clean_text`: texto sin encabezados ni pies repetidos.

### `chunks` — fragmentos para buscar
- (`document_id`, `chunk_index`) único. El identificador legible (`DOC-064-00001`) no se guarda: se arma con ambos.
- `text`, `overlap_prev`; página del PDF inicial y final (deben existir en `pages`); página impresa inicial y final
  con su confianza; `page_spans` (qué parte de cada página cubre).
- Índices: texto completo sobre `es_tsvector(text)` y trigramas sobre `f_unaccent(lower(text))`.

### `theory_codes`, `epistemic_risks`, `hypotheses`
- `theory_codes`: los códigos de la hoja 02 con sus textos (definición operacional, evidencia mínima, codificar
  cuando, no codificar cuando, etc.). **Material del cliente:** se carga con `cargar-codigos` desde la matriz; no está
  en el repositorio.
- `epistemic_risks`: los 16 valores de la hoja 12, cargados igual.
- `evidence_statuses`: la tabla «Estatuto epistemológico de la evidencia y subtipos operativos» de la hoja
  «00 Manual Uso» (código, categoría, definición operacional, uso), cargada igual. Están los 7 estatutos de la hoja 12
  (ED … NA) y sus subtipos (`EC-T`, con `parent_code` = `EC`). El formulario muestra «ED · categoría». Los subtipos
  no son valores de «Estatuto de evidencia»: la hoja 12 y la regla de `evidences` siguen con los 7.
- `hypotheses`: HP-G y HP-01 … HP-05 (solo los códigos).

### `evidences` — una fila de la hoja 09
Ver la correspondencia en §4. Además de las columnas de la matriz guarda la trazabilidad: `chunk_id` (queda vacío
si se reprocesa el documento, sin borrar la evidencia) y una copia de las páginas del PDF e impresas, con su
confianza, del momento en que se guardó. `exported_at` guarda la última exportación (Paso 5).

Desde 0013 (Paso 4):
- `printed_needs_review` guarda si alguna de esas páginas estaba «por verificar» al guardar: una página dudosa
  nunca se ve como segura, tampoco en la evidencia.
- **La cita, el documento y las páginas no se cambian** (`quote`, `document_id`, `page_locator`, `pdf_page_*`,
  `printed_page_*`, `printed_confidence_*`, `printed_needs_review`): la base rechaza el `UPDATE`. Si están mal,
  se descarta la evidencia y se guarda otra. El resto de campos sí se edita, y `chunk_id` se sigue vaciando al
  reprocesar.

Desde 0015 (Paso 4): **traza del verificador.** Una evidencia guardada desde el verificador de citas guarda la
cita tal como la escribió el investigador (`quote`) y, además, el pasaje real que encontró el verificador
(`verifier_passage`) y su parecido de 0 a 100 (`verifier_similarity`). Van las dos o ninguna (las guardadas desde
un fragmento no tienen traza) y, como la cita, no se cambian. La vista `evidences_active` se rehace para incluirlas.

Desde 0016 (Paso 4, tarea 7): **páginas con la capa de texto ilegible.** Si las dos lecturas de PDFium de una página
no coinciden, el procesador ya no rechaza el documento: la página se rehace con OCR (`text_source = 'ocr'`) o, si no
se puede, queda **fallida** (`text_source = 'none'`, sin texto, página impresa nula y por verificar). En los dos casos
`text_layer_status = 'unreadable'`. El motivo (`extraction_error`) queda solo en el JSON completo del almacenamiento.

Desde 0017 (Paso 4, tarea 7): **OCR por verificar.** `pages.ocr_needs_review` es verdadero cuando, en una página
leída con OCR, quedó tinta sin leer en franjas del alto de una línea (el OCR se saltó una línea). La búsqueda, el
verificador y la API lo devuelven en cada página como `ocr_review`, aparte de la confianza de la página impresa.
La confianza media de Tesseract y las franjas (`mean_conf`, `unread_lines`) quedan solo en el JSON completo.

### `evidence_events` — registro de decisiones
Cada descarte y cada restauración (acción, motivo o nota, fecha) y, desde 0013, quién (`user_id` → `admin.users`,
y el nombre usado en `username`). No se edita ni se borra: alimentará la bitácora reflexiva. Las filas anteriores a
0013, o las hechas desde SQL sin indicar quién, lo tienen vacío.

### `synonym_groups`, `synonym_terms` — sinónimos históricos
Un grupo reúne los nombres que tuvo una idea en distintas épocas; cada término puede llevar `period` y `note`. Dos
términos son el mismo si coinciden sin tildes, sin mayúsculas y con espacios simples (`f_norm_term`). Las tablas
nacen vacías: la lista real está pendiente con el cliente.

### `id_counters`
Último número usado de DOC y de EVID (ver §5).

### Vistas
- `evidences_active`: evidencias sin descartar. Es la que se usa por defecto (búsquedas, paneles, exportaciones).
- `evidences_export_warnings`: descartadas que ya se habían exportado, con el aviso
  "EVID-005 fue descartada: actualiza esa fila en tu matriz".

### Esquema `admin` (no expuesto por la API de Supabase)
`schema_migrations`, `storage_settings` (límite y umbral del aviso), `storage_usage()` y `table_sizes()`.

Desde la migración 0011 (Paso API), también la autenticación. Todo con RLS, sin políticas y sin permisos para
`anon` ni `authenticated`:

- `users`: una cuenta por persona. El nombre se guarda en minúsculas y la contraseña solo como hash argon2id.
- `sessions`: sesiones web y tokens del procesador. Solo guarda el SHA-256 del token.
  - Web: vence a las 12 h sin uso (`last_used_at`) y a los 30 días como máximo (`expires_at`).
  - Procesador: no vence hasta que se revoca (`revoked_at`).
- `login_locks`: bloqueo de 15 minutos por nombre de usuario (exista o no) tras 5 intentos fallidos en 15 minutos.
- `audit_log`: quién, qué, cuándo y desde dónde (`api` o `command`). No se modifica, ni se borra, ni se vacía.
  Desde 0013 también guardar, editar (solo los nombres de los campos cambiados), descartar y restaurar evidencias,
  sin la cita ni el motivo.

## 4. Correspondencia con la matriz

### Hoja 09 Registro Evidencias → `evidences`

| Columna de la hoja 09 | Campo |
|---|---|
| EVID_ID | `evid_id` |
| DOC_ID | `document_id` (→ `documents.doc_id`) |
| Documento | **no se guarda**: es una fórmula (VLOOKUP por DOC_ID) |
| Fecha de registro | `registered_on` |
| Estatuto de evidencia | `evidence_status` (ED, ES, EC, IR, HP, EN, NA) |
| Fuente primaria consultada | `primary_source_consulted` (No, Parcial, Sí) |
| Cita / extracto probatorio | `quote` (obligatoria) |
| Página / párrafo | `page_locator` |
| Afirmación que sustenta u objeta | `claim` |
| Código teórico relacionado | `theory_code` (→ `theory_codes`; puede quedar vacío) |
| Hipótesis relacionada | `hypothesis` (→ `hypotheses`) |
| DOC_ID de contraste | `contrast_doc_id` (solo se controla el formato: el documento puede estar solo en la matriz) |
| Estatus de verificación | `verification_status` (Pendiente por defecto; Verificada, Contrastada, Refutada, Requiere fuente primaria) |
| Fuerza de sustentación | `support_strength` (E1 — Directa … E4 — Hipótesis abierta, con guion largo) |
| Riesgo epistemológico | `epistemic_risk` (→ `epistemic_risks`) |
| Localizador / URL / archivo | `locator` |
| Observaciones | `notes` |

### Hoja 01 Matriz Maestra → `documents`

| Columna de la hoja 01 | Campo |
|---|---|
| DOC_ID | `doc_id` |
| Categoría del corpus | `corpus_category` |
| Documento | `title` |
| Autor(es) / institución | `authors` |
| Año / período | `year_period` |
| Tipo de fuente | `source_type` |
| Organismo / institución / revista | `institution` |
| Todas las demás | `matrix_extra` (jsonb) hasta el Paso 5 |
| (no está en la matriz) | `referenced_period`: período al que se refiere el documento, opcional |

## 5. DOC_ID y EVID_ID

- **Los asigna el sistema** con `next_id('DOC')` o `next_id('EVID')`, dentro de la misma transacción del registro:
  si la operación falla, el número no se pierde (sin huecos); con dos usuarios a la vez no se repite; un número usado
  no se reutiliza nunca, aunque se borre el registro.
- Formato: `DOC-064`, `EVID-001`; desde 1000 sin relleno (`DOC-1000`).
- Los contadores arrancaron en DOC = 63 (los DOC-001 … DOC-063 de la matriz) y EVID = 0.
- Un ID escrito a mano se acepta si está libre; si es mayor que el contador, el contador sube.
- `sincronizar-ids` lee la matriz (hojas 01 y 09) en modo solo lectura y sube cada contador al número más alto que
  encuentre. Nunca lo baja.
- **Evidencias descartadas:** no se borran. `discard_evidence(EVID_ID, motivo [, user_id, username])` las descarta
  (motivo obligatorio) y `restore_evidence(EVID_ID, nota [, user_id, username])` las restaura (quién, desde 0013); un `UPDATE` o `DELETE` directo se rechaza. El EVID_ID de una
  descartada sigue ocupado: reutilizarlo a mano se rechaza con un mensaje que da la fecha y el motivo del descarte.

## 6. Búsqueda (resumen)

- **Texto completo** (estrategia C): `es_tsvector(texto)` indexa cada palabra con dos raíces (sin tildes y con
  tildes); `es_tsquery(consulta)` busca todas las palabras y, para cada una, sus formas y el plural o singular en
  "-es". **Cualquier cambio en `es_tsvector`, en `spanish_unaccent` o en sus diccionarios obliga a reconstruir los
  índices (`REINDEX`).**
- **Trigramas** (`pg_trgm`) sobre el texto sin tildes y en minúsculas: tolera errores de OCR y sirve al verificador
  de citas.
- La búsqueda con ranking, la fusión de resultados y la expansión por sinónimos son del Paso 3.

## 7. Seguridad

- **RLS activo en todas las tablas, sin políticas.** Solo el backend, conectado como propietario de las tablas, lee y
  escribe.
- En Supabase, los roles de la API (`anon`, `authenticated`) reciben por defecto permisos sobre lo que se crea en
  `public`, y cualquiera puede ejecutar sus funciones. La migración 0006 se los quita.
- **Regla para migraciones nuevas:** toda tabla en `public` activa RLS; toda función en `public` hace
  `REVOKE EXECUTE … FROM PUBLIC`; las funciones de administración van en `admin`. La prueba
  `test_storage_security_db.py` lo comprueba.
- La cadena de conexión (`DATABASE_URL`) va en `.env`, nunca en el repositorio ni en la salida de los comandos.

## 8. Espacio: medición y proyección

### Límite y aviso
El plan gratis de Supabase permite 0,5 GB de base de datos (500.000.000 bytes). La base avisa al 80 %
(400.000.000 bytes): `python -m api.db uso` muestra el uso y el tamaño de cada tabla, y `cargar-json` avisa después de
cada carga. El límite y el umbral se cambian en `admin.storage_settings`.

### Método
La medición es una prueba permanente (`backend/tests/integration/test_storage_projection_db.py`) que se repite en
cada ejecución de pytest con los dos libros de `fixtures/`:

1. Base nueva con todas las migraciones.
2. **Ronda 1:** se cargan *Respuestas* y *El oficio de sociólogo*.
3. **Rondas 2 y 3:** se cargan copias de los dos libros (como si fueran otros documentos), para simular una biblioteca
   que crece.
4. Después de cada carga, `VACUUM ANALYZE` (lo que haría el autovacuum) y se mide el tamaño de las tablas de `public`
   con sus índices y su TOAST.

**Por qué no basta con cargar los dos libros una vez:** la primera carga sobre tablas vacías paga un costo fijo. Cada
índice GIN (texto completo y trigramas) acumula hasta 4 MB de entradas pendientes antes de ordenarlas; al vaciar esa
lista, las páginas quedan libres dentro del archivo del índice y las cargas siguientes las reutilizan. Medido con una
sola carga, *Respuestas* parecía costar 46,9 kB por página; en realidad cuesta unos 12 kB y el resto es, sobre todo, ese costo fijo,
que se paga una sola vez.

### Resultado (medido el 20 dic. 2026, PostgreSQL 17, Windows)

| Concepto | Valor |
|---|---|
| Base vacía con las migraciones | 9,3 MB |
| Costo fijo de los índices GIN (primera carga) | 5,8 MB |
| Costo marginal por página, *Respuestas* (176 págs., 769 fragmentos) | 11,8 kB |
| Costo marginal por página, *El oficio de sociólogo* (373 págs., 1.198 fragmentos) | 11,6 kB |
| Base completa tras 1.647 páginas | 34,6 MB |
| **Proyección a 15.000 páginas** (con el libro más caro) | **192,2 MB = 38,4 % de 0,5 GB** |
| Páginas que caben hasta el aviso del 80 % | unas 32.600 |

**En Supabase** (medido el 20 dic. 2026): el proyecto vacío ocupa 11,1 MB (esquemas `auth`, `storage`, `realtime`…) y
12,1 MB con las 6 migraciones, los 31 códigos y los 16 riesgos. Con esa base en lugar de los 9,3 MB locales, 15.000
páginas ocuparían unos **195 MB (39 %)**.

De cada página, la mayor parte se va en `chunks`: su texto (con el solapamiento) y sus dos índices GIN, de tamaño
parecido al texto. `pages` guarda el texto limpio una vez más.

### Lo que la proyección no incluye (no verificado)
- **Vocabulario:** las copias repiten las mismas palabras. Un corpus real tiene más palabras distintas y los índices
  crecerán algo más. Aun con un 50 % más por página (17,7 kB), 15.000 páginas ocuparían unos 280 MB (56 %).
- **Densidad del texto:** los dos libros tienen entre 2,2 y 2,8 kB de texto limpio por página. Un documento con letra
  pequeña o a dos columnas (informes, tablas estadísticas) puede tener más.
- **Recargas:** `cargar-json --reemplazar` deja filas muertas que el autovacuum libera para reutilizarlas, pero el
  archivo no se encoge.
- La estimación de 15.000 páginas tampoco está verificada (unos 63 documentos de unas 200 páginas más el de 800).

### Palancas si no cabe
1. Trigramas sobre `pages` en lugar de `chunks` (menos texto indexado, sin solapamiento).
2. No guardar `pages.clean_text` en la base (se reconstruye desde el JSON de R2).
3. Menos solapamiento entre fragmentos.
4. Desactivar la lista pendiente de los índices GIN (`fastupdate = off`), que elimina el costo fijo a cambio de
   cargas más lentas.

**Búsqueda semántica (pgvector):** no cabe sin medidas extra. Un vector de 768 dimensiones en `float4` ocupa unos
3 kB por fragmento; con 3 a 4 fragmentos por página, más su índice, sumaría más de 12 kB por página y duplicaría el
espacio. Haría falta `halfvec`, menos dimensiones o guardarlos fuera de Supabase.
