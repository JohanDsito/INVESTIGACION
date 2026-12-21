# Informe del Paso 1 — Procesador local

**Fase 1 · Paso 1.** Cierre: 18 de diciembre de 2026.
Mediciones en el PC de desarrollo (Windows 11, Python 3.12.2, Tesseract 5.4.0), con los dos PDF de `fixtures/`.

## 1. Resumen

El procesador local está terminado. Recibe un PDF y entrega un JSON con:
- el texto de cada página, tomado de la capa de texto o, si no la hay, del OCR con coordenadas de cada palabra;
- la **página impresa** de cada página, con su nivel de confianza;
- el texto limpio de cada página;
- los **fragmentos**, con su página inicial y final, del PDF e impresa.

El proceso se puede interrumpir y reanudar, y procesar dos veces el mismo archivo da el mismo resultado.

- **Pruebas automáticas:** 163, todas pasan (unas 100 s). Se reparten en 6 archivos de pruebas unitarias, con datos sintéticos, y 8 de integración con los PDF reales.
- **Página impresa:** de las 22 páginas de referencia verificadas (revisión asistida: Claude propuso los valores y el desarrollador los comprobó), **ninguna sale con un número equivocado**.
- **Código en GitHub:** rama `main`, un commit por tarea.

## 2. Qué se construyó

| Tarea | Módulo | Qué hace |
|---|---|---|
| 0 | — | Repositorio, entorno, licencias verificadas ([licencias.md](licencias.md)). |
| 1 | `extract.py` | Texto por página con pypdfium2, líneas con posición normalizada. |
| 2 | `ocr_check.py` | Decide qué páginas necesitan OCR (sin capa de texto). La baja calidad solo se informa. |
| 3 | `ocr.py` | OCR con pypdfium2 (imagen a 300 ppp) + Tesseract `spa+eng+fra`. Guarda la caja y la confianza de cada palabra. |
| 4 | `printed_page.py` | Página impresa. Busca números en encabezados y pies, exige que las páginas vecinas los confirmen y que la secuencia crezca, e infiere solo entre páginas seguras con el mismo desfase. Admite ajuste manual por documento. |
| 5 | `cleaning.py` | Quita encabezados y pies, une palabras cortadas (también entre páginas) y normaliza espacios. |
| 6 | `chunking.py` | Párrafos deducidos de la posición de las líneas. Fragmentos de hasta 1.000 caracteres con 200 de solapamiento, página inicial y final, y `page_spans`. |
| 7 | `pipeline.py`, `output.py`, `cli.py` | Comando, caché por página para reanudar, JSON validado. Esquema en [esquema_json.md](esquema_json.md). |

Dependencias del procesador: `pypdfium2` (BSD-3/Apache-2.0), `pytesseract` (Apache-2.0), `Pillow` (MIT-CMU) y el programa Tesseract (Apache-2.0). **No se usan PyMuPDF ni Ghostscript**, ambos con licencia AGPL-3.0.

## 3. Resultados con los documentos de prueba

| | *Respuestas* | *El oficio de sociólogo* |
|---|---|---|
| Páginas | 176 | 373 |
| Páginas con OCR | 6 (PDF 1, 2, 3, 5, 6, 7) | 8 páginas vacías (27, 83, 99, 129, 205, 327, 345, 351); el resto conserva el OCR de ABBYY |
| Tiempo de la 1.ª ejecución | 11,9 s | 6,4 s |
| Tiempo al repetir (reutiliza todo) | 1,2 s | 2,8 s |
| Tamaño del JSON | 3,3 MB | 5,5 MB |
| Página impresa alta / inferida / nula | 155 / 11 / 10 | 266 / 101 / 6 |
| Páginas "por verificar" | 14 | 25 |
| Líneas de encabezado/pie quitadas | 161 | 328 |
| Fragmentos (largo mín./mediana/máx.) | 769 (499 / 827 / 999) | 1.198 (500 / 864 / 999) |
| Fragmentos que cruzan de página | 211 | 436 |

### 3.1 Página impresa

- ***Respuestas*** tiene **10 tramos con desfases distintos**, de +3 a +20, porque el escaneo omite páginas entre capítulos. El detector encuentra los 10 tramos y da números siempre crecientes.
- ***El oficio*** tiene desfase −1 en todo el libro. Las 367 páginas con número lo respetan.
- **Niveles de confianza (decisión del desarrollador, por R2):**
  - **Alta:** el número se leyó limpio y las vecinas lo confirman.
  - **Inferida:** hubo que corregir caracteres, o el número se dedujo de las vecinas. Se conserva lo que se leyó: por ejemplo `raw = "13 O"`.
  - **Nula:** no se pudo determinar. Va siempre marcada "por verificar".
- **Correcciones de caracteres:** 3 en *Respuestas* ("12 2", "13 O", "I 33") y 25 en *El oficio*, todas con dígitos separados por el OCR de ABBYY ("19 9", "33 4"…).

**Contra la tabla de referencia verificada** (`procesador/tests/ground_truth/`, 13 filas de *Respuestas* y 9 de *El oficio*):

| Resultado | Filas |
|---|---|
| Correcta, confianza alta | Respuestas 8, 37, 40, 41 · Oficio 7 |
| Correcta, inferida | Respuestas 9, 14, 115, 117, 118 · Oficio 9, 10, 148, 208, 284, 352, 369 |
| Nula, como se esperaba | Respuestas 4, 36, 142 · Oficio 1 |
| Nula, permitido por la regla (esperado 129) | Respuestas 114 |
| **Incorrecta** | **ninguna** |

En todas las trampas de OCR ("19", "199", "13 9", "150", "22 7", "286", "354", "371") el número mal leído **nunca** se devuelve.

### 3.2 Criterios de aceptación de la Fase 1 relacionados

| Criterio | Estado tras el Paso 1 |
|---|---|
| Buscar una frase conocida de *Respuestas* devuelve el fragmento con la página impresa correcta | **Preparado, falta la búsqueda (Paso 3).** La frase de la PDF 40 cae en un fragmento que va de la impresa 43 a la 44, ambas con confianza alta. Para dar la página exacta (44), la búsqueda debe usar `page_spans`. |
| Una cita con errores de OCR de *El oficio* se encuentra con el verificador | **Preparado.** Se conserva el texto de ABBYY con sus errores. El verificador es del Paso 3. |
| La fila exportada se pega en la hoja 09 sin romper nada | No corresponde a este paso (Paso 5). |

## 4. Verificado y no verificado

### Verificado (probado o comprobado)

- **Extracción:** número de páginas, encabezados en la línea superior y páginas sin capa de texto, en los dos libros.
- **OCR:** en 3 páginas de *Respuestas* convertidas en imagen, el texto del OCR coincide entre 99,4 % y 99,9 % con el texto original. Todas las palabras tienen su caja dentro de la imagen.
- **Página impresa:** 22 filas de referencia verificadas en una revisión asistida (Claude propuso los valores y el desarrollador los comprobó), 6 por imagen y 16 por vecinas, más las pruebas sintéticas de casos límite: romanos, láminas, notas al pie y desfases que cambian.
- **Limpieza:** ninguna página limpia empieza con el encabezado del libro y no queda ninguna marca de corte de PDFium. "intención" se une a través del salto de página.
- **Fragmentos:**
  - ningún carácter del texto limpio se pierde;
  - las posiciones de `page_spans` coinciden con el texto de cada página;
  - el resultado se repite igual en cada ejecución.
- **Proceso completo:**
  - interrumpido en la página 50 y reanudado, da un JSON **idéntico byte a byte** al de una ejecución sin interrupción;
  - una página guardada dañada se vuelve a procesar, y solo esa;
  - si cambia la configuración del OCR, se usa otra carpeta de trabajo;
  - el ajuste manual se aplica y queda registrado.
- **Comando:** procesa, muestra el progreso, informa en español los errores de archivo inexistente, archivo que no es PDF y configuración inválida, y termina con el código correspondiente.

### No verificado

- **Escaneos reales del cliente.** El OCR se probó con páginas generadas desde un PDF limpio, que es el caso fácil. La calidad con escaneos reales (papel inclinado, manchas, dos columnas) está por medir.
- **El documento de 800 páginas.** Si es un escaneo completo, la estimación es de unos 27 minutos a unos 2 s por página, con un JSON de unos 14 MB.
- **Ctrl+C real en la consola.** Está programado (mensaje en español, código 130) y la reanudación está probada simulando la interrupción, pero no se apretó Ctrl+C a mano.
- **Filas de referencia sin verificar:** 4 de *Respuestas* (PDF 65, 100, 110, 176) y 6 de *El oficio* (PDF 6, 27, 130, 200, 345, 373). No se usan en las pruebas.
- **Números romanos en un libro real.** Ninguno de los dos libros de prueba los usa; solo están probados con datos sintéticos.

## 5. Limitaciones conocidas

1. **Notas al pie.** No se separan del cuerpo del texto. PDFium a veces las intercala, y un párrafo puede quedar partido alrededor de la nota. El texto no se pierde: queda en fragmentos vecinos.
2. **Palabras cortadas sin unir:** quedan 12 líneas (1 en *Respuestas* y 11 en *El oficio*). En unos casos la línea siguiente es basura de OCR o una nota al pie; en otro es un compuesto real ("líder-"seguidor""). Se dejan así a propósito.
3. **Encabezados poco repetidos:** un encabezado que se repite en menos de 3 páginas no se quita. Ejemplo: "6 ÍNDICK" en *El oficio* PDF 9, una página del índice.
4. **Avisos "por verificar" conservadores.** Algunas páginas se marcan aunque su número inferido es correcto. Pasa, por ejemplo, cuando un título de capítulo empieza con número ("4. Double bind…"), porque contradice la secuencia. Es preferible a lo contrario.
5. **Inicio y final de libro.** Antes del primer número visible y después del último, la página queda nula (nunca se extrapola). Afecta sobre todo a portadas y créditos, que rara vez se citan.

## 6. Pendientes para pasos siguientes

- **Instalador de un clic** (a confirmar: PyInstaller + instalador). Debe incluir Tesseract y los datos de idioma en `%LOCALAPPDATA%\processor\tessdata`, y las licencias de terceros de pypdfium2.
- **Página exacta de una coincidencia** usando `page_spans` (Paso 3, búsqueda).
- **Probar con los 3 a 5 documentos reales del cliente**, incluido el de 800 páginas.
- **Soporte de .docx**, ya decidido para más adelante.
- **Decisiones del Paso 2** (modelo de datos): qué partes del JSON van a la base de datos. Por ejemplo, si `lines` y `ocr.words` se guardan o se quedan fuera, considerando el límite de 0,5 GB de Supabase. Hay un mapeo sugerido en [esquema_json.md](esquema_json.md).
