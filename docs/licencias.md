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

## Revisadas para el Paso API (backend; se instalan en la tarea 1)

Árbol completo resuelto con `pip install --dry-run --report` (sin instalar) y licencia tomada de los metadatos de
cada paquete en PyPI (`License-Expression` o clasificadores), el 2026-12-23. Van **solo en el backend**.

| Componente | Versión revisada | Licencia | Lo pide |
|---|---|---|---|
| fastapi | 0.168.4 | MIT | (directa) |
| starlette | 1.11.2 | BSD-3-Clause | fastapi |
| pydantic / pydantic_core | 2.14.4 / 2.50.5 | MIT | fastapi |
| annotated-types, typing-inspection, annotated-doc | 0.8.0, 0.4.5, 0.0.7 | MIT | pydantic / fastapi |
| anyio | 4.16.0 | MIT | starlette |
| opentelemetry-api | 1.46.2 | Apache-2.0 | fastapi (solo la API, sin exportar nada) |
| uvicorn | 0.58.0 | BSD-3-Clause | (directa) |
| click, h11 | 8.5.1, 0.16.0 | BSD-3-Clause, MIT | uvicorn |
| argon2-cffi | 25.1.0 | MIT | (directa) |
| argon2-cffi-bindings | 26.2.0 | MIT | argon2-cffi |
| cffi, pycparser | 2.1.1, 3.12 | MIT-0, BSD-3-Clause | argon2-cffi-bindings |
| boto3, botocore, s3transfer | 1.45.7, 1.45.7, 0.19.5 (instaladas el 24 dic.: 1.45.8, 1.45.8, 0.19.5; misma licencia) | Apache-2.0 | (directa) |
| jmespath, urllib3, python-dateutil | 1.1.0, 2.8.1, 4.0.0 | MIT, MIT, BSD-3-Clause | botocore |
| psycopg-pool | 3.3.4 | LGPL-3.0-only | (directa) |
| typing_extensions, tzdata | 4.16.0, 2026.6 | PSF-2.0, Apache-2.0 | varias (ya adoptadas en el Paso 2) |
| httpx, httpcore, idna (**solo pruebas**) | 0.29.0, 1.0.9, 3.22 | BSD-3-Clause | cliente de pruebas de FastAPI |
| certifi (**solo pruebas**) | 2026.11.20 | MPL-2.0 | httpx, httpcore |

- **psycopg-pool** es de la misma familia que psycopg y tiene la misma licencia (LGPL-3.0); aplica la misma nota del Paso 2:
  se usa sin modificar e instalado desde PyPI en el servidor.
- **certifi (MPL-2.0)** solo entra por httpx, que se usa en las pruebas y no se instala en el servidor. La MPL-2.0 es
  copyleft por archivo: solo obligaría a publicar cambios hechos a los propios archivos de certifi, que no se modifican.
- El procesador no recibe ninguna dependencia nueva: sube con `urllib` de la biblioteca estándar.

## Revisadas para el Paso 4 (frontend; se instalan en la tarea 3)

Revisado el 26 dic. 2026 con los metadatos del registro de npm (`npm view`) y una instalación de prueba sin ejecutar
scripts (`npm install --ignore-scripts`), que da el árbol completo: **136 paquetes**.

| Paquete | Versión | Licencia | Para qué |
|---|---|---|---|
| react, react-dom (y scheduler, que traen) | 19.3.1 | MIT | interfaz; **lo único que llega al navegador** |
| vite, @vitejs/plugin-react | 8.4.6, 6.4.0 | MIT | compilar (solo desarrollo y compilación en Render) |
| typescript | 7.1.2 | Apache-2.0 | comprobar tipos |
| @types/react, @types/react-dom | 19.3.4, 19.3.0 | MIT | tipos |
| vitest, @testing-library/react, /dom, /user-event | 5.1.2, 16.3.3, 10.4.2, 14.6.15 | MIT | **solo pruebas** |
| jsdom | ver nota | MIT | **solo pruebas** (navegador simulado) |

Árbol completo por licencia: MIT 91, Apache-2.0 26, MPL-2.0 12, BSD-2-Clause 2, BSD-3-Clause 2, ISC 2,
BlueOak-1.0.0 1.

- **lightningcss (MPL-2.0)**, con sus 11 variantes opcionales por sistema: lo usa Vite para procesar el CSS al
  compilar. No llega al navegador ni se modifica. La MPL-2.0 es copyleft por archivo: misma nota que certifi.
- **jsdom 30 y 31 piden Node `^24.15.0`** (o 22.22.2+, o 26+); el PC de desarrollo tiene Node 24.11.1. jsdom 29.1.1
  pide `>=24.0.0`. Vite 8.4.6 pide `>=22.12.0` y Vitest 5.1.2 `^24.0.0`: los dos sirven con 24.11.1.

### Fuentes (Paso 4, tarea 5; aprobadas por el desarrollador el 26 dic. 2026)

| Paquete | Versión | Licencia | Para qué |
|---|---|---|---|
| @fontsource/inter | 6.0.0 | OFL-1.1 | letra del texto (maqueta) |
| @fontsource/space-grotesk | 6.0.0 | OFL-1.1 | letra de los títulos (maqueta) |

- Sin dependencias. Los archivos de las fuentes **sí llegan al navegador**: los aloja el propio servidor, porque la
  política de seguridad (`font-src 'self'`) no deja cargarlos de otro sitio.
- **SIL Open Font License 1.1:** permite usar, incluir y redistribuir las fuentes con el software, también en un
  producto entregado a un cliente. Condiciones: no venderlas solas, conservar el aviso de licencia y no usar el
  nombre reservado de la fuente en una versión modificada (no se modifican). El aviso de copyright y la licencia
  viajan con la interfaz: `frontend/public/assets/licencias/` (copias de `node_modules/@fontsource/*/LICENSE`),
  que Vite copia a `dist/assets/licencias/`.
- Solo se importan Inter 400, 500 y 600 y Space Grotesk 600, en latín y latín extendido (`frontend/src/main.tsx`).
  En `dist`: latín de 13 a 23 KB por peso y latín extendido de 11 a 33 KB. El navegador descarga cada archivo solo
  si la página usa letras de ese rango: una página en español, unos 80 KB, guardados un año.

## Descartadas

| Componente | Licencia | Fuente | Motivo |
|---|---|---|---|
| PyMuPDF | "Dual Licensed — GNU AFFERO GPL 3.0 or Artifex Commercial License" | Metadatos de PyPI (`pypi.org/pypi/pymupdf/json`), 2026-12-18 | AGPL-3.0: obligaría a publicar el código del sistema entregado, o a comprar licencia comercial. |
| Ghostscript | GNU Affero GPL, versión 3 o posterior (con excepciones para fuentes y CMaps) | Archivo LICENSE de `ArtifexSoftware/ghostpdl` en GitHub, 2026-12-18 | AGPL-3.0. Por eso tampoco se usa ocrmypdf, que depende de Ghostscript. |
