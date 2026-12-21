# Esquema del JSON del procesador (versión 1.0)

El procesador genera **un archivo JSON por documento**: `<carpeta de salida>/<nombre del PDF>.json`.
Este documento describe sus campos para mapearlos luego al modelo de datos (Paso 2).

- Validación: `processor.output.validate_document(data)` devuelve la lista de errores (vacía si es válido).
  Se hace a mano, sin la librería `jsonschema`. El procesador valida antes de escribir.
- Si el esquema cambia, se sube `SCHEMA_VERSION` en `processor/output.py` y se actualiza este documento.
- El JSON **no lleva fecha de proceso**: procesar dos veces el mismo archivo con la misma configuración da
  exactamente el mismo contenido.
- Coordenadas normalizadas: `0.0` = borde superior o izquierdo de la página visible, `1.0` = inferior o derecho.

## Estructura general

```json
{
  "schema_version": "1.0",
  "processor_version": "0.1.0",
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
`min_word_ratio` (umbrales para decidir si una página necesita OCR), `chunk_target_chars`, `chunk_overlap_chars`.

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
| `text_layer.status` | `text` / `no_text` / `low_quality` | Estado de la capa de texto original. `no_text` → se hizo OCR. `low_quality` solo se informa. |
| `text_layer.visible_chars` | entero | Caracteres no blancos de la capa de texto original. |
| `text_layer.word_ratio` | número o `null` | Proporción de tokens que parecen palabras o números. |
| `text_source` | `pdf_text_layer` / `ocr` | De dónde sale el texto de `lines`. |
| `lines[]` | lista | Texto **original** de la página, línea por línea: `text`, `top`, `bottom`, `left`, `right`. El texto crudo de la página es `"\n".join(line.text)`. Los índices de esta lista son los que usan `printed.source_line`, `clean.removed[].line` y `chunks[].page_spans[].line_start/line_end`. |
| `ocr` | objeto o `null` | Solo si `text_source = ocr`: `lang`, `dpi`, `image_width`, `image_height` (píxeles de la imagen renderizada) y `words[]` con `text`, `conf` (0–100), `left`, `top`, `width`, `height` (píxeles), `block`, `paragraph`, `line`. Sirve para resaltar más adelante sobre la imagen de la página. |
| `printed.page` | texto o `null` | **Página impresa para citar** (`"44"`, `"xii"`). `null` = no se pudo determinar. |
| `printed.value` | entero o `null` | Valor numérico (romanos convertidos). |
| `printed.style` | `arabic` / `roman` / `null` | Tipo de numeración. |
| `printed.confidence` | `high` / `inferred` / `manual` / `none` | **Alta**: lectura limpia confirmada por las vecinas. **Inferida**: hubo que corregir caracteres ("13 O" → 130, "12 2" → 122) o se dedujo de las vecinas. **Manual**: fijada por el ajuste manual. **None**: sin determinar. |
| `printed.needs_review` | booleano | "Por verificar": sin número, o el número visible contradice la secuencia. |
| `printed.raw` | texto o `null` | El número tal como se leyó en la página (ej. `"13 O"`), si hubo lectura. |
| `printed.source_line` | entero o `null` | Índice en `lines` de la línea donde se leyó el número. |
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
| `pages[].pdf_page`, `text_source`, `text_layer.status` | `pages.pdf_page`, `text_source`, `text_layer_status` | Clave (`document_id`, `pdf_page`). |
| `pages[].printed.page`, `value`, `style`, `confidence`, `needs_review`, `raw` | `pages.printed_page`, `printed_value`, `printed_style`, `printed_confidence`, `printed_needs_review`, `printed_raw` | La base comprueba que número, valor y estilo vayan juntos y que coincidan con la confianza. |
| `pages[].clean.text` | `pages.clean_text` | |
| `chunks[].index`, `text`, `overlap_prev`, páginas, confianzas, `page_spans` | `chunks.*` (`index` → `chunk_index`) | Las páginas inicial y final deben existir en `pages`. Índices: `es_tsvector(text)` y trigramas sobre `f_unaccent(lower(text))`. |
| `chunks[].chunk_id` | — | No se guarda: se arma con `doc_id` + `chunk_index`. |
| `pages[].lines`, `pages[].ocr`, `width`, `height`, `text_layer.visible_chars`, `word_ratio`, `printed.source_line`, `clean.removed`, `clean.ends_with_hyphen` | — | No van a la base: quedan en el JSON completo, que irá a R2 (Paso 3). |

## Carpeta de trabajo (no forma parte del JSON)

`<salida>/.trabajo/<sha256[:16]>-<clave de configuración>/pagina_00001.json`: una página terminada por archivo,
para poder reanudar un proceso interrumpido. Se puede borrar sin perder nada: solo obliga a repetir el OCR.
