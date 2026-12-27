# Esquema del JSON del procesador (versión 1.3)

El procesador genera **un archivo JSON por documento**: `<carpeta de salida>/<nombre del PDF>.json`.
Este documento describe sus campos para mapearlos luego al modelo de datos (Paso 2).

- Validación: `processor.output.validate_document(data)` devuelve la lista de errores (vacía si es válido).
  Se hace a mano, sin la librería `jsonschema`. El procesador valida antes de escribir.
- Si el esquema cambia, se sube `SCHEMA_VERSION` en `processor/output.py` y se actualiza este documento.
- El JSON **no lleva fecha de proceso**: procesar dos veces el mismo archivo con la misma configuración da
  exactamente el mismo contenido.
- Coordenadas normalizadas: `0.0` = borde superior o izquierdo de la página visible, `1.0` = inferior o derecho.
- **Versión 1.1** (27 dic. 2026, procesador 0.2.0): cada página lleva `extraction_error`; `text_source` admite
  `none` y `text_layer.status` admite `unreadable` (páginas cuya capa de texto no pasó la comprobación de
  seguridad). La API acepta 1.0 y 1.1; la base necesita la migración 0016 para las páginas fallidas.
- **Versión 1.2** (27 dic. 2026, procesador 0.3.0): el bloque `ocr` lleva `mean_conf`, `unread_lines` y
  `needs_review` (líneas con tinta que el OCR no leyó). La API acepta 1.0, 1.1 y 1.2; la base necesita la
  migración 0017 para guardar la marca.
- **Versión 1.3** (27 dic. 2026, procesador 0.4.0): OCR forzado. `config.force_ocr` y, en el bloque `ocr`,
  `forced`, `layer_similarity` y `layer_chars`. La API acepta 1.0–1.3; no hace falta migración (los rangos
  quedan en `documents.processing_config`).

## Estructura general

```json
{
  "schema_version": "1.3",
  "processor_version": "0.4.0",
  "document": { ... },
  "config": { ... },
  "manual_rules": [ ... ],
  "pages": [ ... ],
  "chunks": [ ... ]
}
```

## `document`

| Campo | Tipo | Significado |
|---|---|---|
| `doc_id` | texto o `null` | DOC_ID de la matriz (ej.: `DOC-001`), si se indicó con `--doc-id`. |
| `source_file` | texto | Nombre del PDF procesado (sin carpeta). |
| `sha256` | texto (64 hex) | Huella del archivo. Identifica el PDF aunque cambie de nombre. |
| `page_count` | entero | Número de páginas del PDF. |
| `printed_page_summary` | objeto | Conteo de páginas por confianza de la página impresa: `high`, `inferred`, `manual`, `none`, y `needs_review` (páginas "por verificar"). |

## `config`

Parámetros con que se generó el archivo: `ocr_lang` (ej. `spa+eng+fra`), `ocr_dpi`, `min_chars` y
`min_word_ratio` (umbrales para decidir si una página necesita OCR), `chunk_target_chars`, `chunk_overlap_chars`
y, desde la versión 1.3, `force_ocr`: lista de rangos `[desde, hasta]` de páginas **del PDF** cuyo texto se forzó a
salir del OCR (`--forzar-ocr`), ordenados y unidos (`[]` si no se forzó ninguna). Cada página de esos rangos tiene
`text_source = ocr` con `ocr.forced = true` (o es una página fallida, `none`). **Página impresa de una página
forzada** (procesador 0.4.1): se detecta con la capa original (sus líneas del borde, que solo se guardan en la
carpeta de trabajo) y el texto sale del OCR. Si la capa y el OCR dan números distintos, queda nula y por verificar;
si la capa no es legible o no pasa la comprobación (`text_layer.status` distinto de `text`), se usa el OCR, como sin forzar. `printed.raw` es entonces la lectura de la capa, y `printed.source_line`
apunta a la línea del OCR con el mismo número (o es `null` si el OCR no lo leyó).

## `manual_rules`

Copia del ajuste manual de páginas usado (vacío si no hubo). Cada regla:
`pdf_from`, `pdf_to` (rango de páginas del PDF), `first_printed` (número arábigo o romano de la primera página
del rango, o `null` para forzar "sin número"), `note`.

Formato del archivo de ajuste (`--ajuste ajuste.json`):

```json
{"rules": [{"pdf_from": 36, "pdf_to": 36, "first_printed": "39", "note": "Primera parte"}]}
```

## `pages[]` (una por página del PDF, en orden, `pdf_page` desde 1)

| Campo | Tipo | Significado |
|---|---|---|
| `pdf_page` | entero | Página del archivo PDF (1 = primera). |
| `width`, `height` | número | Tamaño de la página visible, en puntos PDF. |
| `text_layer.status` | `text` / `no_text` / `low_quality` / `unreadable` | Estado de la capa de texto original. `no_text` → se hizo OCR. `low_quality` solo se informa. `unreadable` → la capa de texto no pasó la comprobación de seguridad (las dos lecturas de PDFium no coinciden): la página se rehízo con OCR o quedó fallida. |
| `text_layer.visible_chars` | entero | Caracteres no blancos de la capa de texto original. |
| `text_layer.word_ratio` | número o `null` | Proporción de tokens que parecen palabras o números. |
| `text_source` | `pdf_text_layer` / `ocr` / `none` | De dónde sale el texto de `lines`. `none` = **página fallida**: capa de texto ilegible y sin OCR (p. ej., falta Tesseract); no tiene líneas, su página impresa es nula y queda por verificar. Al repetir el proceso se reintenta. |
| `extraction_error` | texto o `null` | Por qué la capa de texto no es fiable (solo con `text_layer.status = unreadable`). Sin texto del documento: posiciones y cantidades. |
| `lines[]` | lista | Texto **original** de la página, línea por línea: `text`, `top`, `bottom`, `left`, `right`. El texto crudo de la página es `"\n".join(line.text)`. Los índices de esta lista son los que usan `printed.source_line`, `clean.removed[].line` y `chunks[].page_spans[].line_start/line_end`. |
| `ocr` | objeto o `null` | Solo si `text_source = ocr`: `lang`, `dpi` (la resolución usada de verdad: desde el procesador 0.3.0, si la página es una sola imagen con menos resolución que `ocr_dpi`, la de la imagen), `image_width`, `image_height` (píxeles de la imagen renderizada) y `words[]` con `text`, `conf` (0–100), `left`, `top`, `width`, `height` (píxeles), `block`, `paragraph`, `line`. Sirve para resaltar más adelante sobre la imagen de la página. Desde la versión 1.2, además: `mean_conf` (confianza media de Tesseract en las palabras, 0–100, o `null` sin palabras; **no detecta las líneas perdidas**: una línea saltada no da palabras), `unread_lines` (lista de `[top, bottom]` normalizados: franjas con tinta en el 15 % o más del ancho que quedan después de tapar las cajas de las palabras leídas) y `needs_review` (`true` si `unread_lines` no está vacía; debe coincidir). Desde la versión 1.3: `forced` (la página está en `config.force_ocr`), `layer_similarity` (parecido entre la capa de texto original y el OCR, 0–100, un decimal, palabra por palabra sin mayúsculas, tildes ni signos; informativo: no dice cuál acierta) y `layer_chars` (caracteres de la capa original). **El texto de la capa no se guarda.** Los dos son `null` si la página no se forzó o si su capa era ilegible. |
| `printed.page` | texto o `null` | **Página impresa para citar** (`"44"`, `"xii"`). `null` = no se pudo determinar. |
| `printed.value` | entero o `null` | Valor numérico (romanos convertidos). |
| `printed.style` | `arabic` / `roman` / `null` | Tipo de numeración. |
| `printed.confidence` | `high` / `inferred` / `manual` / `none` | **Alta**: el número se leyó limpio **en la capa de texto**, en la franja de encabezado o de pie, y la secuencia de páginas lo confirma. No garantiza que se vea impreso: hay PDF que guardan en la capa de texto un número invisible (Restrepo, PDF 3 y 77). **Inferida**: hubo que corregir caracteres ("13 O" → 130, "12 2" → 122) o se dedujo de las vecinas. **Manual**: fijada por el ajuste manual. **None**: sin determinar. |
| `printed.needs_review` | booleano | "Por verificar": sin número, o el número visible contradice la secuencia. |
| `printed.raw` | texto o `null` | El número tal como se leyó en la página (ej. `"13 O"`), si hubo lectura. |
| `printed.source_line` | entero o `null` | Índice en `lines` de la línea donde se leyó el número; la limpieza la quita del texto. En una página `inferred` puede señalar una línea de la franja con justo el número deducido que no cuenta como lectura (p. ej. un encabezado que no se repite): se quita igual, pero `raw` queda en `null`. |
| `clean.text` | texto | Texto limpio de la página (sin encabezados/pies, palabras cortadas unidas, espacios normalizados); líneas unidas con `"\n"`. Los fragmentos apuntan a posiciones de este texto. |
| `clean.removed[]` | lista | Líneas quitadas: `line` (índice en `lines`) y `reason` (`page_number_line`, `bare_number`, `running_header`). |
| `clean.ends_with_hyphen` | booleano | La última palabra quedó cortada y no se pudo unir con la página siguiente. |

## `chunks[]` (fragmentos, en orden de lectura)

| Campo | Tipo | Significado |
|---|---|---|
| `chunk_id` | texto | `<doc_id>-00001`; si no hay `doc_id`, los primeros 12 caracteres del `sha256`. Estable para el mismo archivo y configuración. |
| `index` | entero | Posición (1, 2, 3…). |
| `text` | texto | Texto del fragmento (líneas unidas con espacio; párrafos separados por una línea en blanco). Hasta `chunk_target_chars` caracteres. |
| `overlap_prev` | entero | Cuántos caracteres del inicio repiten el final del fragmento anterior. |
| `pdf_page_start`, `pdf_page_end` | entero | Primera y última página del PDF que toca el fragmento. |
| `printed_page_start`, `printed_page_end` | texto o `null` | Página impresa inicial y final (para citar una cita que cruza de página). |
| `printed_confidence_start`, `printed_confidence_end` | texto | Confianza de cada una (`high`, `inferred`, `manual`, `none`). |
| `page_spans[]` | lista | Qué parte de cada página cubre: `pdf_page`, `char_start` y `char_end` (posiciones en `pages[].clean.text` de esa página), `line_start` y `line_end` (índices en `pages[].lines`). Permite dar la **página exacta** de una coincidencia dentro del fragmento. |

## Correspondencia con el modelo de datos (Paso 2, migración `0002`)

Se carga con `python -m api.db cargar-json ARCHIVO [--doc-id DOC-NNN] [--reemplazar]` (backend).

| JSON | Tabla.columna | Notas |
|---|---|---|
| `document.doc_id` (o `--doc-id`) | `documents.doc_id` | Obligatorio, `DOC-` + 3 o más dígitos, único. |
| `document.source_file`, `sha256`, `page_count`, `printed_page_summary` | `documents.*` | `sha256` único: el mismo PDF no entra dos veces (salvo `--reemplazar`). |
| `schema_version`, `processor_version`, `config`, `manual_rules` | `documents.schema_version`, `processor_version`, `processing_config`, `manual_rules` | `config` y `manual_rules` en jsonb. |
| `pages[].pdf_page`, `text_source`, `text_layer.status` | `pages.pdf_page`, `text_source`, `text_layer_status` | Clave (`document_id`, `pdf_page`). Una página `none` debe ser `unreadable` y sin texto (migración 0016). |
| `pages[].printed.page`, `value`, `style`, `confidence`, `needs_review`, `raw` | `pages.printed_page`, `printed_value`, `printed_style`, `printed_confidence`, `printed_needs_review`, `printed_raw` | La base comprueba que número, valor y estilo vayan juntos y que coincidan con la confianza. |
| `pages[].clean.text` | `pages.clean_text` | |
| `pages[].ocr.needs_review` | `pages.ocr_needs_review` | Migración 0017. Solo puede ser verdadero en una página `ocr`. En un JSON 1.2, toda página `ocr` debe traerlo. La búsqueda, el verificador y la API lo devuelven como `ocr_review` en cada página. |
| `chunks[].index`, `text`, `overlap_prev`, páginas, confianzas, `page_spans` | `chunks.*` (`index` → `chunk_index`) | Las páginas inicial y final deben existir en `pages`. Índices: `es_tsvector(text)` y trigramas sobre `f_unaccent(lower(text))`. |
| `chunks[].chunk_id` | — | No se guarda: se arma con `doc_id` + `chunk_index`. |
| `pages[].lines`, el resto de `pages[].ocr`, `extraction_error`, `width`, `height`, `text_layer.visible_chars`, `word_ratio`, `printed.source_line`, `clean.removed`, `clean.ends_with_hyphen` | — | No van a la base: quedan en el JSON completo, que irá a R2 (Paso 3). |

## Carpeta de trabajo (no forma parte del JSON)

`<salida>/.trabajo/<sha256[:16]>-<clave de configuración>/pagina_00001.json`: una página terminada por archivo,
para poder reanudar un proceso interrumpido. Se puede borrar sin perder nada: solo obliga a repetir el OCR.
