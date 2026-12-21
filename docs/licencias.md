# Licencias de dependencias

El software se entrega a un cliente: solo se adoptan licencias permisivas (MIT, BSD, Apache o equivalentes).
Cada fila indica dónde se verificó y cuándo. Volver a verificar al actualizar versiones.

## Adoptadas (Paso 1 — procesador)

| Componente | Versión revisada | Licencia | Fuente de la verificación | Fecha |
|---|---|---|---|---|
| pypdfium2 | 5.15.2 | BSD-3-Clause o Apache-2.0 (+ licencias de dependencias: PDFium y terceros, incluidas en el paquete) | Metadatos de PyPI (`pypi.org/pypi/pypdfium2/json`) | 2026-12-18 |
| pytesseract | 0.3.13 | Apache-2.0 | Metadatos de PyPI | 2026-12-18 |
| Pillow (dependencia de pytesseract) | 13.0.0 | MIT-CMU | Metadatos de PyPI (`license_expression`) | 2026-12-18 |
| Tesseract OCR (programa) | 5.4.0.20240606 (instalado con winget, build UB Mannheim) | Apache-2.0 | GitHub `tesseract-ocr/tesseract`, archivo LICENSE | 2026-12-18 |
| Datos de idioma `tessdata_fast` (spa, eng, fra, osd) | rama `main` | Apache-2.0 | GitHub `tesseract-ocr/tessdata*`, archivo LICENSE | 2026-12-18 |
| Instalador de Tesseract para Windows (UB Mannheim) | — | Apache-2.0 | GitHub `UB-Mannheim/tesseract`, archivo LICENSE | 2026-12-18 |
| pytest (solo desarrollo, no se distribuye) | 9.2.0 | MIT | Metadatos de PyPI | 2026-12-18 |
| setuptools (solo construcción) | — | MIT | — (pendiente de anotar la versión al empaquetar) | — |

**Pendiente:** al llegar al instalador, revisar el detalle de las licencias de terceros que trae el wheel de pypdfium2
(carpeta de licencias dentro del paquete instalado) e incluirlas en el instalador.

## Adoptadas (Paso 2 — backend y herramientas de base de datos)

Estas librerías van **solo en el backend**. El procesador, que se instala en el PC del investigador, no las incluye.

| Componente | Versión revisada | Licencia | Fuente de la verificación | Fecha |
|---|---|---|---|---|
| psycopg (psycopg 3) | 3.3.10 | LGPL-3.0-only | Metadatos del paquete instalado (`License-Expression`) | 2026-12-20 |
| psycopg-binary | 3.3.10 | LGPL-3.0-only; trae libpq (PostgreSQL License) y OpenSSL 3 (Apache-2.0) como DLL | Metadatos del paquete instalado y DLL en `psycopg_binary.libs` | 2026-12-20 |
| openpyxl | 3.1.5 | MIT | Metadatos del paquete instalado | 2026-12-20 |
| et_xmlfile (dependencia de openpyxl) | 2.0.0 | MIT | Metadatos del paquete instalado | 2026-12-20 |
| typing-extensions (dependencia de psycopg) | 4.16.0 | PSF-2.0 | Metadatos del paquete instalado | 2026-12-20 |
| tzdata (dependencia de psycopg en Windows) | 2026.6 | Apache-2.0 | Metadatos del paquete instalado | 2026-12-20 |

**Sobre la LGPL de psycopg** (elegido por el desarrollador el 20 dic. 2026): se usa como librería, sin modificarla, y se
instala desde PyPI en el servidor. La LGPL no obliga a publicar el código del sistema que la usa así; si algún día se
modificara psycopg o se distribuyera dentro de un ejecutable, habría que revisar de nuevo las obligaciones.

## Descartadas

| Componente | Licencia | Fuente | Motivo |
|---|---|---|---|
| PyMuPDF | "Dual Licensed — GNU AFFERO GPL 3.0 or Artifex Commercial License" | Metadatos de PyPI (`pypi.org/pypi/pymupdf/json`), 2026-12-18 | AGPL-3.0: obligaría a publicar el código del sistema entregado, o a comprar licencia comercial. |
| Ghostscript | GNU Affero GPL, versión 3 o posterior (con excepciones para fuentes y CMaps) | Archivo LICENSE de `ArtifexSoftware/ghostpdl` en GitHub, 2026-12-18 | AGPL-3.0. Por eso tampoco se usa ocrmypdf, que depende de Ghostscript. |
