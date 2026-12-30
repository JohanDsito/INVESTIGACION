# CLAUDE.md — Sistema de apoyo a la investigación doctoral

Este archivo da el contexto completo del proyecto. Léelo entero antes de proponer o escribir código.

## 1. Qué es y para quién

Sistema para un investigador doctoral cuya tesis trata sobre **la calidad de la educación en Colombia**. Trabaja con la metodología de Pierre Bourdieu y lleva su análisis en una matriz de Excel propia (**Matriz Maestra V7**).

Su mayor costo de tiempo es **buscar y leer**. Ejemplo real: necesitaba un fragmento pequeño de un documento de 800 páginas y no tenía forma de encontrarlo sin leerlo completo.

El sistema tiene tres propósitos:

1. **Encontrar** documentos nuevos en internet: académicos, institucionales, organismos internacionales, gratuitos y de pago.
2. **Buscar dentro** de los documentos que el investigador ya tiene, devolviendo fragmentos con **número de página impresa**.
3. **Llevar a la matriz** cada hallazgo con cita, página, DOC_ID y localizador, listo para pegar en su Excel.

Usuario final: una sola persona, el investigador. No es técnico. Usa **Windows**.
Desarrollador: estudiante de Ingeniería de Software por graduarse. Presupuesto de infraestructura: **cero** (solo planes gratuitos).

## 2. Reglas del método que el software DEBE respetar

Vienen del propio manual de codificación del investigador (hoja "00 Manual Uso" de la matriz).

- **P1 / R1 — Ruptura:** ningún código teórico se asigna porque una palabra aparezca en el texto. El sistema **solo sugiere** códigos; nunca codifica solo. Toda asignación la confirma el investigador.
- **R2 — Trazabilidad:** toda afirmación debe poder rastrearse a documento + página. Nada de resúmenes sin cita. Si algo no se puede verificar, se marca como no verificado.
- **Coaparición ≠ relación** (Libro de Códigos, código REL): si dos agentes aparecen juntos, se muestra como "pista", nunca como relación.
- **P6 — Contraste:** la evidencia negativa importa tanto como la favorable. Debe existir búsqueda de contraevidencia (Fase 3).
- **Umbrales probatorios:** cada código del "02 Libro Codigos" tiene "Evidencia mínima", "Codificar cuando…" y "No codificar cuando…". El sugeridor muestra esos textos y avisa cuando no se cumple el umbral.

## 3. La matriz de Excel (fuente de verdad del investigador)

Archivo: `Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx` (copia en `fixtures/`, no se versiona).

**Reglas duras sobre el Excel:**
- **Nunca escribir en el archivo original.** Al abrirlo, openpyxl advierte que no soporta las extensiones de formato condicional y validación de datos, y las elimina al guardar. El sistema **exporta filas** (CSV/TSV o un .xlsx aparte) para que el investigador las pegue.
- **No cambiar ni quitar colores de celdas.** Son marcas de revisión del investigador.
- Algunas columnas son fórmulas (ej.: "Documento" en 09 usa VLOOKUP por DOC_ID). La exportación debe dejar esas columnas vacías o fuera, para no pisar la fórmula.
- **Problema conocido:** en "01 Matriz Maestra", las listas desplegables parecen corridas una columna. Por ejemplo, la lista de "Estado de codificación" está aplicada a la columna M (PPEA) y no a la N. Está pendiente de revisar con el cliente. No asumir que las validaciones están bien alineadas.

**Hojas:** 00 Manual Uso · 01 Matriz Maestra (una fila por documento, 63 documentos hoy) · 02 Libro Codigos · 03 Control Hipotesis · 04 Estados Campo · 05 Comprobacion Campo · 06_Bitacora Reflexiva · 07 Resumen · 08 Codificacion Teorica · 09 Registro Evidencias (vacía hoy) · 10 Agentes Posiciones · 11 Relaciones Agentes · 12 Listas Validacion.

**01 Matriz Maestra (fila de encabezados = fila 3; datos desde fila 4):**
DOC_ID | Categoría del corpus | N° categoría | Documento | Autor(es) / institución | AG_ID productor | Año / período | Tipo de fuente | Organismo / institución / revista | Enfoque teórico-metodológico | Fuente / tabla del Estado del Arte | Aporte preliminar del Estado del Arte | PPEA — posición preliminar del Estado del Arte | Estado de codificación | Fuente primaria consultada | Naturaleza de la fuente | Estatuto principal de evidencia | … (columnas analíticas) … | Avance de codificación (%) (fórmula)

**09 Registro Evidencias (encabezados fila 3; datos desde fila 4) — destino principal de la Fase 1:**
EVID_ID | DOC_ID | Documento (FÓRMULA, no escribir) | Fecha de registro | Estatuto de evidencia | Fuente primaria consultada | Cita / extracto probatorio | Página / párrafo | Afirmación que sustenta u objeta | Código teórico relacionado | Hipótesis relacionada | DOC_ID de contraste | Estatus de verificación | Fuerza de sustentación | Riesgo epistemológico | Localizador / URL / archivo | Observaciones

**Listas de valores (hoja 12):**
- Estatuto de evidencia: ED, ES, EC, IR, HP, EN, NA
- Estado de codificación: No iniciado, En curso, Codificado, Revisado
- Fuente primaria consultada: No, Parcial, Sí
- Estatus de verificación: Pendiente, Verificada, Contrastada, Refutada, Requiere fuente primaria
- Fuerza de sustentación: E1 — Directa, E2 — Convergente, E3 — Inferencia relacional, E4 — Hipótesis abierta
- Hipótesis: HP-G, HP-01 … HP-05
- Riesgo epistemológico: lista de 16 valores en la hoja 12 (I2:I17). Es material del cliente: no se copia al repositorio; se carga desde la matriz.
- Código teórico relacionado: validado contra los 31 códigos de la hoja 02 (A4:A34). También material del cliente: se carga desde la matriz.

En la hoja 09 las listas desplegables están bien alineadas (verificado el 20 dic. 2026), a diferencia de la hoja 01.

Leer el Excel siempre en modo lectura (`openpyxl.load_workbook(..., read_only=True)` o pandas). Los ID (DOC-001, EVID-001…) siguen el formato existente.

## 4. Arquitectura acordada

| Pieza | Dónde corre | Tecnología |
|---|---|---|
| **Procesador** | PC Windows del investigador | Python. Extrae texto por página con `pypdfium2`; si la página es escaneo, hace OCR con `pypdfium2` (imagen) + `pytesseract` (Tesseract, `spa+eng+fra`), **sin ocrmypdf ni Ghostscript**. Detecta la página impresa y divide en fragmentos. En el Paso 1 entrega un JSON local por documento; la subida llega en los Pasos 2 y 3. Se empaqueta como instalador de un clic (a confirmar: PyInstaller + instalador). Ver §12. |
| **Backend / API** | Render (plan gratis) | Python + FastAPI |
| **Base de datos** | Supabase (plan gratis) | PostgreSQL: texto completo en español, `pg_trgm` (búsqueda aproximada), `pgvector` (semántica, Fase 1 opcional) |
| **Archivos PDF** | Backblaze B2 (plan gratis; decidido en el Paso API, §15) | Almacenamiento compatible con S3 |
| **Frontend** | Servido por la misma API en Render (decidido en el Paso 4, §16) | React + Vite + TypeScript. Interfaz en español. |

**Por qué el OCR va en el PC del cliente:** el OCR de 800 páginas no cabe en la memoria de un servidor gratuito.

**Límites de los planes gratuitos** (verificados en dic. 2026; volver a verificar antes de depender de ellos):
- **Supabase:** 0,5 GB de base de datos por proyecto, 1 GB de archivos, 5 GB de transferencia. **Pausa el proyecto tras 7 días sin consultas**: hace falta un ping programado.
- **Render:** el servicio se apaga tras 15 min sin tráfico y tarda ~1 min en despertar. **El disco es efímero**: nada se guarda en disco local. Su Postgres gratis vence; no usarlo.
- **Cloudflare R2:** 10 GB/mes gratis y sin costo de descarga.
- **Gemini (embeddings):** hay reportes de cuotas inestables en el plan gratis. No depender solo de eso. La búsqueda por palabras funciona sin IA.

## 5. Cómo busca el sistema

**Dentro de la biblioteca (Fase 1):**
1. **Texto completo** en español (`to_tsvector('spanish', …)` + `unaccent`) con ranking.
2. **Búsqueda aproximada** con `pg_trgm`, para el verificador de citas y para tolerar errores de OCR.
3. **Semántica** con embeddings + pgvector (puede quedar para el final de la Fase 1 o para la Fase 2).
4. **Fusión** de resultados (Reciprocal Rank Fusion): aplazada hasta la búsqueda semántica; por ahora, exactas primero y aproximadas después (ver §14).
5. **Expansión de consulta** con sinónimos históricos que define el investigador (ej.: calidad / eficiencia interna / rendimiento escolar).
6. **Resúmenes solo con los fragmentos recuperados**, cada frase con su página. Nunca inventar.

**Fuera, en internet (Fase 2):** búsqueda federada en paralelo, deduplicación por DOI o título normalizado, y etiqueta de acceso (Gratis / Versión gratuita legal / De pago / Solo físico). Fuentes:
- OpenAlex (API key gratis, $1/día)
- CORE (API key gratis, texto completo)
- Banco Mundial Documents & Reports (`search.worldbank.org/api/v3/wds`)
- Repositorios universitarios vía OAI-PMH / LA Referencia
- Tavily para web general (1.000 créditos/mes gratis)
- Unpaywall para versiones gratuitas legales
- Wayback Machine para páginas antiguas

**Google Scholar** (no tiene API oficial):
- Camino 1: importar lo que el investigador exporte (Zotero / BibTeX / RIS).
- Camino 2 (opcional): SerpApi con su plan gratis (250 búsquedas/mes).
- **No** usar scraping con la librería `scholarly`: provoca bloqueos de IP y va contra las condiciones de uso.

## 6. Página impresa vs. página del PDF (requisito crítico)

La cita en la tesis usa la **página impresa del libro**, no la del archivo.
- Ejemplo verificado: en *Respuestas* (Bourdieu y Wacquant, 1995), la **página 40 del PDF es la 44 impresa**. El encabezado de esa página dice "44 RESPUESTAS" y la página 41 termina su encabezado en "45".
- El desfase puede cambiar dentro de un mismo libro: páginas sin número, láminas, prólogos en romanos.
- Guardar siempre: `pdf_page`, `printed_page` (puede ser nulo), `printed_page_confidence` y un ajuste manual por documento.
- Detección sugerida: buscar números en las primeras y últimas líneas de cada página y validar que formen una secuencia consistente entre páginas vecinas.

## 7. Datos de prueba (`fixtures/`, NO versionar: material con derechos de autor)

Nombres reales de los archivos (no renombrar los archivos del cliente):

- `1. C. Bourdieu_respuestas_por_una_antropologia.pdf` (*Respuestas*): 176 páginas, con capa de texto (producida con Ghostscript). Caso de prueba del desfase de página. **Es un PDF reconstruido desde OCR:** la imagen renderizada muestra los mismos errores que el texto ("19", "13 9", "199"), así que sus páginas se verifican por las vecinas, no mirando la imagen (excepción: el encabezado de la PDF 14 es una imagen real). Tiene 10 tramos con desfases distintos (+3 … +20).
- `El_oficio_de_sociologo_Bourdieu_Passeron.pdf` (*El oficio de sociólogo*): 373 páginas, OCR de ABBYY con errores (ej.: "nunliiative" en lugar de "Qualitative", verificado con la imagen de la PDF 60; el título citado dice "Fonctions" en el propio libro impreso). Caso de prueba de la búsqueda aproximada. **Se conserva su OCR de ABBYY; no se rehace.**
- `Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx`: la matriz del cliente.
- `Proyecto de investigación sobre la Calidad Educacion Colombia Nov2026.docx`: proyecto de tesis. **Material de contexto, no caso de prueba**: sirve para entender temas, períodos y posibles sinónimos. No se procesa en el Paso 1; el soporte de .docx queda para después.
- Pendiente: 3 a 5 documentos reales del cliente, incluido el de 800 páginas.

## 8. Fases

**Fase 1 — Núcleo (≈120–160 h).** Orden pensado para atacar primero lo más arriesgado:
1. **Procesador local:** texto por página, OCR si hace falta, página impresa, fragmentos. Probar primero con los dos PDF de `fixtures/`.
2. **Modelo de datos:** documentos, páginas, fragmentos, evidencias, sinónimos. DOC_ID y EVID_ID compatibles con la matriz.
3. **Búsqueda:** texto completo + aproximada (+ semántica si alcanza) y verificador de citas.
4. **Interfaz web:** biblioteca, buscador, fragmento con página, botón "Guardar como evidencia".
5. **Exportar filas** para "09 Registro Evidencias" (y fichas nuevas para "01 Matriz Maestra").
6. **Prueba con el cliente** y ajustes.

**Criterios de aceptación de la Fase 1:**
- Buscar una frase conocida de *Respuestas* devuelve el fragmento con la página impresa correcta.
- Una cita con errores de OCR de *El oficio de sociólogo* se encuentra con el verificador.
- La fila exportada se pega en la hoja 09 sin romper fórmulas, colores ni listas.

**Fase 2 — Búsqueda profunda:** fuentes externas una por una, bandeja con tipo de acceso, sinónimos e idiomas, "dónde está la copia física", alertas.

- **Capa nueva «Prensa y organizaciones»** (requisito del cliente, 27 dic. 2026; registrado, **no implementado**). Es donde las instituciones publican sobre sus programas y procesos de calidad:
  - medios: *Semana*, *El Tiempo*, *Revista Dinero*, *Cambio* y columnas de opinión;
  - fundaciones: Fundación Empresarios por la Educación y Fundación Terpel;
  - redes sociales.
  - **Pendiente de verificar (nada de esto está verificado):**
    - qué medios tienen muro de pago (etiqueta «De pago»);
    - si se puede buscar dentro de cada sitio con el buscador web (Tavily) y con Wayback Machine;
    - qué permiten hoy las redes sociales para el acceso automático (condiciones y costos).

**Fase 3 — Análisis:** sugeridor de códigos con umbrales, registro único de agentes, panel de hipótesis, línea de tiempo (con dos fechas: publicación y período al que se refiere), medidor de saturación, bitácora, Zotero y Drive.

- **Pestaña «Objetivos»**, junto al panel de hipótesis (requisito del cliente, 27 dic. 2026; registrado, **no implementado**):
  - **Origen:** los objetivos salen de la propuesta del cliente (`fixtures/Proyecto de investigación…Nov2026.docx`, sección «Objetivos de la investigación»): uno general y cuatro específicos. Se cargan desde ese archivo **sin escribirlos en el repositorio** (material del cliente).
  - **Relación con las hipótesis:** cada objetivo se relaciona con una o varias (HP-G, HP-01 … HP-05). La relación la define el investigador en la interfaz; el sistema no la deduce.
  - **Postura:** cada evidencia o documento puede marcarse frente a un objetivo como **confirma / matiza / contradice**, el vocabulario de la propia propuesta. La postura la asigna siempre el investigador (P1).
  - **Vista:** por objetivo, cuántas evidencias confirman, matizan o contradicen, con acceso a cada una.
- **Inspiración, no integración:** el cliente organiza sus apuntes con mapas de ideas conectadas («PersonalBrain»). Es una idea para una posible vista de red en la Fase 3 (objetivos, hipótesis, documentos y agentes conectados), **por confirmar con él**. No es una herramienta que haya que integrar.

## 9. Forma de trabajar (obligatoria)

- **Ir con calma.** Hacer solo lo que se pide en cada paso. No adelantar fases ni agregar funciones no pedidas.
- **Antes de cada paso, proponer un plan corto y esperar aprobación.** Lo mismo antes de instalar dependencias o elegir librerías nuevas.
- Si falta información o algo no está claro, **preguntar antes** de crear archivos.
- **Pruebas primero** para la lógica central: detección de página impresa, fragmentación, búsqueda y exportación.
- Al reportar, separar lo **verificado** (probado o comprobado) de lo **no verificado**. No afirmar que algo funciona sin haberlo ejecutado.
- **Licencias:** el software se entrega a un cliente. Preferir licencias permisivas (MIT, BSD, Apache). **No usar PyMuPDF ni Ghostscript** (AGPL; se verifica y documenta en la tarea 0 del Paso 1). Revisar la licencia de toda librería antes de adoptarla.
- **Secretos:** claves en `.env`, nunca en el repositorio. `.gitignore` incluye `.env`, `fixtures/`, `*.pdf`, `*.docx` y `*.xlsx`.
- **Código e identificadores en inglés; interfaz y documentación para el cliente en español** (decisión a confirmar).

## 10. Pendiente de confirmar con el cliente

- Acceso institucional a Scopus, JSTOR o EBSCO por su universidad.
- Formato real de sus documentos y dónde los guarda (PC, Google Drive…).
- Lista de sinónimos históricos.
- Si usa Zotero.
- Corrección de las listas desplegables corridas en la hoja 01.
- Si la línea de tiempo debe usar la fecha de publicación, la del período al que se refiere el documento, o ambas.
- La relación entre sus 4 objetivos específicos y sus 5 hipótesis (para la pestaña «Objetivos» de la Fase 3).
- **Titularidad de las cuentas por confirmar con el cliente** (a nombre de quién quedan y quién paga si se supera lo gratis). Proveedor de almacenamiento: Backblaze B2 salvo que el cliente diga otra cosa, con la cuenta a su nombre y acceso del desarrollador (decisión del 24 dic. 2026). Ver §15, tarea 5, y `docs/guia_b2.md`.

## 11. Material de referencia (fuera del repo)

- Documento de funcionamiento y alcances: https://claude.ai/artifact/5Excq3xSR4AFFdNFLa3yBB
- Maqueta de pantallas (4 pantallas: Buscar fuentes, Mi biblioteca, Guardar evidencia, Panel de hipótesis): https://claude.ai/artifact/Hf79pjtWcghvgPoj7rbhWu
- Guion de exposición: https://claude.ai/artifact/Ez3UmXANJnA8AaiNwbSp3Z

## 12. Decisiones tomadas

Acordadas con el desarrollador el 18 dic. 2026. Si algo aquí contradice una sección anterior, manda esta sección.

**Repositorio**
- Git local, iniciado como primera tarea del Paso 1. Remoto: repositorio privado `https://github.com/JohanDsito/INVESTIGACION.git`.
- Claude hace los commits, **sin** línea `Co-Authored-By` ni ninguna atribución a Claude.
- Entorno virtual en `.venv/` en la raíz del repositorio (Python 3.12).
- `.gitignore` incluye: `.env`, `fixtures/`, `*.pdf`, `*.docx`, `*.xlsx`.
- Carpetas: `procesador/`, `backend/`, `frontend/`, `db/`, `docs/`. El paquete Python del procesador se llama `processor`.

**Archivos de prueba**
- Se usan con sus nombres reales (ver §7). Los archivos del cliente no se renombran.
- El .docx del proyecto de tesis es material de contexto, no caso de prueba. No se procesa en el Paso 1.

**Extracción y OCR**
- PDF con capa de texto: el texto se extrae directamente con `pypdfium2`, sin OCR.
- PDF escaneado: `pypdfium2` (página → imagen) + `pytesseract` (Tesseract). **Sin ocrmypdf y sin Ghostscript.**
- Idiomas de OCR: `spa+eng+fra` por defecto, configurable.
- Tesseract se instala en el PC de desarrollo con `winget install UB-Mannheim.TesseractOCR` (instalado: 5.4.0). La instalación silenciosa solo trae `eng`; los datos de idioma (`tessdata_fast`: spa, eng, fra, osd) viven en `%LOCALAPPDATA%\processor\tessdata`, que el procesador usa por defecto (o `TESSDATA_PREFIX` si está definido). No requiere permisos de administrador.
- Cuando se hace OCR se guardan también las **coordenadas de cada palabra** (`image_to_data` de Tesseract), para poder resaltar más adelante sobre la imagen de la página sin generar un PDF buscable.
- En la Fase 1 el visor no resalta dentro del PDF: basta con el texto del fragmento y su página.
- *El oficio de sociólogo* conserva su OCR de ABBYY (caso de prueba de la búsqueda aproximada).

**Página impresa**
- **Regla "mejor nulo que equivocado"** (regla del proyecto): si la detección duda, `printed_page` queda en nulo y la página o el documento se marca "por verificar". Nunca mostrar un número dudoso como si fuera seguro.
- Los encabezados y pies repetidos (ej.: "44 RESPUESTAS") se usan para detectar la página, pero **se quitan del texto de los fragmentos**.
- Ajuste manual de páginas: por ahora, un archivo de configuración por documento.
- Tabla de referencia de páginas (`procesador/tests/ground_truth/`): la arma Claude; el desarrollador verifica una muestra y anota el método (`imagen` o `vecinas`). Solo las filas `verificada` se usan en las pruebas. Un valor "probable" se anota en `caso` como dato informativo, nunca como respuesta esperada.
- **Niveles de confianza de `printed_page`** (decisión del 18 dic. 2026, por R2):
  - **Alta (`high`):** lectura limpia del número y consistente con las páginas vecinas.
  - **Inferida (`inferred`):** hubo que corregir caracteres ("13 O" → 130, "I 33" → 133, "12 2" → 122) o el número se dedujo solo de las vecinas. Se muestra el número con una marca distinta y, si hubo lectura, el texto leído (`raw`).
  - **Nula (`none`):** ninguna de las anteriores. Además existe `manual`, fijada por el ajuste manual.
  - Unir dígitos separados ("12 2") cuenta como corrección. Un número pegado al título ("72RESPUESTAS") o con punto final ("91.") cuenta como lectura limpia.
- **En PDFs reconstruidos desde OCR, la consistencia de la secuencia entre páginas vecinas pesa más que el número leído en una sola página.** El detector solo acepta un número leído si lo confirma la secuencia; si no, lo infiere de las vecinas o lo deja nulo.
- **Qué cuenta como número de página** (decisión del 27 dic. 2026, Paso 4, tarea 7; caso del informe del MEN, que no tiene números y daba 5 páginas «altas» falsas con los puntos de una lista y los números de fila de una tabla). Un número solo cuenta si cumple las tres condiciones:
  - **franja:** la línea está en el 20 % superior o inferior de la página, nunca en el cuerpo (medido: los números reales terminan como mucho en 0,141 y empiezan como poco en 0,896);
  - **línea de número:** la línea es corta (sin letras aparte del número y con 3 signos más como mucho: «12», «| 28», «91.») o su texto, sin cifras, se repite en **2 o más páginas** («44 RESPUESTAS», «28 | EDICIÓN 146»), con tolerancia a errores de OCR. Con 3 páginas, los títulos de capítulos cortos de *Respuestas* (dos páginas) perdían su número sin ganar seguridad;
  - **confirmación:** al menos **3 páginas** con el mismo desfase, cada una a 2 páginas como mucho de la anterior (una página sin número dentro de la racha no la corta).
- **«Alta» significa «leído limpio en la capa de texto y confirmado por la secuencia»**, no necesariamente visible en la imagen: hay PDF que guardan en la capa de texto un número invisible (*Investigación en educación*, Restrepo, PDF 3 y 77). Documentado en `printed_page.py`, `docs/esquema_json.md` y la guía de uso.

**Fragmentos**
- Unos 1.000 caracteres, cortados por párrafos, con solapamiento; todo configurable.
- Cada fragmento guarda su **página inicial y su página final, tanto impresa como del PDF**, para que una cita que cruza de página se pueda referenciar bien.
- Implementación (tarea 6): los párrafos se deducen de la geometría (sangría, línea corta con punto final, espacio vertical, página vacía). Corte preferente: fin de párrafo > fin de oración > fin de palabra. El solapamiento empieza en un inicio de oración. Cada fragmento guarda `page_spans` (qué parte de cada página cubre), para que la búsqueda pueda dar la página exacta de una coincidencia dentro de un fragmento que cruza de página.
- Limitación conocida: las notas al pie no se separan del cuerpo; PDFium a veces las intercala y un párrafo puede quedar partido alrededor de la nota.
- Limitación conocida (Paso 4, tarea 7, revista *Educación y Cultura* n.º 146): el texto a varias columnas sale en orden de lectura, pero **las cajas sueltas (títulos, recuadros, fichas de autor) se mezclan** con el texto de al lado, a veces en medio de una palabra, y en algunos títulos PDFium pierde los espacios («ESTRATEGIASPEDAGÓGICAS»). Afecta a las frases exactas y al verificador en esos puntos; la guía de uso aconseja buscar sin comillas o con la aproximada.

**Extracción carácter por carácter y páginas ilegibles** (decisión del 27 dic. 2026, Paso 4, tarea 7; caso Restrepo, PDF 3: dos comillas con código Windows-1252 U+0093/U+0094 que PDFium cuenta pero deja fuera de su texto, y la comprobación rechazaba el libro entero)
- El texto de la página se arma carácter por carácter (`FPDFText_GetUnicode`), así que siempre está alineado con los índices de los caracteres. Los códigos 0x80–0x9F se cambian por su carácter de Windows-1252 (0x93 → “); los que no tienen carácter (0x81, 0x8D, 0x8F, 0x90, 0x9D) se dejan igual. El guion de corte, 0x02 carácter a carácter, se escribe U+FFFE, como en el texto de PDFium (la limpieza lo usa).
- **La comprobación de seguridad no se debilitó, se endureció:** antes comparaba longitudes; ahora el texto de PDFium debe ser idéntico al armado, y la única diferencia admitida es un carácter 0x80–0x9F que PDFium dejó fuera. Verificado: en las 1.054 páginas que ya pasaban (cinco documentos), el texto y las posiciones son idénticos a los de antes.
- **Una página que falla no rechaza el documento:** se rehace con OCR; si no se puede (sin Tesseract), queda **fallida**: sin texto, página impresa nula y por verificar, y no se guarda en la caché, para reintentarla. El resto se procesa igual y `procesar` lista las páginas rehechas y las fallidas. JSON 1.1 (`extraction_error`, `text_source = none`, `text_layer.status = unreadable`), procesador 0.2.0, migración 0016.

**Entregable del Paso 1**
- Un archivo JSON local por documento. La subida a la base de datos y a R2 queda para los Pasos 2 y 3.
- El esquema del JSON se documenta en `docs/` para mapearlo luego al modelo de datos. En las pruebas se valida **a mano**, sin la librería `jsonschema`.
- Barra de progreso y posibilidad de reanudar un procesamiento interrumpido (pensado para el documento de 800 páginas).

**Licencias**
- No usar PyMuPDF ni Ghostscript (ambos AGPL-3.0, verificado el 18 dic. 2026). Detalle y fuentes en `docs/licencias.md`.

## 13. Paso 2 — Modelo de datos (plan aprobado el 20 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Dónde vive cada cosa**
- Migraciones SQL en `db/migrations/`, numeradas (`0001_…sql`), solo hacia adelante. Una migración aplicada no se modifica nunca.
- Las herramientas de base de datos son parte del **backend**: paquete Python `api` en `backend/` (estructura `src`), con el comando `python -m api.db <subcomando>` (`migrar`, `cargar-json`, `sincronizar-ids`, `cargar-codigos`, `uso`). Pruebas en `backend/tests/`.
- **Controlador: psycopg 3** (LGPL-3.0, se usa sin modificar; se documenta en `docs/licencias.md`). Va **solo en el backend**. El procesador **nunca** se conecta directo a la base de datos: sube por la API (Paso 3). Una prueba comprueba que `processor` no importa ni declara psycopg.
- Lectura de la matriz: `openpyxl` (MIT) en modo `read_only=True`, solo desde `fixtures/` o la ruta que se indique. Nunca se escribe en el Excel.
- Cadena de conexión en `.env` (`DATABASE_URL`), nunca en el repositorio ni en la salida de los comandos.

**Qué va a la base y qué a archivos**
- **Supabase:** metadatos del documento, `pages` (texto limpio, página impresa con su confianza), `chunks` (texto, páginas, `page_spans`), evidencias, códigos teóricos, hipótesis, sinónimos y contadores de ID.
- **Cloudflare R2** (Paso 3): `docs/<sha256>/original.pdf` y `docs/<sha256>/procesado.json.gz` (JSON completo, con `lines` y cajas de palabras del OCR). Los archivos se nombran por `sha256`, no por DOC_ID.

**Tablas** (nombres en inglés; valores de listas en español, idénticos a la matriz)
- `documents`: `doc_id` único (`DOC-` + 3 o más dígitos), `sha256` único (el mismo PDF no entra dos veces), `source_file`, `page_count`, versiones de esquema y procesador, `processing_config`, `manual_rules` y `printed_page_summary` (jsonb), `r2_pdf_key`, `r2_json_key`, fechas.
  - Metadatos como columnas: `title`, `authors`, `year_period`, `source_type`, `institution` (organismo / institución / revista), `corpus_category` y `referenced_period` (opcional: período al que se refiere el documento).
  - El resto de columnas de la hoja 01 va en `matrix_extra` (jsonb) hasta el Paso 5.
- `pages`: clave (`document_id`, `pdf_page`); `text_source`, `text_layer_status`, `printed_page`, `printed_value`, `printed_style`, `printed_confidence` (`high`, `inferred`, `manual`, `none`), `printed_needs_review`, `printed_raw`, `clean_text`.
- `chunks`: (`document_id`, `chunk_index`) único; `text`, `overlap_prev`, páginas del PDF inicial y final (con referencia a `pages`), páginas impresas inicial y final con su confianza, `page_spans` (jsonb). Índice GIN de texto completo sobre `es_tsvector(text)` (expresión, sin columna `tsvector` guardada) e índice GIN de trigramas. El identificador legible (`DOC-064-00001`) no se guarda: se arma con `doc_id` + índice.
- `theory_codes`: una fila por código de la hoja 02 (código, categoría, definición operacional, evidencia mínima, codificar cuando, no codificar cuando, error/prohibición, estatus permitidos, hoja principal, fundamento teórico). **Los códigos son material del cliente: no se escriben en el repositorio.** Se cargan con `cargar-codigos`, que lee la hoja 02 desde `fixtures/`. Las pruebas usan códigos inventados.
- `epistemic_risks`: los 16 valores de "Riesgo epistemológico" de la hoja 12. **Material del cliente: no se escriben en el repositorio.** Se cargan con `cargar-codigos` desde `fixtures/`, junto con los códigos teóricos.
- `hypotheses`: `code` (clave) y `label` opcional. La migración solo crea los códigos HP-G y HP-01 … HP-05 (ya listados en §3), sin textos de la hoja 03.
- `evidences`: una fila = una fila de la hoja 09, salvo "Documento" (fórmula, no se guarda).
  - `evid_id` único (`EVID-` + 3 o más dígitos); `document_id` obligatorio (borrar un documento con evidencias queda bloqueado); `contrast_doc_id` solo con control de formato.
  - `theory_code` apunta a `theory_codes` y **puede quedar vacío**; `epistemic_risk` apunta a `epistemic_risks`; `hypothesis` apunta a `hypotheses`.
  - Estatuto, fuente primaria, verificación (5 valores, incluido "Requiere fuente primaria") y fuerza (con guion largo U+2014) con CHECK de los valores exactos de la hoja 12.
  - Trazabilidad (R2): `chunk_id` opcional (queda vacío si se reprocesa el documento, sin borrar la evidencia) y copia de las páginas del PDF e impresas, con su confianza, en el momento de guardar. `exported_at` para el Paso 5.
- `synonym_groups` y `synonym_terms`: término único por grupo sin distinguir tildes ni mayúsculas; `period` y `note` opcionales.
- `id_counters` + función `next_id(kind)`.

**DOC_ID y EVID_ID**
- **Los asigna el sistema.** `next_id('DOC')` devuelve el siguiente número dentro de la misma transacción: sin huecos si falla, sin repetidos con dos usuarios a la vez, sin reutilizar nunca un número (aunque se borre el registro). A partir de 1000 no se rellena con ceros (`DOC-1000`).
- Los contadores arrancan en DOC = 63 y EVID = 0. Un ID insertado a mano mayor que el contador sube el contador.
- **`sincronizar-ids`** lee la matriz en modo solo lectura (DOC_ID de la hoja 01, EVID_ID de la hoja 09) y sube cada contador al número más alto encontrado. Nunca lo baja.

**Evidencias descartadas** (decisión del 20 dic. 2026, opción A)
- Las evidencias **no se borran**: se descartan con `discard_evidence(EVID_ID, motivo)` (motivo obligatorio) y se restauran con `restore_evidence(EVID_ID, nota opcional)`. Un `UPDATE` o `DELETE` directo se rechaza.
- Estado actual en `evidences.discarded_at` y `discard_reason`. Cada descarte y cada restauración queda en `evidence_events` (acción, motivo o nota, fecha), que no se edita ni se borra: es el registro de decisiones para la bitácora reflexiva.
- "Quién lo hizo" no se guarda todavía: no hay usuarios ni inicio de sesión. Se agrega cuando exista ese dato.
- El EVID_ID de una descartada sigue ocupado. Un EVID_ID escrito a mano que coincida con uno descartado se rechaza con un mensaje en español (fecha y motivo del descarte); uno en uso, también. El EVID_ID no se cambia.
- Por defecto (búsquedas, paneles, exportaciones nuevas) se usa la vista `evidences_active`, sin descartadas; la tabla `evidences` con filtro por `discarded_at` muestra todo.
- `evidences.exported_at` guarda la última exportación. La vista `evidences_export_warnings` lista las descartadas que ya se habían exportado, con el aviso "EVID-005 fue descartada: actualiza esa fila en tu matriz". **Pendiente para el Paso 5:** decidir si el aviso se repite en cada exportación o se da por leído.

**Espacio y aviso del 80 %**
- Dimensionado para **15.000 páginas** (estimación no verificada: unos 63 documentos de unas 200 páginas más el de 800).
- Se **mide** el costo real por página (tablas + índices) cargando los dos libros en una base de prueba, y se proyecta a 15.000 páginas contra el límite de 0,5 GB (500.000.000 bytes).
  - **Resultado (20 dic. 2026):** unos 11,8 kB por página de costo marginal, más un costo fijo de unos 6 MB de los índices GIN en la primera carga (su lista pendiente) y 9,3 MB de la base vacía. **15.000 páginas ≈ 192 MB (38 %)**; con un 50 % más por página, ≈ 280 MB (56 %). En Supabase la base vacía ocupa 11,1 MB y 12,1 MB con las migraciones (tarea 9): con esa base, **≈ 195 MB (39 %)**. Método y salvedades en `docs/modelo_datos.md` §8; la prueba `test_storage_projection_db.py` repite la medición y falla si la proyección pasa del 80 %.
- **Aviso al 80 %** (400.000.000 bytes): la función SQL `admin.storage_usage()` devuelve bytes usados, límite, porcentaje y si hay aviso. `uso` lo muestra; `cargar-json` avisa después de cada carga. El límite y el umbral se guardan en la base y se pueden cambiar.
- Palancas si no cabe: trigramas sobre `pages` en vez de `chunks`; no guardar `clean_text`; menos solapamiento. pgvector no cabe sin medidas extra (`halfvec`, menos dimensiones o fuera de Supabase).

**Búsqueda de texto completo en español: estrategia C** (decisión del 20 dic. 2026)

El algoritmo de raíces de PostgreSQL (Snowball, español) solo reconoce los sufijos **con tilde** ("-ación", "-logía", "-ución"). Por eso ninguna configuración única sirve:

| Estrategia | Aciertos (prueba inicial, 17 pares) | Por qué no basta sola |
|---|---|---|
| A. Quitar tildes → raíz (`spanish_unaccent`) | 9 de 17 | "objetivación" → `objetivacion` pero "objetivaciones" → `objetiv`: separa singular y plural de "-ción". |
| B. Raíz con tildes (`pg_catalog.spanish`) | 9 de 17 | Quien escribe "educacion" sin tilde obtiene `educacion`, pero el texto "educación" queda como `educ`. |
| **C. Doble forma + ajuste de consulta** | **16 de 17** | — (elegida) |

- `es_tsvector(texto)` = forma A `||` forma B, con `regconfig` explícito (no depende de `default_text_search_config` ni del `search_path`). Es la expresión que se indexa. **Cualquier cambio en `es_tsvector`, en `spanish_unaccent` o en sus diccionarios obliga a reconstruir los índices (REINDEX).**
- `es_tsquery(consulta)`: palabras en AND; cada palabra busca en OR sus formas A y B, la forma B de "-ión" si termina en "-ion", y el **ajuste de plurales** (aprobado el 20 dic. 2026): si termina en consonante (l, n, r, d, j, z), también su plural en "-es" ("-z" → "-ces"); si termina en consonante + "-es", también la forma sin "-es" ("-ces" → "-z"). Solo cambia la consulta, no el índice. Sin comillas ni exclusiones: eso es del Paso 3.
- **Prueba permanente:** `backend/tests/data/busqueda_pares.csv` (74 pares con vocabulario de la tesis; "-ción", "-sión", "-ía", "-logía", "-ístico/-ística", "-ático/-ico", "política", "régimen", plurales, pares de riesgo del ajuste y palabras distintas). Pytest muestra el recuento de A, B y C. Resultado actual: **A 47, B 39, C 65 de 65**, sin falsas coincidencias en los 9 pares que no deben coincidir. Las filas `fallo_conocido` se informan sin fallar (hoy no hay ninguna). Si una terminación falla de forma sistemática, se propone el ajuste antes de agregarlo.
- **Plurales en "-es" de singulares terminados en consonante** ("escolar"/"escolares", "régimen"/"regímenes", "examen"/"exámenes", "mujer"/"mujeres", "luz"/"luces"): Snowball toma "-ar", "-er" y "-en" del singular como terminaciones verbales y en el plural solo quita "-es". Fue el fallo sistemático de la primera versión (47 de 58); lo resuelve el ajuste de plurales de `es_tsquery`. Además lo cubren la búsqueda aproximada por trigramas ("escolar" frente a "escolares" tiene similitud ≥ 0,7) y la lista de sinónimos.
- **Prueba obligatoria del Paso 3:** la doble forma no debe inflar la relevancia. Una palabra indexada con dos raíces no puede contar doble en el orden de los resultados.
- **Locale:** con `LC_CTYPE` "C", PostgreSQL trata todo carácter no ASCII como letra y la búsqueda en español se rompe ("«la", "educaciÓn"). La migración 0001 se detiene si la base tiene ese problema. El clúster de prueba usa un `LC_CTYPE` UTF-8 (`en-US` en Windows). **Supabase (verificado en la tarea 9): `LC_CTYPE` `en_US.UTF-8` (proveedor ICU), PostgreSQL 17.12;** la comprobación de 0001 pasó.

**Seguridad:** RLS activo en todas las tablas, sin políticas: solo el backend, con su credencial, lee y escribe.
- En Supabase, `anon` y `authenticated` reciben por defecto todos los permisos sobre lo que se crea en `public`, y PUBLIC puede ejecutar cualquier función (expuesta como RPC). La migración 0006 se los quita (también los permisos por defecto de `public` para ese rol) y quita EXECUTE a PUBLIC en las funciones de `public`.
- **Regla para migraciones futuras:** toda tabla nueva en `public` activa RLS y toda función nueva en `public` hace `REVOKE EXECUTE … FROM PUBLIC`. Las funciones de administración van en el esquema `admin`, que la API de Supabase no expone. `test_storage_security_db.py` lo comprueba imitando los permisos por defecto de Supabase.

**Pruebas:** pytest contra un clúster PostgreSQL 17 desechable (`initdb` en una carpeta temporal, otro puerto, se borra al final). No tocan el servicio PostgreSQL instalado ni Supabase. Si faltan los programas de PostgreSQL, se omiten con aviso.

**Supabase:** el proyecto ya existe. La última tarea aplica las migraciones allí, carga los códigos y sincroniza los ID, con `DATABASE_URL` en `.env`, **previa confirmación del desarrollador**. Los libros de prueba no se cargan en Supabase.
- **Excepción (28 dic. 2026, decisión del desarrollador):** *El oficio de sociólogo* sí se cargó en la base real, porque el documento es del investigador y lo quiere en su biblioteca (el mismo archivo que `fixtures/`, mismo SHA-256). Procesador 0.4.1, subido con `processor subir` y un token temporal de `usernormal`, revocado enseguida (`token_created`, `document_uploaded` y `token_revoked` en el registro). Quedó como **DOC-064** (no estaba en la hoja 01): 373 páginas (263 altas, 100 inferidas, 10 nulas), 1.197 fragmentos, PDF y JSON en B2; la base pasó a 22,2 MB (4,4 %). Comprobado en Render con sesión: «vigilancia epistemológica» 53 resultados y «ruptura» 89, en 320–345 ms; el verificador encuentra el título «Some Functions of Qualitative Analysis…» en las pp. 53, 67 y 97 («coincide») y la p. 59 («revisar», 93 %); el enlace del PDF responde 200. El documento no tiene título en la base (la ficha se toma de la matriz, Paso 5): la biblioteca muestra el nombre del archivo. *Respuestas* y los demás documentos de prueba siguen sin cargarse.

**Tareas**
0. ~~Correcciones: informe del Paso 1 (22 filas verificadas, revisión asistida); `.github/modernize/` al `.gitignore`; §3 de este archivo.~~ Hecha.
1. ~~Paquete `api`, clúster de prueba y comando `migrar` con `schema_migrations` (esquema `admin`, fuera de `public`) y control de huella.~~ Hecha.
2. ~~`0001_extensions.sql`: esquema `extensions`, `unaccent`, `pg_trgm`, configuración `spanish_unaccent`, funciones `f_unaccent`, `es_tsvector` y `es_tsquery` (con ajuste de plurales), comprobación del locale; tabla de pares.~~ Hecha.
3. ~~`0002_documents_pages_chunks.sql` + `cargar-json`.~~ Hecha. Hasta la tarea 4, `cargar-json` exige el DOC_ID (en el JSON o con `--doc-id`); `--reemplazar` sustituye páginas y fragmentos y conserva id, DOC_ID y metadatos.
4. ~~`0003_ids.sql` + `sincronizar-ids`.~~ Hecha. `cargar-json` sin DOC_ID asigna el siguiente libre y avisa de usar `--doc-id` si el documento ya está en la matriz. Un DOC_ID escrito a mano se acepta aunque sea menor que el contador (los DOC-001 … DOC-063 de la matriz); `next_id()` nunca repite un número.
5. ~~`0004_codes_evidences.sql` (`theory_codes`, `epistemic_risks`, `hypotheses`, `evidences`, `evidence_events`) + `cargar-codigos` (hoja 02 y lista de riesgos de la hoja 12, buscada por su encabezado `RiesgoEpistemologico`).~~ Hecha. Una prueba con la matriz real comprueba que las listas fijas de la migración son exactamente las de la hoja 12.
6. ~~`0005_synonyms.sql`.~~ Hecha. `f_norm_term` (sin tildes, minúsculas, espacios simples) define cuándo dos términos o dos nombres de grupo son el mismo. Un término puede estar en varios grupos. Las tablas nacen vacías: la lista real está pendiente con el cliente (§10).
7. ~~`0006_storage_security.sql`: `storage_usage()`, límite y umbral, RLS; comando `uso`.~~ Hecha. `admin.storage_settings` (una fila: 500.000.000 bytes y 0,80), `admin.storage_usage()` (mide `pg_database_size`, lo mismo que cuenta Supabase) y `admin.table_sizes()` (datos con TOAST + índices por tabla). `uso` muestra el total y todas las tablas; `cargar-json` muestra el espacio y avisa tras cada carga.
8. ~~Medición real del tamaño y `docs/modelo_datos.md` (tablas, correspondencia con la matriz, reglas de ID, tamaño y proyección).~~ Hecha. La medición simula una biblioteca que crece (los dos libros y dos rondas de copias) para separar el costo fijo de los índices GIN del costo por página.
9. ~~Aplicar en Supabase (con confirmación), verificar su `LC_CTYPE` y medir el tamaño base del proyecto.~~ Hecha el 20 dic. 2026.
   - Conexión por el **Session pooler** (`…pooler.supabase.com:5432`), con usuario `postgres` (no superusuario). `DATABASE_URL` en `.env` con el formato `CLAVE=valor`.
   - Las 6 migraciones se aplicaron sin errores; repetir no cambia nada. `cargar-codigos`: 31 códigos y 16 riesgos. `sincronizar-ids`: DOC 63, EVID 0 (sin cambios). Los libros de prueba no se cargaron.
   - Seguridad comprobada en Supabase: RLS en las 11 tablas, sin políticas; `anon` y `authenticated` sin permisos sobre tablas ni funciones (`anon` recibe «permiso denegado»).
   - `service_role` (la clave secreta de Supabase, con BYPASSRLS) conserva por defecto TRUNCATE, REFERENCES, TRIGGER y MAINTAIN sobre las tablas, pero no SELECT, INSERT, UPDATE ni DELETE ni EXECUTE. El backend no la usa: se conecta como `postgres`.
   - Espacio: 11,1 MB antes de las migraciones y 12,1 MB después (2,4 % de 0,5 GB).

**Criterios de aceptación del Paso 2**
1. Las migraciones se aplican desde cero en PostgreSQL 17 sin errores; repetirlas no cambia nada; una migración modificada se detecta.
2. Los dos libros se cargan completos (176/373 páginas, 769/1.198 fragmentos); conteos y página impresa coinciden con el JSON (PDF 40 de *Respuestas* → 44, alta).
3. La base rechaza datos inválidos: valores fuera de las listas, páginas inexistentes, DOC_ID mal formado, código teórico o riesgo inexistente, el mismo PDF dos veces.
4. DOC_ID y EVID_ID: sigue DOC-064; sin repetidos con uso simultáneo, sin huecos por fallos, sin reutilizar; `sincronizar-ids` sube el contador al máximo de la matriz y nunca lo baja.
5. Cada columna de la hoja 09 tiene su campo, salvo "Documento".
6. Búsqueda básica sin tildes y con variantes de palabra (`es_tsvector`/`es_tsquery`, tabla de pares sin fallos inesperados); el índice de trigramas existe y responde.
7. Tamaño medido con los dos libros y proyección a 15.000 páginas por debajo del 80 % de 0,5 GB; el aviso del 80 % se dispara en una prueba con límite reducido.
8. RLS activo en todas las tablas; `processor` no depende de psycopg.

## 14. Paso 3 — Búsqueda y verificador de citas (plan aprobado el 20 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance**
- Solo el **motor de búsqueda y el verificador de citas**, probados en local (clúster de prueba con los dos libros). Nada se publica.
- **Fuera de este paso, cada uno con su propio plan:**
  - **Paso API** (antes de la interfaz): FastAPI, inicio de sesión, subida del procesador por la API, Cloudflare R2 y publicación en Render. **Exige autenticación desde el principio**: la API expone textos con derechos de autor.
  - **Paso de búsqueda semántica** ("buscar por idea"): aplazada, **no descartada**, porque se le prometió al cliente. Debe medir el espacio real y el costo de cargar el modelo de consulta en el plan gratis de Render. Estimación del desarrollador (no verificada): con 4,4 fragmentos por página, unos 66.000 fragmentos a 15.000 páginas; con 384 dimensiones en `halfvec`, unos 50 MB más el índice.
  - **Resúmenes** solo con los fragmentos recuperados: fuera (necesitan un modelo de IA).
- Sin dependencias nuevas. Si `difflib` resulta lento, se propone `rapidfuzz` (MIT) antes de instalarla.

**Dónde vive**: paquete `api.search` en el backend; migración `0007_search.sql` (orden y resaltado; sin EXECUTE para PUBLIC, regla de §13); comandos `buscar` y `verificar` de `python -m api.db` para probar a mano (con los libros, solo en una base local: los libros no van a Supabase).

**Sintaxis de consulta** (aprobada): palabras sueltas en AND; `"frase exacta"` entre comillas; `-palabra` excluye. Sin operador "O" (los sinónimos cubren ese caso). En una frase, las palabras vacías ("de", "la") cuentan como hueco de una posición.

**Decisiones técnicas**
1. **Relevancia sin inflar** (prueba obligatoria): dos textos con las mismas apariciones quedan empatados aunque en uno coincidan las dos raíces de una palabra y en el otro solo una. La prueba se escribe primero; si `ts_rank`/`ts_rank_cd` inflan, se usa un orden propio en SQL: cada palabra de la consulta cuenta una vez por posición, con saturación y normalización por longitud.
2. **Página exacta**: el texto del fragmento no guarda posiciones propias; `page_spans` apunta al `clean_text` de cada página. Se busca la coincidencia dentro de cada tramo de página; una frase que cruza de página da las dos ("pp. 44–45"). La confianza se muestra siempre: una página `inferred` o `none` nunca aparece como segura.
3. **Resaltado propio** con las dos formas (`ts_headline` solo acepta una configuración), calculado solo para los resultados que se muestran.
4. **Solapamiento**: si dos fragmentos seguidos del mismo documento salen solo por el tramo compartido, se muestra el mejor.
5. **Aproximada, después de las exactas** (decisión del 23 dic. 2026; reemplaza la fusión RRF prevista): trigramas (`word_similarity` con el índice existente). Primero van **todas** las coincidencias por palabras, en su orden (`es_rank` + desempate); después, solo si quedan puestos, las que salen únicamente por trigramas, ordenadas por parecido. Cada resultado dice de dónde salió ("coincidencia exacta" / "aproximada"). **Por qué no RRF:** los trigramas premian el texto literal y, fusionados, sacaban del top 20 las coincidencias por familia ("sociólogo": de 6 a 0; "económico": de 10 a 0), contra la decisión 8 de que la palabra escrita solo desempata. RRF queda para cuando llegue la búsqueda semántica.
6. **Sinónimos**: **activos por defecto**, mostrando qué se añadió ("también se buscó: eficiencia interna") y con opción de desactivarlos. Un término de varias palabras se busca como frase. **Excepciones:** siempre desactivados en el verificador de citas; el menos excluye **solo la palabra escrita**, no sus sinónimos.
7. **Verificador de citas**: candidatos por trigramas; alineación con **`difflib.SequenceMatcher(autojunk=False)`** sobre el texto de las páginas; resultado con documento, páginas, pasaje real y parecido (0–100 %). Las citas más largas que un fragmento se parten en trozos. Veredictos iniciales: ≥ 95 % "coincide"; 75–95 % "coincide en parte: revisar"; < 75 % "no encontrada: no verificada" (R2). **Los umbrales se calibran también con citas bien escritas contra pasajes con errores de OCR**, para que un pasaje correcto no salga "no encontrada" por culpa del OCR.
8. **Coincidencias por familia** (decisión del 20 dic. 2026, opción 1: se dejan y se documentan): "educativa" encuentra "educación", "sociólogo" "sociología", "económico" "economía", "pedagógica" "pedagogía". **Lo hace el español estándar (B, búsqueda por raíz), no la estrategia C**: B junta las cuatro (4 de 4) y A ninguna (verificado). Los cuatro pares están en `busqueda_pares.csv` con `esperado = familia` ("coinciden por familia (esperado)"): no cuentan como aciertos ni como fallos; una prueba aparte avisa si un cambio los altera. **Desempate:** a igual relevancia va primero el fragmento que contiene la palabra tal como se escribió (sin distinguir mayúsculas ni tildes): "educativa" antes que "educación". No se excluyen ni se penalizan las coincidencias por familia. Mensaje para el cliente (en `docs/busqueda.md`): "buscar educativa también encuentra educación; usa la búsqueda aproximada o revisa el resaltado si necesitas la palabra exacta".
9. **Rendimiento**: `es_tsvector` no se guarda (decisión de espacio del Paso 2), así que se recalcula al ordenar. Se mide el tiempo de respuesta con unas 15.000 páginas simuladas (copias de los libros) en local; si es lento, se proponen palancas (p. ej. columna `tsvector` guardada, con su costo medido) antes de cambiar nada. **Resultado (tarea 7, 23 dic. 2026):** el desarrollador eligió no guardar columnas (ver tarea 7) y subir el umbral de trigramas del verificador a 0,8.

**Tareas**
0. Plan en este archivo (§14).
1. ~~Prueba de relevancia + orden sin inflar (`0007_search.sql`).~~ Hecha. Verificado que `ts_rank` y `ts_rank_cd` inflan ("sociologia" puntúa el doble que "sociología" con `ts_rank_cd`). `es_rank(texto, raíces, palabra_de_cada_raíz)` cuenta cada palabra una vez por posición (A y B calculadas por separado), estilo BM25 sin idf (k1 1,2; b 0,75; `avg_len` 70, media medida en los libros). Las raíces se calculan una vez por consulta con `es_query_words`: analizarlas en cada fila multiplicaba el tiempo por seis. Costo medido: ~0,24 ms por fragmento candidato (76 ms para los 319 de "campo"), frente a 0,19 ms de `ts_rank_cd`; a 15.000 páginas una palabra muy común podría tardar ~2 s: se mide en la tarea 7.
2. ~~Intérprete de consultas (palabras, frases, exclusiones) + pares de prueba de frases.~~ Hecha. `api.search.query.parse_query` (comillas rectas, curvas y latinas; comillas sin cerrar → frase con aviso; `-"frase"` también excluye) y `api.search.compile` (`compile_query`, `match_condition`, avisos en español). Migración `0008_phrases.sql`: `es_phrase_words` y `es_phrase_count`, que unen A y B por posición; el operador `<->` falla si una palabra coincide solo por A y la otra solo por B ("economia pedagogica" / "la economía, pedagogía"). Prueba permanente `busqueda_frases.csv` (38 casos, deben pasar todos).
3. ~~Búsqueda por palabras completa: orden, filtro por documento, página exacta, confianza, resaltado, solapamiento.~~ Hecha. `api.search.engine.search(conn, texto, doc_ids=…, limit=…)`. Página exacta: el texto sin espacios del fragmento es el de sus tramos de página (verificado en los 1.967 fragmentos de los dos libros), así que una posición se traduce a página contando caracteres. Etiquetas en `api.search.pages` ("p. 44", "pp. 44–45" solo si todas son seguras y seguidas, "p. 45 (inferida; se leyó «4 5»)", "sin página impresa (PDF 40)", "· por verificar"). El resaltado marca todas las apariciones de las palabras buscadas (también fuera de la frase). Medido con los dos libros: el desempate actúa (p. ej. 62 veces en los 567 resultados de "sociólogo"); 20 resultados en 27–233 ms en local.
4. ~~Trigramas, probados con los errores de OCR de *El oficio*.~~ Hecha. `search(…, approximate=True, threshold=0.6)`: exactas primero; aproximadas (umbral de `word_similarity` 0,6, fijado solo para esa consulta) con las mismas exclusiones y filtro por documento, `similarity` (0–1) en vez de `score`, y resaltado de las palabras parecidas a las buscadas, enteras o en parte (`similarity` o `word_similarity` ≥ 0,5: "cultral" por "cultural"; "campocientífico", pegada por el OCR, o "subcampo" por "campo"), del que salen las páginas de la coincidencia. Si las exactas llenan los puestos, la aproximada no se hace y su recuento queda "no calculado" (`None`): contarla duplicaba el tiempo con palabras comunes ("sociólogo", 217 → 488 ms). Medido con los dos libros: "Some Fonctions of Qualitative Analysis in Social Research" encuentra el pasaje con "nunliiative" (PDF 60, p. 59) en 34 ms; consultas con aproximadas, 30–350 ms. **Limitación:** una sola palabra muy dañada no se encuentra ("Qualitative" frente a "nunliiative", parecido 0,33): hay que escribir varias palabras de la cita.
5. ~~Expansión con sinónimos.~~ Hecha. `api.search.synonyms.find_synonyms` reconoce los términos de la lista con `f_norm_term` (sin tildes ni mayúsculas) y también en plural: cada palabra escrita coincide sin su "-s" o "-es" final ("calidades" → "calidad", "instituciones" → "institución"), **sin raíces** ("educativa" no activa "educación"; decisión del 23 dic. 2026); la coincidencia exacta antes que la de plural, y solo cuentan los términos que tienen algún sinónimo. Gana la coincidencia más larga ("calidad de la educación" antes que "calidad"); una frase entre comillas se expande solo si toda ella es un término; un término en varios grupos recibe los sinónimos de todos. Cada término con sinónimos es una cláusula (lo escrito OR sinónimo 1 OR …); lo escrito conserva su sentido (sin comillas, sus palabras en cualquier orden) y los sinónimos de varias palabras se buscan como frase. `search(…, synonyms=True)`; `result.notes` da "«calidad»: también se buscó «eficiencia interna», …". **Orden** (migración `0009_synonym_rank.sql`, `es_rank_groups`): por cláusula, la mejor alternativa con la media de sus palabras, por el número de palabras con contenido de lo escrito; sin sinónimos da lo mismo que `es_rank` (probado). Así un sinónimo de dos palabras no puntúa el doble ni suma dos alternativas; el desempate sigue contando solo las palabras escritas. **Los sinónimos pesan menos que lo escrito** (decisión del 23 dic. 2026; migración `0010_synonym_weight.sql`, que añade a `es_rank_groups` un factor por alternativa): factor configurable `synonym_weight`, **0,7** por defecto (`SYNONYM_WEIGHT` en `api.search.compile`). Con textos de longitud parecida, lo escrito queda por encima aunque el sinónimo aparezca tres veces; un sinónimo solo pasa delante si es claramente más relevante (p. ej., un pasaje corto centrado en "escuela" frente a una sola mención de "sistema escolar" en un pasaje largo); ambos casos tienen prueba. Con los libros, "sistema escolar" conserva con sinónimos los mismos tres primeros resultados que sin ellos (con factor 1 los ocupaban fragmentos con "escuela"). La búsqueda aproximada usa solo lo escrito. Medido con los libros y grupos inventados (20 resultados, sin aproximada): "campo" 179 → 276 ms, "sistema escolar" 37 → 155 ms, `"sistema de enseñanza"` 16 → 138 ms; sin términos de la lista, sin cambio ("capital cultural" 29 → 30 ms). Las alternativas que son frase obligan a recalcular el vector del fragmento; se vuelve a medir en la tarea 7.
6. ~~Verificador de citas + calibración de umbrales (incluidas citas bien escritas contra pasajes con OCR dañado).~~ Hecha. `api.search.verify.verify(conn, cita, doc_ids=…)` → veredicto, parecido (0–100 %), todas las apariciones de 75 % o más (documento, páginas con su confianza y pasaje real) y, si no hay ninguna, el pasaje más parecido como pista. **Nunca usa sinónimos.**
   - Se compara sin mayúsculas, tildes (también ligaduras), puntuación ni guiones de corte de línea. Citas de más de 400 caracteres: por trozos, media ponderada por documento.
   - Candidatos de dos fuentes con índice: trigramas con `word_similarity` ≥ 0,8 (era 0,6; subido en la tarea 7) y palabras de la cita por el índice de texto completo (gana el fragmento que reúne más, pesadas por rareza). Con un umbral de trigramas de 0,4 el índice no filtraba (1.933 de 1.967 fragmentos) y cada cita tardaba ~0,7 s con solo dos libros.
   - Alineación: una votación de grupos de 4 letras y de palabras enteras propone dónde está el pasaje en el texto de las páginas del candidato ± 1, y `difflib.SequenceMatcher(autojunk=False)` compara solo esas ventanas y ajusta los bordes. Comparar letra a letra contra páginas enteras costaba ~0,2 s por ventana. Las ventanas no se unen: en una de 10 páginas las palabras comunes tapaban el pasaje.
   - **Calibración** (`test_verify_books_db.py`; citas tomadas del JSON con semillas fijas):

     | Caso | Parecido |
     |---|---|
     | Copiadas de *Respuestas* y del OCR de *El oficio* (80) | ≥ 99,6 %, página correcta |
     | Bien escritas frente a OCR simulado al 2 / 5 / 10 / 15 / 20 % (30 cada uno) | mínimo 96,4 / 93,7 / 90,3 / 85,2 / 82,6 %; todas encontradas en su página |
     | Caso real: "Some Functions of Qualitative Analysis in Social Research" | pasaje con "nunliiative" (PDF 60, p. 59) al 93,0 %, además de sus otras tres apariciones (pp. 53, 67, 97) |
     | Inventadas (12) | ≤ 53,3 % |
     | Palabras desordenadas (20) | ≤ 50,9 % |
     | Media cita de cada libro (15) | 61–78 %: nunca "coincide" |

     **Umbrales confirmados: ≥ 95 % "coincide", 75–95 % "coincide en parte: revisar", < 75 % "no encontrada: no verificada".** Hay más de 29 puntos entre la peor cita real dañada (82,6 %) y la mejor inventada (53,3 %). Una cita bien escrita frente a OCR dañado sale casi siempre "revisar", no "coincide": es lo esperado (R2), porque hay que mirar la imagen de la página. La prueba exige que hasta el 20 % de daño ningún pasaje salga "no encontrada".
   - Tiempo con los dos libros: ~200–390 ms por cita (se mide a 15.000 páginas en la tarea 7).
7. ~~Medición del tiempo de respuesta con unas 15.000 páginas simuladas.~~ Hecha. Prueba opcional `test_search_timing_db.py` (solo con `pytest --medir-tiempos`; ~2 min): los dos libros y 26 copias de cada uno más una de *Respuestas* = 14.999 páginas, 53.878 fragmentos, 189 MB (carga en ~52 s), tras `VACUUM ANALYZE`; falla si una mediana pasa de 3 s. Medido en local (20 resultados, mediana de 3):
   - **Búsqueda:** casi todo entre 15 y 740 ms (dos palabras 138 ms, frase 246 ms, exclusión 265 ms, términos con sinónimos 568–703 ms, título con aproximadas 73 ms, sin resultados 15 ms). **Palabras muy comunes del corpus: 1,1–2,0 s** ("campo" 1.098 ms y 2.054 ms con sinónimos; "sociólogo", 16.766 fragmentos, 1.949 ms). Causa medida: de los ~2 s de "sociólogo", 149 ms son el filtro por índice y el resto, analizar de nuevo el texto de los candidatos para ordenarlos.
   - **Palanca medida y descartada por ahora** (decisión del desarrollador, 23 dic. 2026): guardar las formas A y B analizadas en columnas reduce el orden a la mitad ("sociólogo" 1.984 → 892 ms; "campo" 1.273 → 610 ms) pero cuesta **95 MB a 15.000 páginas** (proyección de ~195 MB, 39 %, a ~290 MB, 58 %) y quita sitio a la búsqueda semántica. Se vuelve a medir en Render y Supabase en el Paso API.
     - **Con documentos reales del cliente, se vuelve a evaluar guardar las formas A y B analizadas** (unos 95 MB a 15.000 páginas, el orden a la mitad): con los cinco documentos de prueba del tema (Paso 4, tarea 7), las palabras centrales de la tesis superan el umbral de 1.000 fragmentos a 15.000 páginas (estimación) y salen sin ordenar.
   - **Verificador:** con el umbral de trigramas en 0,6 el índice ya no filtraba (mediana 1,6 s, máximo 5,6 s por cita). Subido a **0,8** (decisión del desarrollador): copiadas 343–437 ms, inventadas ~160 ms, título con OCR dañado 181 ms; la calibración da exactamente los mismos números con 0,8 (los pasajes dañados los aporta la búsqueda por palabras).
   - **Salvedades:** las copias repiten el vocabulario (un corpus real tendrá más palabras distintas). En producción cada búsqueda hace 11–16 consultas a la base y el verificador unas 7: con Render y Supabase en regiones distintas, la latencia de red se multiplica por ese número. **Para el Paso API:** poner los dos servicios en la misma región y medir de nuevo allí (CPU compartida del plan gratis).
8. ~~Comandos `buscar` y `verificar`, `docs/busqueda.md` y README.~~ Hecha.
   - `buscar CONSULTA`: opciones `--doc` (repetible), `--limite` (1–200), `--sin-sinonimos`, `--sin-aproximada` y `--completo`. Muestra los avisos, las notas de sinónimos, los recuentos (exactas y aproximadas, o "sin calcular") y, por resultado: identificador del fragmento, página con su etiqueta de confianza, origen con relevancia o parecido, y un extracto con las palabras resaltadas entre `**`.
   - `verificar CITA` o `--archivo` (UTF-8), con `--doc`: veredicto y parecido, y cada aparición de 75 % o más con **su propio veredicto** (aunque la cita salga "coincide", una aparición del 93 % sale "revisar"; R2). Si no hay ninguna, lo más parecido solo como pista.
   - El formato vive en `api.db.search_output` (funciones puras, con pruebas unitarias).
   - Errores en español: DOC_ID no cargado, consulta solo con exclusiones, cita vacía y archivo inexistente o que no está en UTF-8 (estos dos, antes de conectar). Si la base no tiene las migraciones de búsqueda, piden `migrar`.
   - **PowerShell 5.1** parte los argumentos que llevan comillas dobles dentro (`'"capital cultural" -habitus'` llega como `capital` y `cultural -habitus`; verificado). Las frases se escriben con comillas latinas o curvas, que llegan intactas; las citas largas, con `--archivo`.
   - Con los libros, desde la línea de comandos: una frase de la PDF 40 da "p. 44" y el título bien escrito encuentra "nunliiative" en la p. 59.

**Aplicado en Supabase (23 dic. 2026, con confirmación del desarrollador):** migraciones 0007–0010 sin errores, por el Session pooler; repetir `migrar` no cambia nada. Las funciones nuevas (`es_rank`, `es_query_words`, `es_phrase_words`, `es_phrase_count` y `es_rank_groups`, solo con la firma de 0010) no se pueden ejecutar como `anon` ni como `authenticated` ni como PUBLIC (`anon` recibe «permiso denegado»); ninguna de las 19 funciones de `public` queda expuesta. Siguen las 11 tablas con RLS y sin políticas. Espacio: 12,1 MB (2,4 %), igual que antes. `buscar` y `verificar` responden allí sin errores (sin resultados: los libros no se cargan en Supabase).

**Criterios de aceptación del Paso 3**
1. Una frase conocida de *Respuestas* devuelve su fragmento con la página impresa correcta (PDF 40 → 44, alta). Las frases se toman del JSON al ejecutar: el repositorio no guarda texto de los libros.
2. Una cita bien escrita de *El oficio* ("Qualitative…") encuentra el pasaje con OCR dañado ("nunliiative…") y su página.
3. La doble raíz no infla el orden (prueba obligatoria).
4. Frases, exclusiones y sinónimos funcionan (con las excepciones del punto 6); la tabla de pares sigue en 65 de 65.
5. En un fragmento que cruza de página, la coincidencia da la página exacta.
6. Nunca se muestra como segura una página dudosa.
7. Una cita inventada sale "no encontrada".
8. Tiempo de respuesta a 15.000 páginas medido y documentado.

## 15. Paso API — API, inicio de sesión, R2 y publicación (plan aprobado el 23 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance:** API con FastAPI, inicio de sesión desde el principio (la API expone textos con derechos de autor), subida desde el procesador, Cloudflare R2 y publicación en Render. **Fuera:** las rutas de evidencias (guardar, descartar, restaurar) van en el Paso 4, junto con el botón "Guardar como evidencia"; la interfaz web; la búsqueda semántica.

**Riesgo principal:** Render gratis da 512 MB y **0,1 CPU**. El verificador usa mucha CPU (`difflib`): 200–400 ms en local podrían ser segundos allí. Por eso se publica y se mide en la tarea 4, antes de R2 y de la subida.

**Diseño**
- Aplicación FastAPI dentro del paquete `api` del backend. Rutas en inglés, mensajes en español. Pool pequeño de conexiones (`psycopg-pool`) por el Session pooler.
- Rutas:
  - `GET /health`: sin sesión y sin datos; solo comprueba la base.
  - `POST /auth/login`, `POST /auth/logout` y `GET /auth/me`.
  - `GET /search`, con los mismos parámetros que `buscar`.
  - `POST /verify`.
  - `GET /documents` y `GET /documents/{doc_id}`.
  - `GET /documents/{doc_id}/pdf`: enlace firmado de R2 que vence en 5 minutos o menos. El bucket es privado.
  - Las rutas de la subida.
- **Inicio de sesión propio** (decisión del 23 dic. 2026, opción a): usuarios en la base, contraseñas con argon2id y token de sesión opaco enviado en cada petición (`Authorization: Bearer`). En la base solo se guarda el hash del token. Las sesiones vencen y cerrar sesión las invalida. Los intentos fallidos se limitan.
  - El procesador usa su propio token, revocable.
  - Todas las tablas de autenticación van en el esquema `admin`, que la API de Supabase no expone.
  - Comandos: `crear-usuario` (pide la contraseña sin mostrarla), `crear-token-procesador` y `revocar`.
  - Recuperar una contraseña: con un comando del desarrollador.
- **Cuentas:** dos, separadas y con los mismos permisos: el investigador y el desarrollador (mantenimiento). Cada una tiene su propia contraseña.
- **Registro de acciones** (decisión del 23 dic. 2026): la base guarda quién hizo cada acción y cuándo: inicio de sesión (también los fallidos, con el nombre intentado), cierre de sesión, subida y reemplazo de documentos, y creación y revocación de tokens. El registro no se edita ni se borra. En el Paso 4 se suman guardar, descartar y restaurar evidencias (`evidence_events` recibe entonces quién lo hizo).
- **Subida:** comando `processor subir salida\libro.json --pdf libro.pdf`.
  1. La API comprueba por `sha256` que el PDF no esté ya cargado y devuelve enlaces firmados de R2.
  2. El procesador sube **directo a R2** el PDF y el JSON completo comprimido (`docs/<sha256>/original.pdf` y `docs/<sha256>/procesado.json.gz`), sin pasar por la memoria de Render.
  3. Envía a la API solo las páginas y los fragmentos, sin `lines` ni cajas de palabras.
  4. La API comprueba que los archivos estén en R2, carga la base y avisa del espacio.
  - Repetir la subida no duplica nada.
  - El procesador sube con `urllib` (biblioteca estándar): **sin dependencias nuevas** y nunca con psycopg.
- **Seguridad:**
  - Toda ruta salvo `/health` exige sesión; una prueba recorre todas las rutas y exige 401 sin ella.
  - CORS queda cerrado hasta que exista la interfaz.
  - Los registros no guardan texto de los documentos.
  - Los secretos van en variables de entorno de Render; en el repositorio solo un `.env.example` sin valores.
  - Regla de §13: toda tabla nueva en `public` activa RLS y toda función nueva en `public` hace REVOKE EXECUTE … FROM PUBLIC.
- **Anti-pausa de Supabase** (decisión del 23 dic. 2026): GitHub Actions llama a `/health` **cada 2–3 días**, no cada semana, porque la pausa llega a los 7 días. Esa llamada despierta Render y consulta la base. Si la llamada falla, el flujo termina en error y GitHub lo muestra.
- **Almacenamiento:** la cuenta y el bucket los crean el desarrollador o el cliente con la guía de Claude (`docs/guia_b2.md`). **Si al crearlos el proveedor pide un medio de pago, se detiene el trabajo y se avisa al desarrollador: esa decisión es suya.**
- **Medición en Render** (decisión del 23 dic. 2026, opción a con condición):
  - Se mide en un **segundo proyecto de Supabase**, solo para medir. Se llena con un libro en español de dominio público, procesado y copiado hasta unas 15.000 páginas, y se borra al terminar. La base del cliente no se toca.
  - Antes, el desarrollador confirma cuántos proyectos activos tiene (el plan gratis permite dos por cuenta).
  - Si no hay espacio: opción b. Se mide en la base real con un documento pequeño de dominio público y las 15.000 páginas solo en local.
- **Dependencias nuevas** (solo backend; licencias en la tarea 0):
  - FastAPI y uvicorn.
  - argon2-cffi, para cifrar las contraseñas.
  - boto3, para firmar los enlaces de R2.
  - psycopg-pool.
  - httpx, solo en las pruebas.
- **Pruebas:**
  - La API se prueba con el cliente de pruebas de FastAPI contra el clúster desechable.
  - R2 se sustituye por un almacén en memoria; la prueba real con R2 es aparte y manual.

**Tareas**
0. ~~Verificar límites actuales y licencias; plan en este archivo y `docs/licencias.md`.~~ Hecha (23 dic. 2026, páginas oficiales).
   - **Render** (`render.com/docs/free`, `render.com/docs/compute-plans`):
     - Free: 0,1 CPU y 512 MB. 750 horas gratis por espacio de trabajo y mes: un servicio siempre encendido usa ~744, y el que se apaga no consume. Si se acaban, Render suspende los servicios gratis hasta el mes siguiente.
     - Se apaga tras 15 min sin tráfico y despierta en ~1 min. Disco efímero, sin SSH; puede reiniciarse en cualquier momento.
     - **Tráfico iniciado por el servicio:** Render puede suspender un servicio gratis que genere un volumen de tráfico "inusualmente alto" hacia afuera, incluidos una base externa y un almacenamiento externo. No da cifra. Es otra razón para que los PDF y JSON vayan directo del PC a R2 y nunca pasen por Render.
     - La página no dice si el plan gratis puede elegir región: se comprueba al crear el servicio (tarea 4).
   - **Supabase** (`compute-and-disk`, `connection-management`, `connecting-to-postgres`, `pricing`, `billing-faq`):
     - Nano (gratis): 60 conexiones directas, 200 clientes del pooler y un pool de 15 por rol. "Los recursos del plan gratis pueden cambiar."
     - La conexión directa es solo IPv6 en el plan gratis; el pooler en modo sesión (puerto 5432) es IPv4 y es el recomendado para un backend persistente. Se sigue con él. El pool de la API será pequeño (máximo 4), para dejar sitio a los comandos.
     - **Dos proyectos gratis activos por organización**, contando los de todos sus propietarios y administradores; los pausados no cuentan.
     - Pausa tras 1 semana de inactividad. Las páginas no dicen qué cuenta como actividad: por eso la llamada anti-pausa hace una consulta real a la base.
   - **GitHub Actions** (`events-that-trigger-workflows`, `about-billing-for-github-actions`, `notifications-for-workflow-runs`):
     - El cron va en UTC, corre solo en la rama por defecto y como mínimo cada 5 min.
     - **Puede retrasarse o descartarse con carga alta** (sobre todo en punto): se programa fuera de la hora en punto.
     - Cron previsto: `23 9 */2 * *`, a las 9:23 UTC los días impares, nunca más de 2 días entre llamadas. Si se pierde una, quedan 4 días hasta la pausa.
     - La desactivación automática tras 60 días sin actividad solo se documenta para repositorios **públicos**.
     - En privados, GitHub Free incluye 12 USD de cómputo al mes (unos 2.000 min de Linux, cálculo propio). Cada llamada usa 1–2 min, porque espera a que Render despierte.
     - Los avisos de los flujos programados van al usuario que creó el flujo. La página no dice si el aviso por fallo está activo por defecto: el desarrollador lo revisa en su configuración de notificaciones de GitHub (Actions → avisar de los fallos).
   - **Licencias:** árbol completo revisado (28 paquetes), todos MIT, BSD, Apache, PSF o MIT-0, salvo dos:
     - psycopg-pool (LGPL-3.0), con la misma nota que psycopg;
     - certifi (MPL-2.0), que solo entra por httpx, es decir, solo en las pruebas.
     - Detalle en `docs/licencias.md`.
1. ~~Esqueleto de la API: configuración, pool, `/health`, errores en español.~~ Hecha.
   - Paquete `api.web`: `create_app(settings)` y `api.web.main:app` para uvicorn; `python -m api.web [--puerto N]` la arranca solo en 127.0.0.1.
   - Dependencias instaladas: FastAPI 0.168.4, uvicorn 0.58.0 y psycopg-pool 3.3.4, más httpx 0.29.0 solo para las pruebas. argon2-cffi se instala en la tarea 2 y boto3 en la 5, cuando haya código que las use.
   - Configuración del entorno o del `.env` (`.env.example` en la raíz, sin valores): `DATABASE_URL`, `API_POOL_MAX` (1–10, 4 por defecto) y `API_DOCS`. La lectura de la cadena de conexión (`connection_params`, `describe`) pasó a `api.db.config` y la comparten la API y los comandos.
   - Pool: se abre sin esperar a la base, así que la API arranca aunque la base no responda. `statement_timeout` de 30 s por conexión; se comprueba cada conexión antes de usarla y cada petición va en su propia transacción.
   - `GET /health` hace `SELECT 1`: 200 o 503.
   - Errores siempre como `{"error": "…"}` en español: 404, 405, 422 (dice qué campo falla sin repetir lo enviado), 503 si la base no responde y 500 genérico.
   - El registro de un 500 guarda la ruta, el tipo de error y la traza, **sin el mensaje** (podría llevar texto de un documento).
   - `/docs`, `/redoc` y `/openapi.json` apagados salvo con `API_DOCS=1`. `Cache-Control: no-store` en todas las respuestas. Sin dirección de base, el arranque termina con un mensaje en español y sin traza.
   - Probado contra Supabase desde este PC: `/health` 200.
   - Aviso pendiente: Starlette 1.11 anuncia que su cliente de pruebas dejará httpx por `httpx2`. Solo afecta a las pruebas; si llega a romperlas, se revisa la licencia de `httpx2` antes de cambiar.
2. ~~Inicio de sesión y registro de acciones: migración `0011` (esquema `admin`), comandos de usuarios y tokens, rutas `/auth`.~~ Hecha.
   - **Valores aprobados (23 dic. 2026):**
     - sesión web: 12 h sin uso y 30 días como máximo;
     - bloqueo: 5 fallos en 15 min bloquean 15 min, por nombre de usuario (exista o no) y sin revelar si la cuenta existe;
     - token del procesador: sin vencimiento hasta revocarlo y asociado a su cuenta;
     - contraseñas: 12 caracteres como mínimo.
   - **Migración `0011_auth.sql`** (esquema `admin`, con RLS y sin permisos para `anon` ni `authenticated`):
     - `users`, `sessions` (solo el SHA-256 del token), `login_locks` y `audit_log`;
     - `audit_log` no se modifica, ni se borra, ni se vacía (triggers);
     - guarda quién (`user_id` y el nombre usado), qué, cuándo y desde dónde (`api` o `command`);
     - acciones: inicio de sesión (también los fallidos y los bloqueados), cierre de sesión, cuenta creada, contraseña cambiada, token creado o revocado, y documento subido o reemplazado (estas dos se usan en la tarea 6).
   - **Lógica en `api.auth`**, sin FastAPI:
     - contraseñas con argon2-cffi 25.1.0: argon2id con los parámetros por defecto (64 MiB, 3 pasadas), 40 ms en local;
     - un usuario inexistente se compara contra un hash de relleno, para que tarde lo mismo;
     - el hash se recalcula al entrar si cambian los parámetros;
     - el bloqueo se serializa con `SELECT … FOR UPDATE` sobre `login_locks`.
   - **Rutas:** `POST /auth/login` (401 o 429 con `Retry-After`; el intento fallido se confirma antes de responder), `POST /auth/logout` (204) y `GET /auth/me`.
     - Dependencias: `require_web` y `require_any` (esta acepta también el token del procesador). El token del procesador responde 403 fuera de la subida.
     - Las claves del JSON pasaron al inglés, como las rutas (`/health` → `{"status": "ok", "database": "ok"}`; 422 → `fields`/`field`/`problem`). Los mensajes siguen en español.
   - **Comandos:** `crear-usuario`, `cambiar-contrasena` (recuperación: cierra las sesiones web y quita el bloqueo), `usuarios`, `crear-token-procesador` (el token se muestra una sola vez), `tokens`, `revocar NÚMERO | --usuario U` y `registro`. La contraseña se pide dos veces sin mostrarla, o con `--contrasena-stdin`; nunca como argumento.
   - **Pruebas:**
     - todas las rutas del esquema de la API (`app.openapi()`) responden 401 sin sesión;
     - ninguna ruta se oculta del esquema;
     - contraseñas y tokens no llegan al registro;
     - `anon` y `authenticated` no alcanzan el esquema `admin` (base que imita los permisos de Supabase).
     - Con FastAPI 0.168, `app.routes` guarda los routers incluidos en una estructura privada: por eso el recorrido usa el esquema público.
3. ~~Rutas de búsqueda, verificador y documentos.~~ Hecha.
   - **Rutas** (`api.web.library`; todas con `require_web`, de modo que el token del procesador recibe 403):
     - `GET /search` (`q`, `doc` repetible, `limit` 1–200, `synonyms`, `approximate`);
     - `POST /verify` (`quote` hasta 20.000 caracteres, `doc_ids`);
     - `GET /documents` y `GET /documents/{doc_id}` (ficha, número de fragmentos y páginas impresas por verificar; sin texto).
   - **Páginas:** cada una lleva `confidence`, `needs_review`, `raw`, `is_sure` (solo verdadero si es segura) y su etiqueta (`label`). En el verificador, cada aparición lleva su propio `verdict`.
   - **Errores** en español: un DOC_ID no cargado o una consulta solo con exclusiones dan 400; un documento inexistente, 404.
   - **Código compartido:** la comprobación de DOC_ID (`check_doc_ids`) y la ficha pasan a `api.library`, que usan la API y los comandos.
   - **Registro de acceso propio** (`api.web.access`): método, ruta **sin la consulta**, código y milisegundos.
     - Las búsquedas van en la URL y pueden ser frases copiadas de un libro: no se registran.
     - `python -m api.web` apaga el registro de acceso de uvicorn; en Render se hará igual (`--no-access-log`, tarea 4).
   - **Con los libros** (criterio 4): para cinco consultas (frase de la PDF 40, «capital cultural», exclusión, título con OCR dañado, «sociólogo»), la API devuelve los mismos fragmentos, en el mismo orden y con las mismas páginas, totales y origen que `search()`. El verificador da lo mismo que `verify()`: la frase da «p. 44» segura, y «Qualitative» encuentra la p. 59 como «revisar».
4. Publicar en Render (región Virginia, la de Supabase `us-east-1`) y medir allí búsqueda y verificador, con confirmación. Si es lento, se proponen soluciones antes de seguir. **Hecha.**
   - **API conectada a la base real (23 dic. 2026):** el desarrollador cambió `DATABASE_URL` en Render, activó el *Health Check Path* `/health` y creó las dos cuentas. Comprobado desde fuera: `/health` 200; un inicio de sesión con un nombre inexistente da 401 y queda en `admin.audit_log` de la base real (prueba de que la API usa esa base); `/search` sin sesión da 401. El proyecto de medición de Supabase lo borra el desarrollador.
   - **0011 aplicada en la base real (23 dic. 2026, con permiso del desarrollador):** repetir `migrar` no cambia nada; las 4 tablas nuevas de `admin` con RLS y sin políticas; `anon` y `authenticated` sin USAGE en `admin`; siguen las 11 tablas de `public` con RLS y ninguna función de `public` ejecutable por `anon`; 12 MB; 0 usuarios (las cuentas las crea el desarrollador con `crear-usuario`).
   - Servicio `investigacion-y1n1` en Render (plan gratis, Virginia), con `--no-access-log`. Medición en un **segundo proyecto de Supabase** con 21 copias de *Don Quijote* (dominio público): 14.889 páginas, 66.969 fragmentos, **228,8 MB** (4,5 fragmentos por página frente a 3,6 de los libros: el tamaño depende de la densidad del texto). Tablas y método en `docs/api.md`.
   - **Antes:** palabras muy comunes 5,9–10,3 s en el servidor; aproximada 4,3 s; el cuello de botella es la CPU de Supabase al analizar de nuevo cada candidato, no Render. Verificador 0,7–1,5 s; inicio de sesión 1,4 s.
   - **Decisiones (23 dic. 2026):** palabras muy comunes, opción B (descartadas A, 115 MB y seguía lenta, y C, presupuesto); aproximada, opción D con lo de la E; argon2id se deja.
   - **B:** recuento previo solo por índice (`tsquery` con sinónimos; 3–52 ms). Si pasa de `RANK_LIMIT` (**1.000**, medido: 0,8–1,8 ms por candidato en la base; `API_RANK_LIMIT`, 0 = ordenar siempre), se muestra una muestra **sin ordenar por relevancia** (por documento y página), con `ranked: false` y un aviso que sugiere añadir una palabra (ejemplo sin comillas, que lo harían frase: «p. ej.: calidad Banco Mundial») o elegir un documento. Con frases el recuento es un máximo («hasta N»). Probado con «calidad», «educación» y «educativa».
   - **D + E:** la aproximada se corta a los 2 s (`API_APPROXIMATE_TIMEOUT_MS`, 0 = sin corte; `statement_timeout` local en un punto de guardado), con `approximate_status: "cut"` y un aviso; `approximate_full=true` (`--aproximada-completa`) la hace sin corte y exige documentos.
   - **Después:** palabras muy comunes 173–189 ms en el servidor; aproximada cortada a 2,06 s (0 resultados; en un documento, completa, 0,4 s). «caballero» con sinónimos en un documento (891, ordenada): 2,3 s. Salvedad: el costo por candidato va de 0,4 a 2,5 ms, así que el umbral por número deja sin ordenar consultas que ya eran rápidas («Dulcinea -Toboso», 2.814: 1,07 s antes).
5. Almacenamiento: enlaces firmados y descarga del PDF. **Opción c (decisión del 24 dic. 2026):** el código sirve para cualquier almacenamiento compatible con S3 (R2, Backblaze B2…).
   - **Proveedor (decisión del 24 dic. 2026): Backblaze B2**, salvo que el cliente diga otra cosa. La cuenta se crearía a nombre del cliente, con acceso del desarrollador.
   - **Pendiente: titularidad de las cuentas por confirmar con el cliente** (a nombre de quién quedan las cuentas y quién paga si se supera lo gratis).
   - Guía paso a paso en `docs/guia_b2.md`: cuenta sin tarjeta, región **US East** (Reston, Virginia; no se puede cambiar después), bucket privado, clave limitada al bucket y al prefijo `docs/`, topes y avisos por correo al 75 % y al 100 %.
     - Los topes de B2 son diarios y en dólares. **La clase D no admite tope**: solo la generan las notificaciones de eventos, que el sistema no usa.
     - **Panel real (26 dic. 2026), cuenta sin tarjeta:** topes en **0,00 USD**, con cupos gratis diarios: 10 GB, **1 GB de descarga al día**, 2.500 de clase B y 2.500 de clase C al día. Se dejan en 0 (no se puede cobrar nada). La idea anterior de subirlos a 0,01 USD queda descartada. El límite que más se nota es la descarga (unos 100 PDF de 10 MB al día).
     - Con B2, `STORAGE_REGION` es obligatoria (el código del endpoint, p. ej. `us-east-005`).
   - **Cuenta creada (26 dic. 2026):** bucket `investigacion-docs`, privado, `us-east-005`, Object Lock desactivado, cifrado activado; clave limitada al bucket y a `docs/`. Los avisos van al correo del desarrollador (dato para la titularidad). El ciclo de vida seguía en «Keep all versions»: se recomienda «Keep only the last version».
   - **Prueba real hecha (26 dic. 2026):** API en local, base desechable y bucket real; documento de dominio público (*Don Quijote*, hecho con pypdfium2 y procesado), sin gastar DOC-064 de la base real. Prueba manual `test_storage_real_db.py` (solo con `pytest --almacenamiento-real`, ~5 min; borra lo que sube). Resultados:
     - subida directa al bucket, base cargada; repetir no duplica; el JSON del bucket es idéntico al del procesador;
     - el enlace abre el PDF con `Content-Type: application/pdf` y su nombre con tilde (`filename*`);
     - sin firma 401, firma alterada 403;
     - subida con otro `Content-Type` o sin él: 403; con el firmado: 200;
     - el enlace vale a los ~290 s y da 401 («Request has expired») a los ~305 s;
     - la clave no puede listar fuera de `docs/`; todo funcionó con los topes en 0 USD.
   - **Render configurado (26 dic. 2026):** el desarrollador puso las variables `STORAGE_*`. Con un token temporal del procesador para `usernormal` (creado y revocado enseguida, con permiso del desarrollador; quedan `token_created` y `token_revoked` en el registro), `POST /uploads` con un `sha256` inventado devolvió 200 y los dos enlaces firmados hacia `s3.us-east-005.backblazeb2.com/investigacion-docs/docs/…`. No se subió nada; la base real sigue con 0 documentos. La API arranca con boto3 y `/health` responde 200.
   - Motivo: Cloudflare pide un medio de pago para activar R2, también en el plan gratis, y el uso no tiene tope (comprobado el 23 dic. 2026; detalle en `docs/api.md`).
   - `api.storage`, con dos versiones: `S3Store` (boto3, firma v4; dirección, región, bucket y claves configurables) y `MemoryStore` (en memoria, con firma y vencimiento simulados) para las pruebas.
   - Configuración: `STORAGE_ENDPOINT`, `STORAGE_REGION` (`auto` por defecto), `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY_ID` y `STORAGE_SECRET_ACCESS_KEY`, del entorno o del `.env`. Sin ninguna, la API arranca y la ruta del PDF responde 503. Con solo algunas, el arranque falla con un mensaje en español.
   - boto3 se carga solo si el almacenamiento está configurado (medido: ~22 MB y 0,7 s la primera vez).
   - `GET /documents/{doc_id}/pdf` (solo sesión web): JSON con un enlace firmado que vence en **300 s**, que abre el PDF en el navegador con su nombre. Responde 404 si el documento no existe o no tiene PDF, y 503 sin almacenamiento. El enlace y la firma no se registran.
   - **Registro de acciones** (decisión del 24 dic. 2026): quién pidió cada enlace de PDF, cuándo y de qué documento, sin el enlace ni la firma. Migración `0012` (acción `pdf_link`).
   - Fuera, hasta que haya proveedor: crear el bucket y la prueba real.
   - **Código hecho (24 dic. 2026); falta la prueba real con el proveedor.** boto3 1.45.8 instalado (licencia revisada en la tarea 0). Pruebas: firma sin red (vence en 300 s, apunta al bucket y la clave, el secreto no aparece en el enlace, la subida firma el `Content-Type`), `MemoryStore` (firma, vencimiento, enlace alterado o de otro método), configuración (todas o ninguna, el secreto fuera de `repr` y de los mensajes) y la ruta (401, 403 con el token del procesador, 404, 503, 200; registro `pdf_link` sin enlace ni firma; el enlace tampoco llega al registro de acceso).
   - Condiciones de R2 y B2 (oficial frente a foros) en `docs/api.md`. Resumen: R2 pide tarjeta y solo tiene avisos de gasto informativos de toda la cuenta, sin topes; B2 dice no pedir tarjeta y permite topes por categoría con avisos al 75 % y al 100 %.
   - **0012 aplicada en la base real (24 dic. 2026, con confirmación del desarrollador).**
     - **No solo agrega:** borra y vuelve a crear la regla CHECK `audit_log_action_check` de `admin.audit_log`, con la misma lista más `pdf_link`. No toca filas ni otras tablas.
     - Antes de aplicarla se comprobó contra la base que la lista nueva era la actual más `pdf_link`: mismo orden, sin duplicados.
     - Después, en solo lectura: la última migración es la 0012; la regla tiene las 11 acciones y está validada; las 3 filas de `audit_log` siguen; RLS activo; `anon` sin USAGE en `admin`; repetir `migrar` no cambia nada.
     - `/health` responde 200.
   - **Topes de B2:** si se alcanza uno, B2 bloquea esa operación hasta el día siguiente (00:00 GMT). Las páginas oficiales no lo describen: es regla de operación, por confirmar la primera vez que pase. **Si una descarga o subida falla sin explicación, lo primero que se revisa son los topes** (`docs/api.md`).
6. Subida: rutas de la API y `processor subir`, también con el almacén en memoria. La prueba real con un documento de dominio público espera al proveedor.
   - `POST /uploads` (sesión web o token del procesador): si el PDF (`sha256`) ya está cargado y no se pide reemplazar, responde «ya cargado» sin tocar nada; si no, da los enlaces firmados de subida del PDF y del JSON completo comprimido.
   - El procesador sube los dos archivos directo al almacenamiento y llama a `POST /uploads/{sha256}/complete` con las páginas y los fragmentos (sin `lines` ni cajas de palabras del OCR). La API comprueba que los dos archivos estén y midan lo declarado, carga la base, guarda las claves de los archivos, registra la subida o el reemplazo y avisa del espacio.
   - `processor subir salida\libro.json --pdf libro.pdf [--reemplazar] [--doc-id DOC-NNN] [--api URL]`: comprueba que el PDF sea el del JSON (`sha256`) antes de conectar. Token en `PROCESSOR_TOKEN` o pedido sin mostrarlo, nunca como argumento. Solo HTTPS, salvo `localhost`. Con `urllib`, sin dependencias nuevas. Repetirlo no duplica nada.
   - **Código hecho (24 dic. 2026); falta la prueba real con el proveedor.** Pruebas de las rutas con `MemoryStore` (subida con el token del procesador y con sesión web, repetir sin duplicar, reemplazar conservando el DOC_ID, archivos ausentes o incompletos → 409 sin cargar nada, JSON de otro PDF o inválido → 400, 503 sin almacenamiento, aviso de espacio) y **de extremo a extremo**: la API real con uvicorn y el almacén en memoria servido por HTTP; `processor subir` sube, el PDF se descarga por el enlace firmado, repetir no duplica y un token revocado no sube. Una prueba vigila que el procesador no importe boto3, clientes HTTP de terceros ni el código del backend.
7. ~~Anti-pausa (GitHub Actions cada 2–3 días), `docs/api.md`, README y comprobación final con la base real.~~ Hecha (24 dic. 2026).
   - **Flujo** `.github/workflows/anti-pausa.yml`:
     - cron `23 9 */2 * *`, más ejecución manual con un campo `url` para probar un fallo;
     - solo permiso de lectura; la dirección manual llega por variable de entorno, sin interpolarse en el comando.
   - **Script** `.github/scripts/anti_pausa.py` (solo biblioteca estándar):
     - solo acepta un 200 con `{"status": "ok", "database": "ok"}`;
     - hasta 6 intentos de 90 s como máximo, con 20 s entre ellos, mientras Render despierta;
     - si ninguno sale bien, termina con código 1 y una anotación `::error`.
     - Pruebas en `backend/tests/unit/test_anti_pausa.py`.
   - **Comprobado en GitHub:**
     - la ejecución normal salió en verde en 17 s (Render respondió al primer intento);
     - con una ruta inexistente, los 6 intentos dieron 404 y la ejecución quedó en rojo, con el mensaje de error en el resumen.
     - El aviso por correo depende de la configuración de notificaciones del desarrollador.
   - **Comprobación final con la base real:**
     - solo lectura: 12,4 MB (2,5 %);
     - migraciones aplicadas hasta la 0011 (la 0012 se aplicó después, con confirmación);
     - `/health` responde 200 a través del flujo.
   - `docs/api.md` recoge el despliegue en Render (ajustes del servicio), la anti-pausa, los tiempos y el almacenamiento; el README enlaza todo.
   - **Paso API cerrado (26 dic. 2026):** la prueba real del almacenamiento (criterios 5 y 6) se hizo con el bucket real, y Render quedó configurado con B2 (ver tarea 5). Siguen pendientes con el cliente la titularidad de las cuentas (§10) y el ciclo de vida del bucket («Keep only the last version»).

**Criterios de aceptación del Paso API**
1. Sin sesión válida, toda ruta salvo `/health` responde 401.
2. Las contraseñas se guardan con argon2id; los intentos fallidos se limitan; cerrar sesión invalida el token; las sesiones vencen.
3. Hay dos cuentas separadas, y el registro de acciones dice quién inició sesión y quién subió cada documento.
4. La búsqueda y el verificador dan por la API lo mismo que las funciones (en local: PDF 40 → "p. 44").
5. Una subida deja el PDF y el JSON en R2, con nombre por `sha256`, y las páginas y fragmentos en la base. Repetirla no duplica nada.
6. El PDF solo se descarga con sesión, mediante un enlace que vence en 5 minutos o menos.
7. La API está publicada en Render, con los tiempos medidos allí y documentados. La llamada anti-pausa corre cada 2–3 días y falla de forma visible.
8. No hay secretos en el repositorio ni en los registros.

## 16. Paso 4 — Interfaz web y evidencias (plan aprobado el 26 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance** (interfaz para el investigador, en español):
1. **Inicio de sesión.** Si la sesión vence, se vuelve a esta pantalla.
2. **Mi biblioteca:** lista de documentos (ficha, páginas impresas por verificar) y **Abrir PDF** (enlace firmado de 5 min).
3. **Buscar en mi biblioteca:** frases, exclusiones, sinónimos (desactivables), aproximada y filtro por documento.
   - Cada resultado: página con su confianza (una inferida o dudosa nunca se ve como segura), resaltado y origen (exacta o aproximada).
   - Avisos «sin ordenar por relevancia» y «aproximada cortada», con el botón para lanzarla completa en un documento.
   - Botones **Guardar como evidencia** y **Abrir PDF en esa página**.
4. **Verificar cita:** veredicto y cada aparición con su propio veredicto y su página; desde una aparición también se guarda la evidencia.
5. **Guardar evidencia:** formulario con **todas las columnas de la hoja 09**, salvo «Documento» (fórmula).
   - EVID_ID, DOC_ID, fecha, página y localizador se llenan solos.
   - Estatuto, código teórico, hipótesis, fuerza, riesgo y verificación los elige el investigador, de las listas de la matriz.
6. **Mis evidencias:** activas por defecto, con opción de ver las descartadas; descartar (motivo obligatorio), restaurar, editar e historial de decisiones.

**Fuera:** buscar fuentes en internet (Fase 2), panel de hipótesis y sugeridor de códigos con umbrales (Fase 3), resumen con IA, «Copiar filas para Excel» (Paso 5), subir documentos desde la web (lo hace el procesador).

**Decisiones (26 dic. 2026)**
- **Hosting: la interfaz la sirve la misma API en Render** (mismo origen, sin otra cuenta; CORS sigue cerrado).
  - **Cloudflare Pages descartado:** sería otra cuenta (titularidad por decidir con el cliente), puede pedir tarjeta como R2 y obliga a abrir CORS. Su única ventaja era abrir al instante mientras la API despierta.
  - **Consecuencia:** si Render está dormido, **la página misma tarda unos 60 s en aparecer**. El aviso «Despertando el servidor…» solo sirve para las llamadas hechas con la página ya cargada. La guía de uso lo explica: «la primera vez del día puede tardar hasta un minuto en abrir».
- **Frontend: React + Vite + TypeScript**, sin librería de componentes ni enrutador.
- **Edición de evidencias:** todos los campos **salvo cita, DOC_ID y páginas** (la trazabilidad); si eso está mal, se descarta y se guarda otra. Cada edición queda en el registro de acciones.
  - Si la evidencia ya se exportó (`exported_at`), la respuesta y la interfaz avisan «EVID-XXX cambió después de exportarse: actualiza esa fila en tu matriz», igual que con el descarte.
- **Textos del código teórico:** al elegir un código se muestran sus textos de la hoja 02 («Evidencia mínima», «Codificar cuando…», «No codificar cuando…») **solo para leer**, sin sugerencias ni comprobación de umbrales.
- **«Abrir PDF en esa página»** usa la página **del PDF** (`#page=N`), nunca la impresa. Prueba obligatoria: el fragmento con «p. 44» de *Respuestas* abre en `#page=40`.
- **R2, página exacta del extracto:** el investigador marca en el fragmento el trozo que cita. El servidor comprueba que el trozo está en el fragmento y calcula **su** página (con `page_spans`), no la de todo el fragmento. Si la página es inferida o dudosa, el formulario lo avisa. Una cita escrita a mano pasa antes por el verificador.
- **Quién hizo cada cosa:** guardar, editar, descartar y restaurar evidencias van al registro de acciones, y `evidence_events` guarda también quién (lo previsto en §15).
- **Migración 0013:** quién en `evidence_events` y las acciones nuevas del registro. Como la 0012, borra y vuelve a crear la regla de acciones permitidas: **antes de aplicarla en Supabase se muestra al desarrollador la comparación de la lista de acciones.**

**Rutas nuevas** (solo sesión web; el token del procesador recibe 403): `GET /lists` (listas de la hoja 12, códigos con sus textos, riesgos, hipótesis), `POST /evidences` (desde un fragmento o una aparición del verificador), `GET /evidences`, `GET /evidences/{evid_id}` (con historial), `PATCH /evidences/{evid_id}`, `POST /evidences/{evid_id}/discard` y `/restore`.

**Pruebas:** pytest para la API; Vitest + Testing Library para la lógica del frontend (etiqueta de página, extracto, formulario); comprobación final en Chrome con la extensión. Sin Playwright.

**Tareas**
0. Verificar licencias de los paquetes nuevos (árbol completo) y que Render pueda compilar el frontend; plan en este archivo. **Hecha (26 dic. 2026).**
   - **Licencias** (`docs/licencias.md`): 136 paquetes en el árbol. Al navegador solo llegan react, react-dom y scheduler (MIT). El resto es para compilar o probar: MIT, Apache-2.0 (typescript), BSD, ISC, BlueOak, y MPL-2.0 en lightningcss (la usa Vite al compilar; no se modifica ni se distribuye).
   - **jsdom 30/31 piden Node ≥ 24.15**; el PC tiene 24.11.1 (jsdom 29 sirve con 24.11). Pendiente de decisión del desarrollador.
   - **Render** (`render.com/docs/native-runtimes`, `node-version`, `build-pipeline`):
     - todos los entornos nativos, también el de Python, traen `node`, `npm`, `pnpm`, `yarn` y `typescript` al compilar y al ejecutar;
     - la versión de Node por defecto depende de la fecha de creación del servicio (26.15.1 desde el 21 dic. 2026). Se fija con `NODE_VERSION`, `.node-version` o `.nvmrc` en la raíz, o `engines.node`;
     - la documentación no dice si `NODE_ENV` afecta a la compilación: se usa `npm ci --include=dev`, para que se instalen Vite y TypeScript;
     - límites de compilación: 2 CPU y 8 GB, 120 min por compilación y **500 min al mes** en Hobby. Sin medio de pago, al acabarse los minutos Render deja de compilar hasta el mes siguiente. La documentación no menciona un plan llamado «gratis»: no está dicho si es Hobby.
     - Hoy cada push a `main` compila, también los que solo cambian documentación.
1. ~~Lógica de evidencias + migración 0013 (pruebas primero): página exacta del extracto, edición, descarte y restauración con quién.~~ Hecha (26 dic. 2026), en local; **0013 no está aplicada en Supabase**.
   - **Módulo `api.evidences`** (sin FastAPI):
     - `save_from_chunk`: guarda el trozo marcado en un fragmento;
     - `save_from_quote`: guarda una cita escrita a mano, tras verificarla en su documento;
     - `update_evidence`, `discard`, `restore`, `get_evidence` (con historial) y `list_evidences` (activas por defecto).
     - Mensajes en español: `EvidenceError` (dato o acción no válidos) y `EvidenceNotFound`.
   - **Página exacta** (`locate_excerpt`): el trozo debe estar en el fragmento.
     - Solo se toleran diferencias de espacios; mayúsculas, tildes y signos cuentan. Se guarda el texto del fragmento, tal cual.
     - Si el trozo aparece varias veces en páginas distintas, hace falta su posición (`start_hint`).
     - Las páginas son las del trozo, no las de todo el fragmento. Una página dudosa se guarda con su confianza y da un aviso.
   - **Desde el verificador:** solo se guarda una aparición de 75 % o más que empiece en la página del PDF elegida, con las páginas de esa aparición.
     - Se guarda la cita tal como la escribió el investigador. El parecido queda en el registro de acciones.
     - Por debajo del 95 %, aviso «revisar».
   - **Se llenan solos:**
     - EVID_ID;
     - DOC_ID;
     - fecha de registro (fecha de Colombia, `America/Bogota`, no la del servidor);
     - «Página / párrafo» (la etiqueta con su confianza, p. ej. «p. 12 (inferida; se leyó «1 2»)»);
     - «Localizador» (`archivo.pdf, PDF p. N`).
     - El investigador elige el resto, de las listas de la matriz.
   - **Edición:** todos los campos salvo cita, DOC_ID y páginas (incluida «Página / párrafo»).
     - Una descartada se restaura antes de editarla.
     - El registro guarda solo los nombres de los campos cambiados.
     - Si `exported_at` tiene fecha, avisa «EVID-XXX cambió después de exportarse: actualiza esa fila en tu matriz».
     - Al descartar o restaurar una exportada también hay aviso.
   - **Historial:** guardada y editada salen del registro de acciones; descartada y restaurada, de `evidence_events`, con quién y el motivo o nota.
   - **Migración `0013_evidence_who.sql`:**
     - `evidence_events.user_id` (→ `admin.users`) y `username`;
     - `evidences.printed_needs_review`;
     - la base rechaza cambiar cita, documento y páginas;
     - `discard_evidence` y `restore_evidence` con quién (opcional: las llamadas antiguas siguen valiendo);
     - acciones `evidence_saved`, `evidence_edited`, `evidence_discarded` y `evidence_restored`. Igual que 0012, borra y vuelve a crear `audit_log_action_check`, con la lista de 0012 más esas cuatro.
   - **Pruebas:** 13 unitarias, 56 contra la base, 17 de la migración y 2 con *Respuestas* (PDF 40 → «p. 44» alta; un trozo que cruza → «pp. 44–45»; uno solo de la PDF 41 → «p. 45»).
   - **Limitación vista en las pruebas:** el verificador da como mucho una aparición por ventana de páginas vecinas, así que dos apariciones en páginas seguidas salen como una.
2. ~~Rutas de la API, con pruebas (401, 403, mensajes en español, registro de acciones).~~ Hecha (26 dic. 2026), en local.
   - `api.web.evidences`, con las rutas de arriba. Detalle en `docs/api.md` («Evidencias y listas»).
   - `POST /evidences` identifica el fragmento por `doc_id` + `chunk_index` (lo que ya da la búsqueda), no por el identificador interno.
   - Errores: 400 dato o acción no válidos, 404 no existe, 422 cuerpo mal formado; siempre `{"error": "…"}` en español. Un error no deja nada a medias: la petición va en una transacción.
   - `GET /lists` da los textos de cada código solo para leer, más el nombre de cada campo en la hoja 09 (para las etiquetas del formulario).
   - Límite de 20.000 caracteres por campo, con mensaje en español.
   - Pruebas (`test_web_evidences_db.py`, 36): las 7 rutas dan 401 sin sesión y 403 con el token del procesador; guardar desde fragmento y desde el verificador; página inferida nunca segura; extracto que no está → 400 sin gastar EVID_ID; edición con quién y aviso de exportada; descartar y restaurar con quién; el registro no guarda cita, motivo ni valores. Suite completa: 756 pasan.
3. ~~Esqueleto del frontend: inicio de sesión, cliente de la API, sesión, aviso de arranque, cabeceras de seguridad; servido por la API.~~ Hecha (26 dic. 2026), en local.
   - **Frontend** en `frontend/`, con las versiones exactas de la tarea 0 (90 paquetes en Windows; el lock tiene 136 con los de otras plataformas). `.node-version` = 24 en la raíz.
   - `src/api.ts`: cliente de la API.
     - Token en `Authorization`; un 401 con sesión vuelve al inicio con el aviso.
     - Aviso «Despertando el servidor…» si una respuesta tarda más de 3 s.
     - Las lecturas se reintentan hasta 90 s si la red falla o hay 502/504; las escrituras no. Un 503 de la propia API no se reintenta.
   - `src/session.ts`: token y usuario en `sessionStorage` (decisión de detalle: se conserva al recargar, se borra al cerrar la pestaña; nunca en la URL ni en cookies).
   - `src/Login.tsx` y `src/App.tsx`: inicio de sesión, comprobación de la sesión guardada (`/auth/me`), cierre de sesión (aunque falle la red), y las cuatro secciones aún vacías.
   - **Backend:** `/` y `/assets/…` si existe `frontend/dist` (o `FRONTEND_DIR`). Cabeceras de seguridad en todas las respuestas (CSP estricta sin código en línea, `nosniff`, sin `Referer`, sin marcos, HSTS por HTTPS). Caché larga solo para `/assets/`.
   - **Pruebas:** 24 de Vitest (cliente y aplicación) y 9 de pytest (página, archivos, salida de la carpeta, cabeceras, HSTS, sin interfaz).
   - **Comprobado en Chrome** con API y base locales desechables: la página carga con la CSP sin errores; entrar, recargar, foco visible y cerrar sesión (sesión revocada; `login` y `logout` en el registro). La ventana estrecha queda para la tarea 7.
   - **Vitest no funciona desde Git Bash** en este PC (la unidad llega como `c:` y carga sus módulos dos veces): usar PowerShell.
   - **Pendiente del desarrollador:** cambiar el Build Command de Render a `pip install ./backend && cd frontend && npm ci --include=dev && npm run build` (ver `docs/api.md`). Sin ese cambio, `/` responde 404 en Render y la API sigue igual.
4. ~~Biblioteca, buscador y apertura del PDF.~~ Hecha (26 dic. 2026), en local. Detalle en `docs/api.md` («Biblioteca y buscador en la interfaz»).
   - **Decisiones (26 dic. 2026):** «Guardar como evidencia» va en la tarea 6, sin botón desactivado ahora. «Mostrar más» repite la búsqueda hecha con 20 más, hasta 200, y agrega debajo solo los nuevos, sin mover los anteriores.
   - **Orden estable:** las tres vías de `search()` terminan en `length(doc_id), doc_id, chunk_index`. La vía sin ordenar tenía un `LIMIT` sin `ORDER BY` (los primeros 20 cambiaban al pedir 40); ahora va en dos pasos (índice ordenado y frases por tandas de 500). Prueba: `test_search_stable_order_db.py`.
   - **200 resultados a 15.000 páginas, en local:** 197–670 ms (lo peor, «campo» con sinónimos de frase); unos 300 KB por respuesta. Sin medir en Render y Supabase (allí podría llegar a 2–4 s).
   - **Pestaña del PDF:** se abre en el mismo clic sin `noopener`, con `opener = null` en seguida, y después recibe el enlace firmado con `#page=N` (página del PDF). Prueba de que se corta el vínculo y de que la «p. 44» abre en `#page=40`. Si el navegador la bloquea, se ofrece el enlace.
   - **Página dudosa:** borde discontinuo y texto («inferida», «por verificar», «sin página impresa» o, si falta, «no segura»); nunca se atenúa.
   - **Estilo y movimiento:** colores y letras de la maqueta; animaciones solo CSS, de 200 ms, solo con desplazamiento (sin opacidad), y nada con «reducir movimiento». El foco pasó a azul (el ámbar daba 2:1 sobre blanco).
   - **Skills usadas:** `impeccable` (pautas para interfaces de trabajo y su piso de calidad; su programa de contexto no se ejecutó porque descarga un binario) y `animate` (cuándo animar, curva y duración).
   - **Pruebas:** 51 nuevas de Vitest (75 en total) y 9 de pytest.
   - **Comprobado en Chrome** con los dos libros, en local: «p. 44 · PDF 40» abre el visor en la página 40; «nunliiative» en la p. 59 como aproximada; «Mostrar más» conserva los primeros 20; teclado y foco.
   - **Fuentes:** quedaban pendientes; se instalaron en la tarea 5.
5. ~~Verificador de citas.~~ Hecha (26 dic. 2026), en local. Detalle en `docs/api.md` («Verificador de citas en la interfaz»).
   - **Fuentes** (aprobadas el 26 dic. 2026): `@fontsource/inter` y `@fontsource/space-grotesk` 6.0.0 (OFL-1.1, sin dependencias), servidas desde `/assets/` (CSP `font-src 'self'`). Inter 400/500/600 y Space Grotesk 600, latín y latín extendido: unos 80 KB para una página en español. Licencias en `dist/assets/licencias/` y `docs/licencias.md`.
   - **Pantalla:** cita (hasta 20.000 caracteres) y filtro por documento (`DocFilter`, compartido con el buscador). Veredicto general y cada aparición de 75 % o más con su propio veredicto, su página (una dudosa nunca segura), el pasaje real y «Abrir PDF en esa página» (`#page=N`, página del PDF). Sin apariciones, «Lo más parecido» aparte y marcado como pista.
   - Veredictos con texto y tipo de borde (continuo / discontinuo / punteado), además del color; contraste ≥ 6,9:1.
   - **Teclado:** mientras carga, los botones usan `aria-disabled` en vez de `disabled` (conservan el foco) y no repiten la petición. Se aplicó también a «Buscar», «Mostrar más» y «Abrir PDF».
   - «Guardar como evidencia» desde una aparición: tarea 6.
   - **Pruebas:** 15 nuevas de Vitest (90 en total).
   - **Comprobado en Chrome** con los dos libros, en local: frase de la PDF 40 → «Coincide · 100,0 %», «p. 44 · PDF 40», abre en `#page=40`; título de *El oficio* → pp. 53, 67, 97 «coincide» y p. 59 «revisar · 93,0 %»; cita inventada → «No encontrada» con la pista aparte; fuentes cargadas y consola sin errores.
6. ~~Guardar evidencia y Mis evidencias.~~ Hecha (26 dic. 2026), en local; **0013, 0014 y 0015 no están aplicadas en Supabase**. Detalle en `docs/api.md` («Guardar evidencia y Mis evidencias en la interfaz»).
   - **Decisiones (26 dic. 2026):**
     - A: `POST /evidences/locate`, de solo lectura: da la página exacta del trozo marcado antes de guardar, sin gastar EVID_ID.
     - B: los nombres de los estatutos se cargan desde la hoja «00 Manual Uso» con `cargar-codigos` (solo lectura, no se escriben en el repositorio) y se muestran como «ED · Evidencia documental directa». En commit propio.
     - C: pruebas automáticas con códigos inventados; en la comprobación en Chrome, los códigos reales cargados desde `fixtures/` en la base local desechable.
     - Desde el verificador se guarda la cita escrita por el investigador y, además, el pasaje real encontrado y su parecido, en campos propios; el detalle muestra las dos.
   - **Estatutos (B), hecho:** migración `0014_evidence_statuses.sql` (solo agrega la tabla `evidence_statuses`, con RLS y sin permisos para `anon` ni `authenticated`; **no aplicada en Supabase**).
     - La tabla del manual se busca por su título («… Estatuto epistemológico de la evidencia …»), con los encabezados Código, Categoría, Definición operacional y Uso. Tiene los 7 estatutos de la hoja 12 y los subtipos EC-T y EC-X.
     - Los subtipos no son valores de «Estatuto de evidencia» (la hoja 12 y la regla de `evidences` siguen con los 7): el formulario los muestra solo como información debajo de EC.
     - `GET /lists` da `evidence_statuses` (código, nombre y estatuto padre; el nombre del subtipo sin «Subtipo de EC:»).
     - Prueba con la matriz real: los nombres de la tabla coinciden con la celda de resumen «Estatutos de evidencia» (B23) y el archivo no cambia.
   - **Traza del verificador:** migración `0015_verifier_trace.sql` (columnas `evidences.verifier_passage` y `verifier_similarity`; las dos o ninguna; no se cambian; rehace `evidences_before_write` y la vista `evidences_active`). El detalle muestra la cita escrita y el pasaje con su parecido.
   - **`POST /evidences/locate`** (A): `api.evidences.locate_in_chunk`; no guarda, no gasta EVID_ID ni escribe en el registro; da los mismos avisos que guardar.
   - **Interfaz:** `SaveEvidence.tsx` (pantalla aparte, sin enrutador), `Evidences.tsx` (lista, detalle, editar, descartar, restaurar), `EvidenceFields.tsx` (campos y panel del código, solo para leer) y `evidenceLogic.ts`. Las listas (`GET /lists`) se piden la primera vez que hacen falta.
   - **Teclado:** ningún botón que desaparece deja el foco perdido (al abrir la pantalla, al guardar, al abrir y cerrar los formularios); al volver a los resultados, el foco vuelve al botón que abrió la pantalla.
   - **Corregido al comprobar en Chrome:** el elemento elegido de una lista (también en «Mi biblioteca») se volvía ilegible al pasar el ratón (especificidad de CSS); la lista vacía decía «no hay evidencias» con descartadas ocultas; el aviso «revisar» del servidor decía «93.0 %» (ahora «93,0 %»); la ayuda de `cargar-codigos` no mencionaba la hoja 00.
   - **Pruebas:** 36 nuevas de Vitest (126 en total); en el backend, las de 0015, `locate` (lógica, ruta y libro) y la coma decimal. Suite completa del backend: 820 pasan, 4 omitidas (las opcionales).
   - **Comprobado en Chrome** con los dos libros y los códigos reales en la base local desechable: criterio 1 (p. 44 alta, `#page=40`), página inferida con aviso, cita del verificador al 93,0 % con las dos versiones, editar, descartar, restaurar e historial con quién, con el teclado.
7. Prueba en local con los dos libros (Chrome), publicación con confirmación, guía de uso para el investigador en `docs/` y README. **En curso (27 dic. 2026).**
   - **Hecho y comprobado en local:**
     - ventana de 390 px, teclado, «reducir movimiento» y prueba del criterio 5;
     - tres documentos nuevos del tema en `fixtures/`, procesados solo en una base local desechable: el informe del MEN, *Investigación en educación* (Restrepo) y la revista *Educación y Cultura* n.º 146. Ninguno es un escaneo: **la prueba de OCR con escaneos reales sigue pendiente**.
   - **Detector de página** (decisión del 27 dic. 2026; ver §12): el número cuenta solo si está en la franja, en una línea de número y confirmado por 3 páginas. Comparado con el detector anterior (calculado sobre los JSON):

     | Documento | Alta → nula | Alta → inferida | Inferida → nula | Número distinto |
     |---|---|---|---|---|
     | *Respuestas* | 2 (PDF 8, 10) | 1 (PDF 77) | 1 (PDF 9) | 0 |
     | *El oficio* | 2 (PDF 7, 8) | 1 (PDF 194) | 2 (PDF 9, 10) | 0 |
     | Restrepo | 0 | 0 | 0 | 0 |
     | Revista | 3 (PDF 6–8) | 4 (PDF 36, 46, 77, 80) | 0 | 0 |
     | MEN | 5 (las 5 que tenía) | 0 | 0 | 0 |

     - Las tablas de referencia dan 0 números equivocados en las cinco (el MEN tenía 5). `men.csv` (165 filas, todas nulas) es prueba permanente.
     - `restrepo.csv` (12 filas) y `revista.csv` (15 filas) **verificadas por el desarrollador** (27 dic. 2026), sin ningún valor equivocado. Se agregó la fila trampa de la revista (PDF 9: el pie dice «EDICIÓN 145 | 7»; la página es la 7, alta). Las pruebas ya no las omiten y pasan.
     - En una página inferida, la línea de la franja con justo el número deducido se sigue quitando del texto de los fragmentos (*Respuestas* PDF 77, *El oficio* PDF 194), sin contar como lectura.
     - En las páginas que quedan nulas, su línea con el número ya no se quita. Por eso *El oficio* pasa de 1.198 a **1.197 fragmentos** (PDF 7 y 8, preliminares); *Respuestas* sigue con 769. El criterio 2 del Paso 2 se midió con el detector anterior.
   - **Extracción:**
     - texto carácter por carácter y páginas ilegibles (§12);
     - las comillas de Restrepo PDF 3 ya salen;
     - en los cinco documentos, todas las páginas que ya pasaban salen idénticas;
     - ninguna página fallida.
   - **Demasiadas coincidencias:**
     - umbral de 1.000 sin cambios;
     - recuento por documento (`doc_counts`, «Buscar solo aquí»);
     - muestra alternando documentos;
     - sugerencia de frase entre comillas.
     - Medido en local con los cinco documentos: «educación», 1.379 fragmentos, sin ordenar en 28 ms; «calidad», «evaluación» y «calidad de la educación», ordenadas en 113–143 ms.
   - **Aplicado en Supabase (27 dic. 2026, con confirmación del desarrollador):**
     - **Antes, en solo lectura:** las tres reglas que se borran y se vuelven a crear eran la lista actual más lo nuevo, sin quitar ni repetir nada:
       - `audit_log_action_check`: las 11 acciones, más las 4 de evidencias;
       - `pages_text_source_check`: más `none`;
       - `pages_text_layer_status_check`: más `unreadable`.
     - Ninguna fila usaba un valor fuera de esas listas; la base tenía 0 páginas y 0 evidencias.
     - **Aplicadas** 0013, 0014, 0015 y 0016, en ese orden y sin errores.
     - **`cargar-codigos`:** 31 códigos y 16 riesgos sin cambios; 7 estatutos y 2 subtipos nuevos. La matriz no cambió (mismo SHA-256).
     - **Comprobado en solo lectura:**
       - las 12 tablas de `public` con RLS y sin políticas, también `evidence_statuses`;
       - `anon` y `authenticated` sin permisos sobre tablas, vistas ni funciones de `public` y `admin`, y sin USAGE en `admin`; `anon` recibe «permiso denegado»;
       - ninguna función de `public` ejecutable por PUBLIC;
       - las 4 reglas validadas;
       - contadores DOC 63 y EVID 0;
       - 12,5 MB (2,5 %);
       - repetir `migrar` no cambia nada.
     - Siguen sin RLS `admin.schema_migrations` y `admin.storage_settings`, como desde el Paso 2: `admin` no está expuesto y `anon` no tiene USAGE.
   - **JSON 1.1 en la API** (pruebas en `test_web_uploads_db.py`, en local):
     - `POST /uploads/{sha256}/complete` carga un JSON 1.1 con una página fallida (`none`, `unreadable`, sin texto, por verificar);
     - una versión desconocida da 400 «El JSON no es válido: … versión '9.9' no soportada (soportadas: 1.0, 1.1)» y no carga nada ni escribe en el registro.
   - **Escaneos reales (27 dic. 2026)**, en `fixtures/`, procesados solo en local con una base desechable. Procesador 0.2.0, sin cambios en el código.
     - **Verificado (medido):**

       | Documento | Págs. | Tiempo | Memoria máx. | JSON (gz) | Base | Página impresa (alta / inferida / nula) |
       |---|---|---|---|---|---|---|
       | *Biblioteca hispano americana setentrional* (Google Books, 1803–1821) | 1.051 | 24,1 s | 201 MB | 12,7 MB (3,2 MB) | +13,5 MB (12,9 kB/pág.) | 0 / 0 / 1.051 |
       | *History of Spanish Literature* (Internet Archive) | 604 | 14,6 s | 135 MB | 8,3 MB (2,1 MB) | +16,0 MB (26,5 kB/pág., incluye el costo fijo de los índices GIN) | 259 / 138 / 207 |
       | `sample-scanned.pdf` (2 págs., solo imagen) | 2 | 2,7 s (todo OCR) | — | — | — | 0 / 0 / 2 (no tiene números) |
       | `fulltext.pdf` (artículo de 5 págs.) | 5 | 0,1 s | — | — | — | 0 / 0 / 5 |

       Los cuatro juntos: 39,7 MB en una base vacía de 9,5 MB (7,9 % de 0,5 GB). Los dos libros solo pasaron por OCR en sus páginas en blanco (21 y 12): todas las demás tienen capa de texto.
     - **El detector pierde números en estos libros (verificado):**
       - ***Biblioteca:*** los números van entre guiones («-49-») y el lector no los reconoce (el detector anterior tampoco). Además, el PDF junta **dos tomos y la numeración vuelve a empezar** en PDF 545. El detector busca una sola secuencia creciente: con los guiones aceptados (simulado), daría alta 409, nula 591, y quedaría con el tomo 2 por ser el tramo más largo. En PDF 376–399 el escaneo trae páginas fuera de orden o repetidas; ahí la nula es correcta.
       - ***History:*** el detector anterior daba alta 511, inferida 63, nula 30, con los mismos números. El encabezado cambia de título cada una o dos páginas («272 MINGO REVULGO. [PERIOD I.») y el OCR lo daña («ORIGIK»), así que no cumple «texto repetido en 2 páginas».
       - **Variante simulada (no aplicada):** el encabezado también cuenta si sus dos primeras o dos últimas palabras se repiten en 3 páginas o más («PERIOD I», «CHAP XIII»). *History* queda en alta 465, inferida 104, nula 35, sin números distintos de los del detector anterior. Los otros cinco documentos no cambian; el MEN sigue todo nulo y las tablas, con 0 números equivocados.
     - **Revisión a mano de la página impresa (imagen):**
       - *History* (8 páginas):
         - correctas: PDF 22 → xxii, 40 → 12, 100 → 72 y 590 → 562;
         - PDF 451 → 423, correcta pero inferida;
         - PDF 514 sin número, nula (correcto);
         - PDF 170 (142) y 300 (272) se ven impresas y salen nulas.
       - *Biblioteca*: la capa de Google coincide con la imagen en PDF 100 (49), 300 (249), 402 (343), 547 (2), 634 (89), 641 (66) y 1000 (425). El escaneo es borroso; PDF 375 y 380 no se leen con seguridad.
       - En el artículo los números de página no se ven impresos: la nula es correcta. Su línea técnica («….indd 261») cae fuera de la página visible y no se usa.
     - **Metadatos con tildes dañadas** (`fulltext.pdf`, «educaciÃ³n»): el procesador **no lee los metadatos del PDF**, así que ni los corrige ni los guarda. El texto de las páginas sale bien (0 caracteres dañados), y el título del documento se toma de la matriz.
     - **OCR de un escaneo con ruido** (`sample-scanned.pdf`, imagen de 200 ppp con motas): **Tesseract pierde líneas enteras sin avisar.** En la página 2 faltan 2 líneas y otra sale ilegible; nuestro código no filtra nada. A 300 ppp (lo que usamos) falla en las 4 líneas de control con cualquier modo de página; renderizada a su resolución propia (200 ppp), recupera 3 de 4. Esto pesa en la regla R2: un pasaje puede faltar del texto.
     - **No verificado:** la calidad de la capa de Google o de Internet Archive frente a nuestro OCR (pendiente de la opción de forzar OCR). En *Biblioteca* la capa de Google pega palabras («presidentedel consejode»); no está medido cuánto afecta a la búsqueda.
     - La primera página de *Biblioteca* (el aviso de Google) queda como texto buscable, sin número.
   - **Arreglos del detector A y B y aviso de tramos sin número** (decisión del 27 dic. 2026; procesador 0.3.0):
     - **A:** un número que ocupa toda la línea con adornos («-49-», «- 49 -», «[49]», «(49)», «— xii —») se lee como línea de número. Una cita «[49]» en el cuerpo, o al final de una línea de texto del pie, no cuenta (con prueba).
     - **B:** un encabezado cuyo título cambia también cuenta si sus 2 primeras o sus 2 últimas palabras se repiten en **3 páginas o más** (`HEADER_PIECE_WORDS`, `MIN_PIECE_REPEATS`).
     - **Verificado:**
       - las seis tablas de referencia pasan, también la fila trampa de la revista;
       - el MEN sigue todo nulo;
       - en los siete documentos, 0 números distintos de los del detector anterior.

       | Documento | Antes de A y B | Con A y B |
       |---|---|---|
       | *History* | 259 / 138 / 207 | **465 / 104 / 35** |
       | *Biblioteca* | 0 / 0 / 1.051 | **427 / 33 / 591** |
       | Los otros cinco | — | sin cambios |

       - En *Biblioteca* salen el comienzo del tomo 1 (PDF 58–116) y el tomo 2 (PDF 611–1043); el resto del tomo 1 queda nulo, porque el detector se queda con una sola secuencia creciente.
     - **Aviso:** al final de `procesar`, si hay **30 páginas nulas seguidas o más** (`LONG_NULL_RUN`), se listan los tramos y se sugiere revisar el ajuste manual (`--ajuste`). Los preliminares sin número miden 8–21 páginas en los documentos de prueba; el aviso sale en el MEN (165, no tiene números) y en *Biblioteca* (494, 57 y 32).
     - **Mejora futura (no hecha):** detectar por tramos la numeración que vuelve a empezar (varios tomos en un PDF). Por ahora, ajuste manual.
   - **OCR de escaneos con ruido** (decisión del 27 dic. 2026):
     - **Hecho y verificado:** si la página es una sola imagen que cubre el 90 % o más, se renderiza a la resolución de la imagen cuando es menor que la configurada, sin aumentarla nunca (`render_dpi`; `ocr.dpi` guarda la usada).
       - Medido: `sample-scanned.pdf` (200 ppp) recupera a 200 ppp 3 de las 4 líneas que perdía a 300; *History* (600 ppp) a 600 es 1,6 veces más lento sin ganar nada.
       - Reprocesado: siguen faltando 2 líneas, una por página.
       - No medido por debajo de 200 ppp.
     - **Medido: la confianza de Tesseract no detecta las líneas perdidas.** Una línea que se salta no da palabras, así que no baja la media: la página que perdía líneas tenía confianza media 89, como las buenas.
     - **Señal medida que sí las detecta:** tinta que queda en la imagen después de tapar las cajas de las palabras reconocidas, en franjas del alto de una línea y con el 15 % o más del ancho.
       - Marcó las 2 páginas de la muestra (en las líneas perdidas exactas) y 2 de 50 páginas de los libros: PDF 96 y 102 de *Biblioteca*, las dos con una línea realmente saltada.
       - 0 marcas en 10 páginas más de los libros. Unos 60–240 ms por página.
       - No medido cuántas pérdidas se le escapan.
       - **Aprobada y hecha (27 dic. 2026):**
         - procesador: `ocr.mean_conf`, `ocr.unread_lines` y `ocr.needs_review` (JSON 1.2, caché de páginas 3); `procesar` lista las páginas con OCR por verificar; `subir` envía el bloque `ocr` sin las cajas de palabras;
         - migración `0017_ocr_review.sql`: `pages.ocr_needs_review`, solo verdadero en páginas `ocr`. Solo agrega una columna y una regla;
         - búsqueda, verificador y API: `ocr_review` en cada página, aparte de la confianza (no cambia `is_sure` ni la etiqueta); `buscar` y `verificar` lo muestran; ubicar o guardar una evidencia en esa página da un aviso;
         - interfaz: aviso con texto y borde punteado en los resultados, en cada aparición del verificador y en «Lo más parecido» («una cita "no encontrada" puede deberse al escaneo»);
         - `docs/guia_uso.md` lo explica.
         - Con los escaneos de prueba reproduce las mismas marcas que la medición (las dos páginas de la muestra; PDF 96 y 102 de *Biblioteca*).
       - **La evidencia recuerda la marca** (decisión del 27 dic. 2026; **sin migración**): solo si es verdadera, el registro de acciones `evidence_saved` guarda `ocr_review_pages` (las páginas del PDF marcadas) y el historial de la evidencia dice «Guardada desde una página con OCR por verificar (PDF N)». Si es falsa no se guarda nada. `GET /evidences/{evid_id}` da `ocr_review_pages` solo cuando hay alguna, y el detalle de «Mis evidencias» muestra el aviso. Vale desde el fragmento y desde el verificador (con pruebas).
       - **0017 aplicada en Supabase (27 dic. 2026, con confirmación del desarrollador):**
         - antes, en solo lectura: última migración 0016, sin la columna ni la regla, 0 documentos, 0 páginas y 0 evidencias;
         - después: `pages.ocr_needs_review` booleana, NOT NULL, falsa por defecto; regla `pages_ocr_review_needs_ocr` validada; `anon` y `authenticated` sin permisos sobre la columna; 12 MB; repetir `migrar` no cambia nada.
         - Push de `b05fad1` y `6d8f97f`; Render publicó en ~1 min. `/health` 200 (`database: ok`) y `/search` sin sesión 401.
         - `search()` y `verify()` contra Supabase desde este PC, en una transacción de solo lectura: 0 resultados y «no encontrada», sin errores.
         - **Con sesión a través de Render** (27 dic. 2026, el desarrollador en la interfaz, cuenta `investigador`, con Brave; tras publicar `f3635d8`): entrar, «Mi biblioteca» vacía con su mensaje, buscar «calidad», verificar una cita y «Mis evidencias», todo sin errores. `/health` 200 y `/search` sin sesión 401 tras publicar.
         - **No verificado en Render:** la marca «OCR por verificar» en una evidencia (hace falta un documento cargado; los de prueba no van a la base real). Solo probada en local.
   - **Forzar OCR** (decisión del 27 dic. 2026; procesador 0.4.0, JSON 1.3, sin migración). **Hecho y probado en local:**
     - `procesar … --forzar-ocr 95-119,290` (páginas **del PDF**). Antes de empezar comprueba los rangos (orden, que existan en el PDF; mensajes en español) y Tesseract.
     - La página forzada se lee y se comprueba igual, pero su texto sale del OCR: `text_source = ocr`, `ocr.forced = true`, `ocr.layer_similarity` (parecido con la capa original, 0–100 %, palabra por palabra) y `ocr.layer_chars` (largo de la capa). **El texto de la capa no se guarda** (con prueba).
     - `config.force_ocr` guarda los rangos (ordenados y unidos). No entra en la clave de la carpeta de trabajo: cambiar los rangos rehace solo las páginas que entran o salen (con prueba).
     - Si el OCR de una página forzada falla, el proceso se detiene: no se vuelve en silencio a la capa.
     - `procesar` informa «Páginas con OCR forzado: 95–119, 290 (parecido con la capa original: mediana …, mínimo … en PDF N)».
     - La API acepta el esquema 1.3; los rangos quedan en `documents.processing_config`.
     - **Comparación capa original frente a OCR forzado (27 dic. 2026, en local; 25 páginas por libro: *Biblioteca* PDF 95–119, *History* PDF 290–314).** Verificado (medido):

       | | *Biblioteca* (capa de Google) | *History* (capa de Internet Archive) |
       |---|---|---|
       | Parecido capa–OCR (mín. / mediana / máx.) | 70,6 / 83,7 / 92,3 % | 62,7 / 84,0 / 99,1 % |
       | Tiempo de OCR por página (mín. / mediana / máx.) | 1,9 / 2,7 / 3,1 s | 0,7 / 1,8 / 3,1 s |
       | Confianza media de Tesseract | 78–93 | 92–95 |
       | Palabras pegadas (en 25 páginas): capa / OCR | **462 / 9** | 3 / 10 |
       | OCR por verificar (tinta sin leer) | 2 (PDF 96 y 102, las mismas de antes) | 0 |

       - **Control de calidad** (un párrafo transcrito a mano de la imagen en 3 páginas por libro; error por palabras, alineado, sin mayúsculas, tildes ni signos):

         | Página | Palabras | Error de la capa | Error del OCR |
         |---|---|---|---|
         | *Biblioteca* PDF 98 | 71 | 9,9 % | 9,9 % |
         | *Biblioteca* PDF 106 | 104 | 14,4 % | 5,8 % |
         | *Biblioteca* PDF 114 | 87 | 20,7 % | 9,2 % |
         | *History* PDF 292 | 117 | 0,9 % | 0,0 % |
         | *History* PDF 301 (nota al pie a dos columnas) | 57 | **115,8 %** | 5,3 % |
         | *History* PDF 309 | 125 | 2,4 % | 0,8 % |

         - En *Biblioteca* el error de la capa son sobre todo palabras pegadas; letra a letra las dos quedan en 98–99 %.
         - En *History* PDF 301 la capa **junta en una línea las dos columnas de las notas al pie** («treats Pulgar wrote a commentary…»): una cita de esa nota no se encuentra como frase. El OCR respeta las columnas.
         - Por eso **el parecido capa–OCR no mide la calidad**: en *History* es bajo (62–65 %) justo en las páginas con notas a dos columnas, donde el OCR es mejor.
       - **El OCR forzado pierde números de página impresa** (la regla «mejor nulo que equivocado» se cumple: **0 números distintos** en los dos libros):
         - *Biblioteca*: Tesseract lee mal los números «-47-» del encabezado («=p», «-55�»), así que el tramo forzado queda sin número. Con el detector de una sola secuencia, eso cambia también páginas **fuera del tramo**: el comienzo del tomo 1 (PDF 58–116) pierde su número y el tomo 2 gana PDF 547–610 (correctos: PDF 547 = p. 2, como la revisión a mano). En total 59 páginas pierden número y 64 lo ganan.
         - *History*: lee las versalitas de «PERIOD» distinto en cada página («Perron», «Perrop»), y 8 páginas pasan de alta a inferida, con el mismo número.
       - **No verificado:** que estos resultados valgan para otros escaneos.
       - **Tiempo (estimación con la mediana, no medida):** forzar el OCR en un libro de 1.000 páginas toma **unos 47 minutos**. Conviene hacerlo **por tramos**, con la reanudación: `--forzar-ocr 1-200`, luego `1-400`, y así; cada vuelta reutiliza las páginas ya hechas de la carpeta de trabajo. Lo explica el README.
     - **Página impresa de las páginas forzadas** (decisión del 27 dic. 2026; procesador 0.4.1, caché de páginas 5). **Hecho y probado en local:**
       - el texto sale del OCR, pero la página impresa se detecta **con la capa original** (sus 2 primeras y 2 últimas líneas, `EDGE_LINES`, que se guardan solo en la caché de la carpeta de trabajo, nunca en el JSON);
       - `merge_forced_printed` (`printed_page.py`): si la capa y el OCR dan **números distintos** para la misma página, queda **nula y por verificar**, nunca uno de los dos; si coinciden, se usa la línea del OCR para quitarla del texto; si solo la capa da número, se usa ese número; si la capa no da número, manda la capa (aunque el OCR lea uno); el ajuste manual manda siempre;
       - si la capa no sirve (ilegible, o no pasa la comprobación: sin texto o de mala calidad), se usa el OCR, como sin forzar. **Corregido al medir** la revista forzada entera: su PDF 79 tiene una capa casi vacía («77 HUMOR», estado `no_text`) que ya iba a OCR sin forzar; al forzarla se usaban sus líneas, la racha se rompía y PDF 79–81 quedaban nulas (sin números equivocados). Prueba nueva con *Respuestas*;
       - pruebas: 6 unitarias de la regla y 4 con *Respuestas* (encabezado del OCR dañado a propósito: la página conserva el número de la capa; la caché guarda solo las líneas del borde; capa ilegible o casi vacía: el OCR, como sin forzar).
       - **Verificado (medido, con la corrección):**
         - 25 páginas por libro: *Biblioteca* y *History* forzados dan **el mismo resumen de página impresa que sin forzar** (*Biblioteca* 427 / 33 / 591; *History* 465 / 104 / 35), 0 páginas con otra página impresa o confianza y 0 números distintos. Parecido, tiempos y palabras pegadas, iguales a la comparación anterior.
         - Documentos enteros forzados: *Respuestas* (176 págs., 381 s) y la revista (84 págs., 242 s) dan la misma página y confianza que sin forzar en **todas** las páginas (176/176 y 84/84). Frente a sus tablas de referencia (13 y 15 filas verificadas): **0 números distintos**; las nulas con número esperado son las mismas que sin forzar (*Respuestas* PDF 8, 9, 114; revista PDF 6–8).
       - **No verificado:** en las páginas forzadas de *Biblioteca* donde el OCR no leyó el número («=p»), esa línea dañada se queda en el texto del fragmento (no hay línea del OCR que coincida con el número para quitarla). No está medido cuánto afecta.
   - **Espacio según la densidad del texto (estimación por proporción, no medida):** el costo por página varía mucho: *History*, unos 26 kB por página, frente a unos 13 kB de los libros de Bourdieu. Con libros densos, 15.000 páginas podrían acercarse a **unos 400 MB, el 80 % del límite** de 0,5 GB.
   - **Pendiente:**
     - la lista de Edge, que hace el desarrollador (preparada el 27 dic. 2026);
     - **comprobación de Render en solo lectura, hecha (27 dic. 2026):** `/docs`, `/redoc` y `/openapi.json` dan 404; cabeceras de seguridad presentes (HSTS, CSP, `nosniff`, `DENY`, sin `Referer`, `no-store`); CORS cerrado (petición de otro origen: 405, sin cabeceras `Access-Control`). **No verificable desde fuera:** `--no-access-log` (se ve en el panel de Render).

**Criterios de aceptación del Paso 4**
1. Una frase de *Respuestas* buscada en la interfaz muestra su fragmento con «p. 44»; guardar la evidencia deja la página 44 con confianza alta; «Abrir PDF en esa página» abre en `#page=40`.
2. Una página inferida o sin número nunca se ve como segura, ni en el resultado, ni en el formulario, ni en la evidencia.
3. Un extracto que no está en el fragmento no se guarda.
4. Descartar exige motivo y la descartada no aparece por defecto; editar no toca cita, DOC_ID ni páginas; todo queda con quién y cuándo; una evidencia exportada y luego editada o descartada da el aviso para la matriz.
5. Sin sesión, ninguna pantalla muestra texto de documentos.
6. Funciona en Chrome y Edge de Windows, también con la ventana estrecha, y con teclado.

## 17. Fase 2, primer paso — Buscar fuentes en internet (plan aprobado el 27 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance:** pantalla «Buscar fuentes». Un tema → una bandeja con los resultados de **OpenAlex** y del **Banco Mundial** (Documents & Reports), sin duplicados. Cada resultado: título, autores, año, revista u organismo, fuente, etiqueta de acceso, enlace para abrirlo en la fuente y «Ya está en tu biblioteca» si coincide con un documento cargado.
- **Fuera, cada uno con su plan:** guardar en la bandeja, «Traer a mi biblioteca», las demás fuentes (CORE, repositorios, Tavily, Wayback, capa de prensa), Unpaywall (OpenAlex ya trae su estado de acceso), sinónimos e idiomas, «Solo físico» (estas fuentes no lo dicen).

**Decisiones (27 dic. 2026)**
- Fuentes: OpenAlex y Banco Mundial.
- **Etiquetas de acceso** (R2: no afirmar más de lo que dice la fuente):
  - OpenAlex `gold`, `diamond`, `hybrid`, `bronze` (gratis en la editorial) → **Gratis**;
  - `green` (copia abierta en un repositorio) → **Versión gratuita legal**;
  - `closed` → **«Sin copia gratuita conocida»**, con el enlace a la página de la editorial o al DOI, para ver dónde conseguirlo;
  - **«De pago» solo si la fuente lo dice expresamente** (ninguna de las dos lo dice hoy);
  - Banco Mundial → **Gratis** (documentos públicos).
- **Cuenta de OpenAlex:** la crea el desarrollador para el desarrollo; cuando se decida la titularidad con el cliente, se cambia la clave en Render sin tocar el código (§10). La clave va en `OPENALEX_API_KEY` (`.env` y Render), nunca en el repositorio ni en los registros.
- Sin dependencias nuevas: las consultas usan la biblioteca estándar (`urllib`, hilos).

**Tareas**
0. ~~Verificar condiciones, límites y campos de cada API; plan en este archivo.~~ Hecha (27 dic. 2026). Páginas oficiales y consultas reales sin clave desde el PC del desarrollador:
   - **OpenAlex** (`help.openalex.org`: `api-reference/authentication`, `api-entities/works/work-object`, `search-works`, `filter-works`, `data/works/open-access`, `access/pricing`; las direcciones `docs.openalex.org` y `developers.openalex.org` redirigen allí):
     - la clave va como `api_key=` o `Authorization: Bearer`. Sin clave se puede consultar, pero con **0,10 USD al día compartidos por toda la IP** (en Render, IP compartida); con la clave gratis, **1 USD al día** propio. El reinicio del presupuesto es por cuenta (no a medianoche UTC desde el 16 dic. 2026);
     - **cada búsqueda cuesta 0,001 USD** (medido en la cabecera `X-RateLimit-Cost-USD`): unas **1.000 búsquedas al día** con la clave gratis; un listado con solo filtros, 0,0001 USD;
     - 30 peticiones por segundo con clave (10 sin clave); al pasarse, **429** con `reason` y `Retry-After`; `GET /rate-limit` informa el presupuesto sin gastarlo;
     - `search=` busca en título, resumen, palabras clave y texto completo; con raíces, sin palabras vacías, sin distinguir mayúsculas ni tildes; orden por `relevance_score`;
     - **filtros comprobados con una consulta real:** `authorships.institutions.country_code:co`, `language:es`, `from_publication_date` / `to_publication_date` y `select=`. «calidad de la educación», Colombia, español, 1990–2000: 1.262 trabajos;
     - campos comprobados: `id`, `doi`, `display_name`, `publication_year`, `type`, `language`, `authorships[].author.display_name`, `primary_location.landing_page_url`, `pdf_url` y `source.display_name`, `open_access.is_oa`, `oa_status` y `oa_url`, `best_oa_location`;
     - `per_page` hasta 100; el resumen solo como índice invertido («no ship plaintext abstracts for legal reasons»): no se muestra en este paso;
     - **datos CC0**: se pueden guardar y mostrar; atribución sugerida «Data from OpenAlex (openalex.org), CC0». La clave es solo de su dueño.
     - La respuesta sin clave trae un aviso para agentes de IA que sugiere pedir una clave con el correo del usuario: no se siguió (la cuenta la crea el desarrollador).
     - **No confirmado:** si `mailto` sigue sirviendo.
   - **Banco Mundial** (`documents.worldbank.org/en/publication/documents-reports/api` y consultas reales a `search.worldbank.org/api/v3/wds`):
     - sin clave (ninguna página la menciona; las consultas responden 200). **Sin límites ni condiciones de uso publicados** en esas páginas; la de desarrolladores pide enlazar a su sitio. La licencia de los documentos no está confirmada: el sistema solo muestra metadatos y enlaza;
     - parámetros: `qterm`, `format=json`, `fl`, `rows` (10 por defecto; **500 aceptado**, comprobado), `os` (desplazamiento), `strdate` / `enddate` (`AAAA-MM-DD`), `srt` + `order` (la página también escribe `sort`: por confirmar al implementar) y filtros `_exact` (`count_exact`, `countrycode_exact`, `lang_exact`, `docty_exact`…; varios valores con `^`);
     - **país y año, comprobados:** «education quality» da 58.511; con `count_exact=Colombia` (o `countrycode_exact=CO`), 738; con 1990–2000, 106, todas con fecha en el rango. `lang_exact=Spanish` deja solo documentos en español;
     - las palabras van en **Y** («education» 160.856, «quality» 140.617, juntas 58.511);
     - **no ignora las tildes:** «calidad educación» 262, «calidad educacion» 79. Por eso la consulta se envía tal como se escribe; buscar las dos formas queda para el paso de sinónimos e idiomas;
     - busca en título, resumen, número de informe, proyecto, país y otros campos de metadatos; **no confirmado** que busque en el texto completo;
     - respuesta: `total` y `documents`, un objeto con claves `D<id>` (no una lista); los campos de varios valores son objetos `{"0": …}`; `docdt` como `1993-11-19T05:00:00Z`; los campos no siguen `fl` del todo (llegan `abstracts` sin pedirlos). No hay esquema publicado: se verifica con las respuestas.
1. ~~Paquete `api.sources`: formato común de resultado y cliente de OpenAlex. Pruebas con respuestas guardadas (sin red).~~ Hecha (27 dic. 2026), en local.
   - `api.sources.model` (`SourceResult`, `Access`, DOI normalizado, solo enlaces http/https), `api.sources.http` (`urllib`, límite de 5 MB por respuesta, errores `timeout` / `network` / `http`) y `api.sources.openalex`.
   - La clave va en la cabecera `Authorization: Bearer`, **nunca en la dirección**; los mensajes de error no la repiten (con prueba).
   - Acceso: `gold`, `diamond`, `hybrid`, `bronze` → Gratis; otro estado abierto → Versión gratuita legal; cerrado → Sin copia gratuita conocida, con el enlace a la editorial o al DOI. Un estado desconocido nunca da «De pago» (con prueba).
   - Errores en español: sin respuesta a tiempo, sin conexión, 429 por segundo («espera unos segundos») o por presupuesto del día («prueba de nuevo mañana»), clave rechazada (401/403), otro HTTP, respuesta que no se entiende.
2. ~~Cliente del Banco Mundial.~~ Hecha (27 dic. 2026), en local. `api.sources.worldbank`: la consulta va tal como se escribe (`qterm`), acepta `total` como número o texto, año de `docdt`, autores de `{"0": {"author": …}}`, siempre Gratis; enlace al documento y al PDF solo si son http/https.
3. ~~Unión de las fuentes y ruta.~~ Hecha (27 dic. 2026), en local.
   - `api.sources.merge`: alterna las fuentes por su orden; une por DOI o por título normalizado (sin tildes, mayúsculas ni signos) y año. Un título sin año se une solo si tiene 6 palabras o más; dos DOI distintos nunca se unen. Al unir se completan los campos vacíos y gana el mejor acceso, con su enlace gratuito. Cada hallazgo dice en qué fuentes se encontró.
   - `api.sources.federated`: las fuentes a la vez en hilos, con un tope común (`SOURCES_TIMEOUT_S`, 10 s por defecto, 1–30); si una falla o no llega a tiempo, la otra sale igual con su aviso. Un error inesperado se registra solo con su tipo.
   - `GET /sources/search` (`q` 1–300 caracteres, `limit` 1–50, 20 por defecto, `source` repetible), solo sesión web (401 sin sesión, 403 con el token del procesador). «Ya está en tu biblioteca» compara el título normalizado con `documents.title`. Sin clave de OpenAlex, la respuesta trae el aviso de límite compartido. Atribución: «Datos de OpenAlex (openalex.org), CC0, y del Banco Mundial (Documents & Reports).»
   - El registro no guarda la consulta ni la clave (con prueba). `OPENALEX_API_KEY` y `SOURCES_TIMEOUT_S` en `.env.example`, sin valores.
4. ~~Pantalla «Buscar fuentes».~~ Hecha (27 dic. 2026), en local.
   - Pestaña nueva después de «Mis evidencias» (`Sources.tsx`, `sourcesLogic.ts`): tema, casillas de fuente, una línea de estado por fuente («OpenAlex: 361.719 resultados; se muestran los 20 primeros»), avisos, filtros por acceso (con recuento) y por fuente (solo si respondieron dos o más), tarjetas y atribución.
   - Etiqueta de acceso con texto y forma de borde (Gratis continuo, Versión gratuita legal continuo, Sin copia gratuita conocida discontinuo), no solo color.
   - Enlaces: «Abrir la copia gratuita», «Ver en la fuente» o, si no hay copia gratuita, «Ver dónde conseguirlo», y el DOI; sin repetir el mismo enlace. Pestaña nueva con `noopener noreferrer` y aviso para lectores de pantalla.
   - Tipos de OpenAlex traducidos al español (artículo, preimpresión, artículo de revisión…); los del Banco Mundial salen como vienen. Idioma en español («idioma: español»).
   - La ayuda avisa de que en el Banco Mundial las tildes cuentan y sugiere probar en inglés.
   - **Pruebas:** backend 35 (OpenAlex), 4 (HTTP con un servidor local), 12 (Banco Mundial), 10 (unión), 11 (ruta, contra la base) y 2 de configuración; frontend 17 nuevas (157 en total). Suite completa del backend: 931 pasan, 4 omitidas (las opcionales).
   - **Comprobado en Chrome** con las dos fuentes reales, sin clave, contra una base local desechable: «calidad de la educación Colombia» → 36 hallazgos de 40 (4 duplicados unidos), Gratis 24 / Versión gratuita legal 7 / Sin copia gratuita conocida 5; «education quality Colombia» → 27 de 40 (OpenAlex 264.763, Banco Mundial 882); filtros con el teclado (Tab y espacio); consola sin errores.
   - **Medido sin clave desde este PC:** OpenAlex 2,9 s y Banco Mundial 0,6 s para la consulta en español.
   - **No verificado:** ventana estrecha (Chrome no se dejó reducir; queda para la lista de Edge) y nada en Render.
   - **Visto en los datos, sin hacer (propuesta):** OpenAlex devuelve a veces el mismo trabajo dos veces sin DOI y con títulos casi iguales que no se unen; y algunos nombres de revista llegan con tildes dañadas en la propia fuente («Economía» llega como «EconomÃ…»). Se muestran como vienen.
5. Prueba real con la clave de OpenAlex en Render; tiempos medidos allí; guía de uso. Además (decisión del 27 dic. 2026):
   - buscar «calidad de la educación Colombia» y «education quality Colombia» y comparar cuántos resultados útiles trae cada una; anotarlo para el paso de sinónimos e idiomas.
   - **Hecha (27 dic. 2026; detalle al final de esta tarea).** Push de `b720064` y `ae5baa2`; Render publicó el paquete nuevo y `/sources/search` sin sesión da 401. La clave del desarrollador está en el `.env` y en Render (comprobado en `GET /rate-limit` de OpenAlex, sin mostrarla: presupuesto de 1 USD al día).
   - **Comparación español / inglés** (desde este PC, con la clave, 20 resultados por fuente; clasificación de Claude por el título, **no revisada por el investigador**; «útil» = trata de la calidad de la educación en Colombia):

     | | «calidad de la educación Colombia» | «education quality Colombia» |
     |---|---|---|
     | Total en OpenAlex / Banco Mundial | 361.719 / 76 | 264.763 / 882 |
     | Hallazgos tras unir | 36 | 27 |
     | Útiles / dudosos / no útiles | 19 / 5 / 12 | 17 / 3 / 7 |
     | OpenAlex (útiles de sus hallazgos) | 15 de 17 | 14 de 20 |
     | Banco Mundial (útiles de sus hallazgos) | 4 de 19 | 4 de 8 |
     | Tiempo OpenAlex / Banco Mundial | 1,4 / 1,3 s | 0,8 / 0,5 s |

     - **Las dos búsquedas se complementan:** solo un documento sale en ambas (el informe del Banco Mundial de 2008 sobre la calidad de la educación en Colombia, en su versión en español y en inglés). En español sale sobre todo literatura colombiana en español (revistas y universidades); en inglés, revistas internacionales y proyectos del Banco Mundial de los años noventa y dos mil (p. ej., Cundinamarca 2007, educación secundaria 1993).
     - **El Banco Mundial trae mucho ruido:** en español, documentos de proyectos que solo mencionan Colombia (planes ambientales, de reasentamiento, de pueblos indígenas, auditorías); en inglés, planes de compras de un mismo proyecto.
     - **Problema de la unión, visto aquí:** el Banco Mundial tiene varios documentos distintos con el mismo título y año (planes de compras sucesivos del proyecto PACES), y la unión por título los junta en uno (hasta 6 en una tarjeta, que enlaza solo a uno). **Corregido (aprobado el 27 dic. 2026):** dos registros de la misma fuente con identificadores distintos ya no se unen por título, salvo en OpenAlex, donde sí son duplicados (en español unió 3 registros del mismo artículo); `TITLE_DUPLICATES_WITHIN` en `api.sources.merge`, con 4 pruebas. Con las mismas consultas: 36 → 37 hallazgos en español y 27 → 39 en inglés (cada plan de compras en su tarjeta: más ruido a la vista, pero ningún documento escondido). La unión entre fuentes sigue (el informe de 2008, OpenAlex + Banco Mundial).
     - El idioma lo da la fuente y a veces no corresponde: el Banco Mundial marca «English» documentos con título en español.
     - **Para el paso de sinónimos e idiomas:** conviene buscar en los dos idiomas a la vez y unir los resultados.
   - **Comparación por idioma con la versión de los posibles duplicados** (27 dic. 2026, desde este PC, con la clave, 20 por fuente = 40 resultados por búsqueda; se cuentan los **primeros 20 de la lista**, en el orden en que se muestran, con los posibles duplicados debajo de su parecido). Clasificación de Claude por el título, **no revisada por el investigador**: «útil» = trata de la calidad de la educación en Colombia (cualquier nivel) o de un programa o política para mejorarla; «dudoso» = educación en Colombia sin tratar la calidad, o tema vecino; «no útil» = administrativo o de otro tema.

     | | «calidad de la educación Colombia» | «education quality Colombia» |
     |---|---|---|
     | Total en OpenAlex / Banco Mundial | 361.719 / 76 | 264.763 / 882 |
     | Posibles duplicados marcados (de 40) | 4 | 14 |
     | Primeros 20: útiles / dudosos / no útiles | **14 / 2 / 4** | **9 / 2 / 9** |
     | Útiles sin contar los posibles duplicados (obras distintas) | 11 | 7 |
     | OpenAlex en los primeros 20 (útiles / dudosos / no útiles) | 11 / 0 / 0 | 6 / 1 / 1 |
     | Banco Mundial en los primeros 20 | 3 / 2 / 4 | 3 / 1 / 8 |
     | Tiempo OpenAlex / Banco Mundial | 1,6 / 0,5 s | 0,8 / 0,4 s |

     - **En las dos búsquedas:** ningún registro igual (mismo identificador, DOI o título y año). Sí **dos obras probables en dos idiomas**, con títulos distintos: el informe del Banco Mundial de 2008 sobre la calidad de la educación en Colombia (en español en una búsqueda y en inglés en la otra) y un trabajo de 2011 sobre el efecto de la educación en la calidad del empleo (por título y año; no comprobado que sea la misma obra). La marca de posibles duplicados no las ve, porque compara títulos.
     - **OpenAlex en español es lo más útil** (11 de 11 en los primeros 20): artículos y tesis colombianos sobre calidad por nivel (primaria, secundaria, básica y media, superior). En inglés trae otra literatura (revistas internacionales, aseguramiento de la calidad en educación superior, educación rural) y algo fuera de tema («calidad del empleo», educación física).
     - **El ruido viene del Banco Mundial y cambia con el idioma:** en inglés, **16 de sus 20 resultados son planes de compras** del proyecto PACES (12 marcados como posibles duplicados); en español, 10 de 20 son documentos administrativos de proyectos (auditoría, planes de pueblos indígenas, de reasentamiento y ambientales, ayudas memoria) y ningún plan de compras.
     - **Para el paso de sinónimos e idiomas:** buscar en los dos idiomas da obras distintas casi sin solaparse; conviene lanzar las dos y marcar las versiones en otro idioma de una misma obra, algo que la comparación por título no detecta.
   - **Tipos de documento del Banco Mundial** (verificado con consultas reales el 27 dic. 2026; base de la propuesta de filtro, **no implementada**):
     - cada documento trae `docty` (tipo detallado, p. ej. «Procurement Plan», «Policy Research Working Paper») y `majdocty` (grupo grande). Grupos en toda la colección: Project Documents (457.566), Publications & Research (133.943), Economic & Sector Work (14.394), Board Documents (13.985), Publications (12.293), Country Focus (2.628), vacío (485), Analytic & Advisory Work (2). Un documento puede estar en dos grupos («Publications; Publications & Research»);
     - `fct=docty_exact` o `fct=majdocty_exact` devuelve el recuento por tipo para una consulta (en `documents.facets`); `majdocty_exact` y `docty_exact` filtran, con varios valores en O separados por `^`;
     - **no hay exclusión**: `!` o `-` delante del valor dan 0, y `NOT` dentro de `qterm` no excluye. Dos filtros de campos distintos en la misma consulta van en Y (grupos de estudios + tipos de proyecto: 0);
     - los planes de compras, los documentos ambientales, de salvaguardas, auditorías y acuerdos son de «Project Documents», pero en ese grupo también están las evaluaciones y el diseño de los proyectos (informes de terminación y su revisión, documentos de evaluación inicial, informes de desempeño), útiles para la tesis (p. ej., el proyecto de calidad de Cundinamarca);
     - con solo estudios (Publications & Research, Publications, Economic & Sector Work, Country Focus): «education quality Colombia» 350 y «calidad de la educación Colombia» 14; con solo evaluaciones y diseño de proyectos: 230 y 0.
   - **Filtro por tipo del Banco Mundial** (propuesta aprobada por el desarrollador el 27 dic. 2026, con las ayudas memoria como evaluación o diseño y los documentos de la Junta como «Otro»). **Hecho y probado en local.**
     - `api.sources.worldbank`: cada resultado lleva su grupo (`doc_group`), calculado con `majdocty` y `docty`: «Estudio o informe» (grupos `STUDY_GROUPS`), «Evaluación o diseño de proyecto» (tipos `EVALUATION_TYPES`, incluidas las ayudas memoria y los informes de seguimiento), «Documento administrativo de proyecto» (el resto de «Project Documents») y «Otro». OpenAlex no lo tiene (`null`).
     - `scope` / `wb_scope`: `all` (por defecto: todo se muestra), `studies` (una consulta con `majdocty_exact`) y `studies_evaluations` (dos consultas a la vez, una por campo; se alternan, sin repetir el mismo documento, y el total es la suma). Si una de las dos falla, falla el Banco Mundial entero con su mensaje, sin resultados a medias.
     - Interfaz: «Banco Mundial: qué traer» (tres opciones, «Todo» marcada; solo con el Banco Mundial elegido), la línea de estado dice el alcance («Banco Mundial (solo estudios e informes): 14 resultados»), cada tarjeta lleva su tipo en texto (el administrativo, además, con borde punteado) y el filtro «Tipo (Banco Mundial)» con recuento, solo si hay dos tipos o más. Todo se muestra por defecto.
     - **Con la API real** (desde este PC, 20 resultados): «education quality Colombia» con «Todo» 16 administrativos, 3 evaluaciones y 1 estudio; con «Solo estudios», 20 estudios de 350; con «Estudios y evaluaciones», 10 y 10 de 659. «calidad de la educación Colombia» con «Solo estudios», los 14 que hay. 0,5–0,7 s por opción.
     - **Comprobado en Chrome** (local, base desechable, clave de OpenAlex): las tres opciones, el filtro de tipo (ocultar los administrativos deja 24 de 40 y volver a pulsarlo, 40), la opción elegida con las flechas del teclado, sin filtro de tipo cuando solo hay un tipo; consola sin errores.
     - **Corregido al comprobar:** los botones de opción salían enormes (la regla general de los `input` les daba ancho completo y relleno); ahora comparten la regla de las casillas.
     - Pruebas: 21 nuevas del cliente (grupos, alcance, dos consultas, sin repetidos, fallo de una consulta), 4 de la ruta y 5 de Vitest (165 en total). Suite completa del backend: 964 pasan, 4 omitidas (las opcionales).
     - Subido a `main` (`213c50f`, 27 dic. 2026). **No verificado:** en Render con sesión, ni con la ventana estrecha real.
   - **Enlaces que no abren: alternativas en cada tarjeta** (propuesta aprobada el 27 dic. 2026; caso del desarrollador: un PDF de repository.uaeh.edu.mx que no respondía y uno de det.bi.ehu.es con «Not Found»). **Hecho y probado en local.**
     - **Verificado antes de proponer:** la Wayback Machine tiene los dos documentos (21 dic. 2026 y 15 dic. 2011); OpenAlex conoce más de una copia abierta en 11 de 21 trabajos abiertos de las dos búsquedas de prueba (uno, 15), y solo se mostraba una.
     - `api.sources.openalex`: pide `locations` y da `other_copies` (`Copy`: dirección, sitio, nombre de la revista o el repositorio y versión en español), solo las abiertas, sin la copia principal ni la página, sin repetidas ni enlaces que no sean http(s), hasta `MAX_OTHER_COPIES` = 10. Un trabajo cerrado no tiene.
     - Interfaz: «Otras copias (N)» (desplegable), «¿No abre?» con «Buscar en el archivo web» (`https://web.archive.org/web/<dirección>` de la copia gratuita o de la página; nunca de un DOI, que es solo una redirección; comprobado: con copia guardada redirige a ella, sin copia la Wayback lo dice) y «Buscar el título en Google Académico» (el título entre comillas; la búsqueda la hace el investigador en su navegador, sin raspado). Una línea de ayuda sobre la lista. Todo en otra pestaña, con `noopener noreferrer`.
     - **Descartado:** comprobar desde el servidor que cada enlace funciona (20–40 comprobaciones por búsqueda, tráfico saliente de Render y repositorios que rechazan a los programas: falsos «rotos»).
     - **Comprobado en Chrome** (local, con la clave): «calidad de la educación Colombia» → 7 de 40 tarjetas con otras copias (hasta 3), 39 con el archivo web (la que falta solo tiene DOI) y 40 con Google Académico; consola sin errores.
     - Pruebas: 6 nuevas del cliente de OpenAlex, 1 de la ruta y 3 de Vitest (168 en total). Suite completa del backend: 971 pasan, 4 omitidas (las opcionales).
   - **Posibles duplicados: se muestra todo y se etiqueta** (decisión del desarrollador, 27 dic. 2026; **reemplaza la unión de la tarea 3** y la corrección anterior). «Que todo lo investigado se muestre, con su etiqueta, y que el cliente escoja qué hacer.»
     - `api.sources.duplicates` (sustituye a `api.sources.merge`): cada registro de cada fuente es un resultado numerado; los parecidos llevan `duplicate` (número del parecido, motivo y etiqueta en español) y salen justo debajo de él. `possible_duplicates` los cuenta.
     - Motivos, del más seguro al menos: mismo DOI; mismo título y año; mismo título con un año ausente (6 palabras o más); título igual o casi igual con DOI distinto («puede ser otra versión»); solo cambian artículos o preposiciones; un título es el comienzo del otro (4 palabras con contenido o más en el corto).
     - **Por palabras, no por porcentaje de letras** (cambio frente al plan, que decía «título casi igual (93 %)»): medido, «básica primaria» / «básica y media» se parecen un 91 % letra a letra y «…on Crime» / «…on Violence» un 93 %, y son trabajos distintos. Con palabras, cambiar una palabra con contenido basta para no marcar (con prueba).
     - Interfaz: número en cada tarjeta, nota con borde discontinuo («Posible duplicado del n.º 2 (Banco Mundial): …»), sangría bajo su parecido, botón «Ir al n.º …» que lleva el foco a esa tarjeta, y botón **«Ocultar posibles duplicados (N)»**, apagado por defecto (aprobado).
     - Pruebas: 18 unitarias (con casos en contra), la ruta reescrita (11) y 4 nuevas de Vitest (160 en total). Suite completa del backend: 939 pasan, 4 omitidas (las opcionales).
     - **Comprobado en Chrome** (local, con la clave y las fuentes reales): «education quality Colombia» → 40 resultados, 14 marcados (11 planes de compras del proyecto PACES por «mismo título y año», el informe de 2008 OpenAlex / Banco Mundial y dos documentos del proyecto de Cundinamarca por «comienzo del otro»); «Ir al n.º 2» lleva el foco; ocultar deja 26 de 40.
   - **Corregido al comprobar:** con el ratón encima, la pestaña activa (todas, no solo «Buscar fuentes») se volvía azul oscuro con el texto azul, ilegible: la regla general del hover de los botones ganaba por especificidad. Lo mismo habría pasado con «Ir al n.º …».
   - **Tiempos en Render** (27 dic. 2026, con la clave, 20 por fuente, medidos en el navegador con la sesión del desarrollador; versión `ae5baa2`, la unión anterior: el tiempo lo ponen las fuentes):

     | Consulta | 1.ª | 2.ª | 3.ª |
     |---|---|---|---|
     | «calidad de la educación Colombia» | 3,1 s | 1,5 s | 1,5 s |
     | «education quality Colombia» | 0,6 s | 0,5 s | 0,7 s |

   - Guía de uso: apartado 8, «Buscar fuentes en internet».
   - **Comprobado en Render** (27 dic. 2026, push de `50d120a` y `393e562`; paquete `index-9ltWa3wK.js`; sesión `investigador` iniciada por el desarrollador en la pestaña de Claude): `/health` 200 y `/sources/search` sin sesión 401; «education quality Colombia» → 40 resultados, 14 marcados, en 1,5 s; «Ir al n.º 10» (con el ratón) lleva el foco a la tarjeta 10 y la deja a la vista; «Ocultar posibles duplicados (14)» deja 26 de 40 («Se muestran 26 de 40 resultados (filtros activos)») y, con la barra espaciadora, vuelve a 40, con el foco en el botón; consola sin errores.
   - **Ventana estrecha, simulada** (Chrome no deja reducir la ventana y bloquea la emergente): la página limitada a 390 px con las reglas de 760 y 480 px aplicadas sin condición. Ningún elemento se sale de los 390 px; la sangría de los posibles duplicados baja a 12 px; la nota, los filtros y el botón de ocultar se reparten en varias líneas y se leen. **No es una ventana real:** queda para la lista de Edge.
   - **Tarea 5 hecha (27 dic. 2026).**


## 18. Fase 2, segundo paso — Más fuentes: LA Referencia, CEPAL, ERIC y CORE (plan aprobado el 27 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Decisiones (27 dic. 2026)**
- Todas las fuentes marcadas por defecto. Tope de 10 s por fuente (`SOURCES_TIMEOUT_S`): los resultados de las que responden se muestran aunque otra tarde o falle, cada una con su línea de estado. En la prueba real se mide el tiempo total con todas las fuentes a la vez.
- **Etiqueta nueva «Acceso no indicado por la fuente»** (R2): si una fuente no dice nada del acceso, nunca «Gratis».
- **CORE:** la cuenta la crea el desarrollador para el desarrollo; con la titularidad decidida, se cambia la clave en Render.
- **Después de estas fuentes**, cada uno con su plan: español e inglés a la vez; «Traer más»; filtros por años y país.
- **Regla para toda fuente nueva** (27 dic. 2026): antes de la primera consulta se leen su `robots.txt` y sus condiciones de uso. Si prohíben el acceso automático, **no se consulta**.
- **CEPAL:** no se usa su API (su `robots.txt` lo prohíbe). Se cubre con OpenAlex, que indexa sus series, y con un enlace «Buscar en el repositorio de la CEPAL» que abre el investigador en su navegador.
- **CORE: posible fuente futura, requiere licencia.** Fuera por ahora; nada depende de una respuesta suya. Su contenido se cubre en parte con las copias abiertas de OpenAlex («Otras copias») y con LA Referencia.
- **Etiquetas aprobadas:** ERIC con texto completo → «Gratis», con el PDF de ERIC; ERIC sin él → «Acceso no indicado por la fuente», con la ficha y el enlace de la editorial. LA Referencia `openAccess` → «Versión gratuita legal»; embargado, restringido o cerrado → «Sin copia gratuita conocida»; sin dato → «Acceso no indicado por la fuente».
- **LA Referencia, consultas moderadas:** una por búsqueda y por página, con un User-Agent que identifica el sistema y sin reintentos. Si desde Render responde con bloqueo o verificación de bots, no se esquiva: se desactiva, se muestra un enlace manual «Buscar en LA Referencia» y se avisa al desarrollador.
- El filtro por tipo del Banco Mundial ya está hecho (§17, tarea 5; `213c50f`). En la comparación eran **16 planes de compras de 40** resultados (14 era el número de posibles duplicados marcados).

**Tareas**
0. ~~Verificar condiciones, límites, campos y qué dice cada fuente del acceso.~~ Hecha (27 dic. 2026). Páginas oficiales y consultas reales sin clave desde el PC del desarrollador:
   - **ERIC** (`api.ies.ed.gov/eric/`, `eric.ed.gov/?faq`, `eric.ed.gov/?copyright`):
     - sin clave; `search`, `format=json`, `rows`, `start`, `fields`. Con `rows=2000` devolvió todos (1.642) de una consulta;
     - **el operador por defecto es O** (dicho en sus preguntas frecuentes): la consulta se arma con `AND`; sin raíces; frases con comillas rectas;
     - campos comprobados: `id`, `title`, `author`, `publicationdateyear`, `publicationtype`, `source`, `language`, `url` (editorial), `peerreviewed`, `e_fulltextauth` (0/1), `issn`, `publisher`, `description`, `subject`;
     - **acceso:** con `e_fulltextauth = 1`, `files.eric.ed.gov/fulltext/<id>.pdf` responde 200 con el PDF (2 comprobados); con 0 (ED539029), 404. La ficha `eric.ed.gov/?id=<id>` responde 200;
     - «Colombia AND "educational quality"»: 62 resultados, 23 con texto completo, 33 con enlace a la editorial;
     - condiciones: ERIC se ofrece «free for public use» y sus metadatos se pueden usar; sin licencia expresa de los metadatos; las obras conservan sus derechos. `robots.txt` sin restricciones.
   - **LA Referencia** (`buscador.lareferencia.info`, VuFind 11):
     - la API pasó a `https://buscador.lareferencia.info/api/v1/search` (`lookfor`, `limit` hasta 100 comprobado, `field[]`), sin clave;
     - `field[]=rawData` trae `eu_rights_str_mv` (`openAccess`, `embargoedAccess`…), licencia, `publishDate`, `institution`, `network_name_str` (país de la red), `identifier_str_mv` (DOI), `url` y `format`;
     - «calidad de la educación Colombia»: 7.299 resultados, ~1,0 s, 82 KB por 20 registros; los 20 `openAccess`; 16 de Colombia y 4 de España; 7 con DOI. «education quality Colombia»: 3.981; 19 `openAccess` y 1 `embargoedAccess`;
     - sin `robots.txt` (404) y sin condiciones de la API publicadas; el pie dice que los materiales propios de LA Referencia son CC BY 4.0;
     - el sitio enlaza una página de «protección frente a bots y scraping» (no leída): **puede desafiar las peticiones desde Render**; se mide en la prueba real. Si pasa, no se intenta saltar.
   - **CEPAL** (`repositorio.cepal.org`):
     - su `robots.txt` prohíbe `/server/` y `/api/` a todos los programas y todo el sitio a ClaudeBot; la herramienta de lectura recibió 403. **Antes de leer el `robots.txt` se hicieron unas pocas consultas de prueba a `/server/api`**; después, ninguna.
     - OpenAlex indexa las series de la CEPAL (p. ej., Revista de la CEPAL 1.642 trabajos, Libros de la CEPAL 778) y encontró el título de prueba.
   - **CORE** (`core.ac.uk/services/api`, `core.ac.uk/terms`):
     - registro gratis por correo; límite «one batch request or five single requests per 10 seconds»; sin clave, 429;
     - condiciones: hace falta una licencia para usar la API (muchos usuarios la reciben gratis); piden contactarlos si el producto puede monetizarse, sirve a un grupo restringido de beneficiarios o se parece a sus servicios de búsqueda. Uso personal libre con reconocimiento;
     - la documentación de campos es solo JavaScript: **no se leyeron los campos ni qué dicen del acceso**.
   - **Descartadas antes** (protecciones contra bots o sin orden útil; nunca se saltan): BID, SciELO, Banco de la República, Crossref, DOAJ, Redalyc, Dialnet.
1. ~~Clientes de ERIC y LA Referencia, con pruebas sin red.~~ Hecha (27 dic. 2026), en local.
   - **Modelo:** etiqueta nueva `Access.NOT_STATED` («Acceso no indicado por la fuente»); `SourceResult.publisher_url` (página de la editorial cuando la fuente la da aparte, solo ERIC); `SourceBlocked` (subclase de `SourceError`) para un rechazo o una verificación de bots.
   - **`api.sources.eric`:**
     - la consulta se arma en Y (ERIC une con O por defecto). Frases con comillas rectas; las curvas y las latinas se convierten. El menos o `NOT` en mayúsculas excluyen; `AND` y `OR` en mayúsculas se quitan. Se quitan los signos de Solr (un paréntesis sin cerrar rompía la consulta); el guion y el apóstrofo dentro de una palabra se conservan («socio-economic» 213 frente a «socio economic» 22, comprobado);
     - sin nada que buscar, o solo con exclusiones, no se consulta y se dan 0 resultados;
     - texto completo (`e_fulltextauth` = 1, entero) → «Gratis» con el PDF de ERIC; si no, «Acceso no indicado por la fuente». La ficha `eric.ed.gov/?id=…` y el PDF solo se arman con un identificador válido (`ED` o `EJ` + cifras);
     - el enlace `url`: si es un DOI, va como DOI; si no, como página de la editorial;
     - los tipos de publicación se ordenan: ERIC los da en orden variable.
   - **`api.sources.lareferencia`:**
     - una consulta por búsqueda (`page=1`, comprobado), sin reintentos;
     - 403 o 429, o una página web en vez de datos → `SourceBlocked`, con un mensaje que dice que no se intenta esquivar;
     - `manual_search_url` da la misma búsqueda en `buscador.lareferencia.info/Search/Results` (comprobado: 200, mismo total);
     - acceso según la tabla aprobada; con `openAccess`, el primer enlace del registro es la copia y los demás van a «Otras copias»;
     - un enlace a doi.org no cuenta como copia (ya sale como DOI). El DOI sale de los identificadores o, si no lo hay, de esos enlaces;
     - lugar: «Institución (país de la red)»; idioma `spa`, `eng`, `por`, `fra`/`fre` → `es`, `en`, `pt`, `fr`;
     - los autores son los principales (sin directores de tesis).
   - **Pruebas:** 47 de ERIC y 49 de LA Referencia, sin red. Las 198 pruebas de fuentes y las 16 de la ruta pasan.
   - **Con las APIs reales** (desde este PC, 20 resultados por consulta):

     | | «calidad de la educación Colombia» | «education quality Colombia» |
     |---|---|---|
     | ERIC | 0 (ERIC está casi todo en inglés), 1,3 s | 149; 2 Gratis y 18 sin indicar; 12 con DOI; 0,3 s |
     | LA Referencia | 7.299; 20 Versión gratuita legal; 7 con DOI; 1,1 s | 3.981; 19 Versión gratuita legal y 1 Sin copia gratuita conocida; 9 con DOI; 1,0 s |

   - **No verificado:** nada desde Render (bloqueo de LA Referencia); la ruta y la pantalla todavía no usan estas fuentes.
2. ~~Ruta, pantalla y enlaces para buscar a mano.~~ Hecha (27 dic. 2026), en local.
   - **Ruta:** `GET /sources/search` consulta las cuatro fuentes a la vez (todas por defecto; `source` acepta `eric` y `lareferencia`), con el tope de 10 s por fuente.
     - Estado de cada fuente: `ok`, `error`, `blocked` o `disabled`. Con `blocked`, el registro anota «consulta bloqueada por la fuente (no se esquiva)», sin la búsqueda.
     - `manual_links`: «Buscar en el repositorio de la CEPAL» siempre (`repositorio.cepal.org/search?query=…`; el `robots.txt` de la CEPAL prohíbe todo el sitio a ClaudeBot, así que Claude no la abre. **Verificada por el desarrollador el 28 dic. 2026** desde «Buscar fuentes» en Render: abre el repositorio de la CEPAL con la misma búsqueda y muestra los documentos; la página tarda unos segundos en cargar) y «Buscar en LA Referencia» si está bloqueada o desactivada.
     - `publisher_url` en cada resultado. Atribución con las cuatro fuentes.
   - **`SOURCES_DISABLED`** (configuración, opcional): fuentes que no se consultan, separadas por comas. Un nombre que no existe impide arrancar, con un mensaje en español. En `.env.example`, sin valor.
   - **Pantalla:**
     - cuatro casillas, todas marcadas;
     - etiqueta «Acceso no indicado por la fuente» con borde **punteado** (la de «sin copia» es discontinuo);
     - enlace «Ver en la editorial»;
     - tipos de ERIC y de LA Referencia en español (los que no se conocen, como vienen);
     - recuadro «Buscar a mano», que explica por qué la CEPAL se busca a mano;
     - una fuente bloqueada o desactivada sale como aviso, con su motivo;
     - la ayuda avisa que ERIC casi no tiene nada en español.
   - **Pruebas:** 7 nuevas de la ruta, 2 de configuración y 8 de Vitest (176 en total). Suite completa del backend: 1.081 pasan, 4 omitidas (las opcionales).
   - **Comprobado en Chrome** (local, base desechable, clave de OpenAlex, fuentes reales), «education quality Colombia»:
     - 80 resultados, 20 por fuente, 18 marcados como posibles duplicados;
     - acceso: Gratis 28, Versión gratuita legal 23, Sin copia gratuita conocida 11, Acceso no indicado por la fuente 18 (con borde punteado);
     - la tarjeta de ERIC con su tipo en español e idioma inglés; la de LA Referencia con su copia, la ficha y el DOI;
     - el enlace de la CEPAL con la búsqueda; consola sin errores.
   - **Tiempo total con las cuatro fuentes** (API en este PC, 20 por fuente): 0,8–0,9 s.
     - **ERIC tuvo una lentitud pasajera:** en 2 de 9 consultas no respondió y la búsqueda llegó al tope de 10 s. Las otras fuentes salieron igual, con «ERIC no respondió a tiempo». Una consulta directa justo después: 1,0 s.
   - «calidad de la educación Colombia» en ERIC: 0 resultados (está casi todo en inglés). **Pedido del desarrollador (27 dic. 2026):** que una búsqueda en español traiga también resultados en inglés del mismo tema. Es el paso siguiente, «español e inglés a la vez», con su propio plan.
   - **No verificado:** nada en Render (bloqueo de LA Referencia, tiempos); la ventana estrecha con el recuadro nuevo.
3. **Medición en Render (27 dic. 2026)**, tras publicar `47cd854`, con la sesión del desarrollador, 20 por fuente, las cuatro fuentes:
   - **19 búsquedas** con resultado completo visible (las otras dos se cortaron en la salida): **0,38–0,9 s**. La primera tardó 3,5 s, con el servidor dormido;
   - **LA Referencia no bloquea** desde Render: respondió en todas;
   - **ERIC respondió siempre a tiempo**, así que su tope no se cambia. Si vuelve a tardar seguido, se propone un tope menor solo para ERIC antes de cambiarlo;
   - **enlace de la CEPAL verificado** (28 dic. 2026, el desarrollador desde «Buscar fuentes» en Render): abre el repositorio de la CEPAL con la misma palabra o frase y muestra los documentos. La página de la CEPAL tarda unos segundos en abrir.

## 19. Fase 2, tercer paso — Español e inglés a la vez (plan aprobado el 27 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance:** solo «Buscar fuentes». La búsqueda en la biblioteca no cambia. Pestaña nueva **«Vocabulario»** con dos secciones: **Glosario español–inglés** y **Sinónimos históricos** (hasta hoy sin pantalla).

**Decisiones (27 dic. 2026)**
- **Glosario propio** (opción A): sin traductor externo; las búsquedas no salen a terceros.
  - Cada entrada tiene un término en español, uno en inglés, una nota y un estado: **«propuesto, por revisar»** o **«confirmado»**, con quién y cuándo se confirmó.
  - El vocabulario inicial lo escribe Claude (vocabulario general de investigación educativa, no material del cliente): un archivo en el repositorio y el comando `cargar-glosario`, que nunca toca lo confirmado o editado.
- **Los términos propuestos también traducen**, marcados en pantalla como «traducción propuesta, por revisar».
- **Traducción:**
  - gana el término más largo, sin distinguir tildes ni mayúsculas;
  - **lo que no está en el glosario no pasa a la versión en inglés** (en ERIC, que exige todas las palabras, vaciaría la búsqueda). **Excepción:** nombres propios y siglas, es decir, palabras con mayúscula inicial o todo en mayúsculas (Colombia, ICFES, PISA, OCDE), que se dejan igual;
  - el aviso dice qué se quitó («No se incluyó «gestión» en la búsqueda en inglés: no está en el glosario»), con un botón para agregarla al glosario;
  - el campo «En inglés» se puede corregir y volver a buscar.
- **Búsqueda:**
  - cada fuente recibe las dos versiones a la vez, **dos consultas por búsqueda también en LA Referencia** (aprobado), con el tope de 10 s;
  - **20 resultados por fuente y por idioma** (hasta 160);
  - cada resultado dice con qué versión se encontró; el mismo registro (misma fuente, mismo identificador) en las dos se muestra una vez, «encontrado en español y en inglés»;
  - filtro por idioma de la búsqueda; la línea de cada fuente da los dos totales.
- **Sinónimos históricos** en la misma pestaña, con confirmar, editar, añadir y borrar, y registro de acciones.
- La marca de posibles duplicados **no detecta el mismo trabajo en dos idiomas**, salvo que tengan el mismo DOI (anotado en la guía).
- Costo: OpenAlex, unas 500 búsquedas al día con la clave gratis (antes, unas 1.000).

**Tareas**
0. ~~Plan en este archivo y solapamiento de los dos idiomas con temas de la tesis.~~ Hecha (27 dic. 2026). Desde este PC, 20 por fuente e idioma, con las versiones en inglés que propone Claude (**no revisadas por el investigador**). «Mismo registro» = misma fuente y mismo identificador en las dos búsquedas:

   | Tema (español / inglés) | Mostrados en español | Mostrados en inglés | Mismo registro en los dos |
   |---|---|---|---|
   | «calidad de la educación Colombia» / «education quality Colombia» | 60 (ERIC 0) | 80 | 0 |
   | «evaluación docente» / «teacher evaluation» | 49 (Banco Mundial 9, ERIC 0) | 80 | 0 |
   | «pruebas Saber» / «Saber tests» | 48 (Banco Mundial 8, ERIC 0) | 80 | 2 (LA Referencia) |
   | «acreditación de alta calidad» / «high quality accreditation» | 40 (Banco Mundial 0, ERIC 0) | 80 | 0 |

   - **Los dos idiomas casi no se solapan:** 2 registros repetidos de 517 mostrados. La búsqueda en inglés trae sobre todo resultados nuevos.
   - **ERIC da 0 en español en los cuatro temas**: sin la versión en inglés no aporta nada.
   - **No medido:** cuántos de esos resultados son útiles para la tesis (eso lo dice el investigador). Los totales en inglés de OpenAlex son muy altos («teacher evaluation», 3.251.543): la relevancia de los primeros 20 no se revisó.
1. ~~Migración 0018 (glosario y acciones nuevas del registro), archivo del vocabulario inicial y `cargar-glosario`; pruebas primero.~~ Hecha (28 dic. 2026), en local; **0018 no está aplicada en Supabase**.
   - **Migración `0018_vocabulary.sql`:**
     - tabla `glossary_terms`: término en español y en inglés (hasta 200 caracteres, no vacíos), nota, estado (`proposed` / `confirmed`), origen (`seed` / `user`), `seed_key`, quién y cuándo se confirmó, `edited_at` y `deleted_at` (se borra marcando, para que el vocabulario inicial no vuelva a proponer lo borrado), fechas;
     - un mismo par (sin tildes ni mayúsculas, con `f_norm_term`) no se repite; un término en español puede tener varias traducciones;
     - «confirmado» exige fecha de confirmación, y «inicial» exige `seed_key` (y al revés);
     - `synonym_terms.status` (`proposed` / `confirmed`, **confirmado por defecto**: los sinónimos los escribe el investigador);
     - RLS activo y sin permisos para `anon` ni `authenticated`;
     - `audit_log_action_check` se borra y se vuelve a crear con la lista de 0013 más `glossary_added`, `glossary_edited`, `glossary_confirmed`, `glossary_deleted`, `synonym_added`, `synonym_edited`, `synonym_confirmed` y `synonym_deleted`.
   - **Comparación con Supabase (solo lectura, 28 dic. 2026):** la lista actual (15 acciones, última migración 0017) es exactamente el comienzo de la nueva, en el mismo orden; se agregan las 8; no se quita ni se repite ninguna; las acciones ya usadas en el registro están todas en la lista nueva. Sin `glossary_terms` ni `synonym_terms.status`; 0 grupos y 0 términos de sinónimos.
   - **Vocabulario inicial** `db/seeds/glosario_es_en.tsv`: 79 pares escritos por Claude (no es material del cliente): 67 de vocabulario general de investigación educativa, con los cuatro temas de la tarea 0, y 12 nombres propios y siglas frecuentes de la tesis (ajuste del 28 dic. 2026), idénticos cuando no cambian (Colombia, Bogotá, ICFES, MEN, PISA, Saber, FECODE, UNESCO, CEPAL) y traducidos cuando sí (OCDE → OECD, BID → IDB, Banco Mundial → World Bank; Ministerio de Educación Nacional ya estaba). **«Saber» suelto se cambió después por expresiones completas** (tarea 4): hoy son 81 pares.
   - **`api.glossary`** y comando **`cargar-glosario [--archivo]`**: lee y comprueba el archivo antes de conectar (columnas, términos vacíos o largos, pares repetidos, codificación; mensajes con el número de línea) y agrega solo lo que falta, como «propuesto, por revisar». Nunca toca lo confirmado, editado o borrado: cada par inicial se reconoce por su `seed_key`, aunque después se edite. Un par que el investigador ya agregó a mano no se vuelve a proponer.
   - **Pruebas:** 33 (lectura del archivo, carga sin duplicar, lo confirmado o editado intacto, la migración y la lista exacta de acciones).
2. ~~Traducción con el glosario, sin red (pruebas primero, incluidos los dos casos del ajuste: palabra quitada con su aviso, y nombres propios y siglas que se conservan).~~ Hecha (28 dic. 2026), en local.
   - `api.sources.translate.translate(consulta, glosario)` (sin red ni base) y `api.glossary.active_entries` (el glosario sin lo borrado, por número).
   - **Reglas aprobadas, con pruebas:** gana el término más largo, sin tildes ni mayúsculas; varias traducciones → la confirmada y, entre iguales, la primera; los propuestos traducen y salen en `proposed`; lo que no está en el glosario se quita con el aviso «No se incluyó «gestión» en la búsqueda en inglés: no está en el glosario.» (`dropped`, para el botón «Agregar al glosario»); nombres propios y siglas se dejan igual, con aviso (`kept`). El glosario se mira antes que la mayúscula: «Calidad de la educación» se traduce.
   - **Ajuste del 28 dic. 2026 (nombres propios):** la mayúscula de la primera palabra de la consulta no cuenta; solo cuentan una palabra con mayúscula que no esté al comienzo y las siglas (dos letras o más, todas en mayúsculas) en cualquier lugar. «Gestión escolar» no pasa «Gestión» (se quita con aviso); «Colombia evaluación docente» conserva «Colombia» porque está en el glosario. La primera palabra de una frase o una exclusión al comienzo también cuenta como comienzo.
   - **Decisiones de detalle (aprobadas por el desarrollador el 28 dic. 2026):**
     - un término se reconoce también en plural ("-s" / "-es"), como en los sinónimos, pero antes el término tal cual («evaluaciones docentes» → «teacher evaluation»);
     - las palabras vacías («de», «la», «en», «y»…) se quitan sin aviso, y los números («1990», «2000-2010») se dejan igual;
     - frases y exclusiones se conservan; una frase incompleta en el glosario se busca sin comillas, y una frase excluida incompleta no se excluye (excluir solo una parte quitaría más de lo pedido); las dos con aviso;
     - un término en inglés de varias palabras va sin comillas (como lo escribió el investigador en español); excluido, va entre comillas;
     - sin nada que buscar: «No se hizo la búsqueda en inglés: ninguna palabra de la consulta está en el glosario.»; `same_as_source` dice si la versión en inglés es igual a la española (p. ej., solo «Colombia ICFES»), para no repetir la búsqueda (tarea 3).
   - Con el vocabulario inicial, los cuatro temas de la tarea 0 se traducen igual que en la medición, sin palabras quitadas; «Colombia calidad de la educación» → «Colombia education quality».
   - **Pruebas:** 37 unitarias y 2 contra la base.
3. ~~Búsqueda en los dos idiomas: estado por fuente e idioma, marca del idioma en cada resultado, mismo registro una sola vez.~~ Hecha (28 dic. 2026), en local. Detalle en `docs/api.md` (`/sources/search`).
   - `api.sources.federated.search_languages`: las dos versiones en cada fuente a la vez, con el mismo tope de 10 s; el grupo de hilos compartido pasa de 8 a 16 (4 fuentes × 2 idiomas por búsqueda).
   - `api.sources.bilingual.merge_languages`: en cada fuente se alternan los idiomas (es 1, en 1, es 2…); el mismo registro (misma fuente e identificador) con las dos versiones sale una vez, con `found_with: ["es", "en"]`. Dentro de un idioma no se quita nada, como antes. La marca de posibles duplicados sigue igual y ve el mismo DOI en dos idiomas.
   - Ruta: `english` (activo por defecto) y `q_en` (la versión corregida, tal como se escribe). Bloque `english` con la versión, su origen, si se buscó, las traducciones propuestas, las palabras quitadas, los nombres conservados y los avisos; `sources[].languages` con estado y total de cada idioma; `found_with` en cada resultado. Una fuente bloqueada en cualquiera de los dos idiomas tiene su enlace manual.
   - **Decisión de detalle (28 dic. 2026, a revisar con el desarrollador):** no se busca en inglés si solo quedan nombres propios o siglas que no cambian («Colombia gestión escolar» → «Colombia»): esa búsqueda traería cualquier cosa de Colombia. Aviso: «No se hizo la búsqueda en inglés: solo quedaban nombres propios o siglas que no cambian («Colombia»). Agrega al glosario las demás palabras o escribe la versión en inglés.» Una exclusión traducida («-docente») no cuenta como traducción.
   - Tampoco se busca dos veces si la versión en inglés es igual a la española.
   - **Pruebas:** 8 unitarias de la unión y de «traduce algo», 12 nuevas de la ruta (las 22 anteriores pasan sin cambios: sin glosario, solo se busca en español).
   - **Con las fuentes reales** (desde este PC, con la clave, 20 por fuente e idioma, traducción con el vocabulario inicial; funciones, sin la ruta): las 8 consultas de cada búsqueda respondieron, en 0,8–1,6 s en total.

     | Consulta → versión en inglés | Resultados | En los dos idiomas | Posibles duplicados |
     |---|---|---|---|
     | «calidad de la educación Colombia» → «education quality Colombia» | 140 | 0 | 25 |
     | «evaluación docente» → «teacher evaluation» | 129 | 0 | 9 |
     | «pruebas Saber» → «Saber tests» | 126 | 2 | 12 |
     | «acreditación de alta calidad» → «high quality accreditation» | 120 | 0 | 15 |

   - **No verificado:** en Render. **No se sube hasta la tarea 5:** con el glosario ya cargado en Supabase, la pantalla actual mostraría los resultados en inglés sin su marca de idioma.
4. ~~Rutas del glosario y de los sinónimos, con registro de acciones.~~ Hecha (28 dic. 2026), en local. Detalle en `docs/api.md` («Pestaña Vocabulario»).
   - `api.glossary`: `list_entries`, `add_entry`, `edit_entry`, `confirm_entry`, `delete_entry`. `api.synonyms` (nuevo): grupos (añadir con sus términos, cambiar nombre o nota, borrar) y términos (añadir, editar término, época y nota, confirmar, borrar). Rutas en `api.web.vocabulary` (13), solo sesión web.
   - Registro de acciones: `glossary_*` y `synonym_*` con quién, el número y los nombres de los campos cambiados, sin los valores (como en las evidencias). Un error no deja nada a medias.
   - **Decisiones de detalle (revisadas por el desarrollador el 28 dic. 2026):**
     - aprobada: lo que el investigador **agrega o edita** queda **confirmado** a su nombre; solo el vocabulario inicial entra «propuesto»;
     - aprobada: agregar un par del glosario que estaba borrado lo recupera, y en el registro queda como **«recuperado»** (`glossary_restored`), no como «añadido»;
     - **cambio:** los grupos y términos de sinónimos también se borran **con marca** (`deleted_at` y quién), como el glosario, porque son decisiones metodológicas que cambian los resultados de la búsqueda y deben poder reconstruirse. La búsqueda en la biblioteca ignora un término borrado y todos los de un grupo borrado; agregar de nuevo un grupo o un término borrado lo recupera (`synonym_restored`). Al recuperar un grupo vuelven sus términos, salvo los que se habían borrado uno por uno. Un grupo no puede tomar el nombre de uno borrado (ni un término el de uno borrado en su grupo): el mensaje dice que se recupera agregándolo de nuevo.
   - **Migración `0019_vocabulary_deletions.sql`** (**no aplicada en Supabase**; espera la confirmación del desarrollador):
     - `synonym_groups` y `synonym_terms`: `deleted_at`, `deleted_by` (→ `admin.users`) y `deleted_username`; `glossary_terms`: `deleted_by` y `deleted_username`. Regla en las tres: quién borró solo con fecha de borrado;
     - las entradas del glosario ya borradas toman quién de su última acción `glossary_deleted` del registro;
     - `audit_log_action_check` se borra y se vuelve a crear con la lista de 0018 más `glossary_restored` y `synonym_restored`.
     - **Comparación con Supabase (solo lectura, 28 dic. 2026):** última migración 0018; la lista actual (23 acciones) es exactamente el comienzo de la nueva (25), en el mismo orden; se agregan las 2; no se quita ni se repite ninguna; las acciones ya usadas en el registro siguen permitidas. La única fila que cambia es «Saber» (n.º 73), que toma «borrada por `usernormal`» de su registro. 0 grupos y 0 términos de sinónimos.
   - La búsqueda en la biblioteca usa los sinónimos no borrados, también los «propuestos» (hoy no hay ninguno: todos los que agrega el investigador quedan confirmados).
   - **«Saber»** (decisión del 28 dic. 2026): la entrada suelta «Saber» se cambió por expresiones completas, todas propuestas: «pruebas Saber» → «Saber tests» (ya estaba), «Saber 11» → «Saber 11», «Saber Pro» → «Saber Pro», y «saber pedagógico» → «pedagogical knowledge». El vocabulario inicial queda en 81 pares. Pruebas: «saber pedagógico de los maestros» → «pedagogical knowledge teachers»; «el saber del docente» → «teacher», con «saber» quitado.
     - **En Supabase (28 dic. 2026):** `cargar-glosario` agregó los 3 pares nuevos como propuestos. «Saber» (n.º 73) seguía «propuesto», sin editar ni confirmar: se borró con `delete_entry`, a nombre de la cuenta del desarrollador (`usernormal`) y con origen `command`; el registro tiene `glossary_deleted` con `{"id": 73}`. Repetir `cargar-glosario` no la trae de vuelta. Quedan 81 entradas activas, todas propuestas.
   - **Pruebas:** 16 del glosario, 9 de los sinónimos, 20 de las rutas (las 13 dan 401 sin sesión y 403 con el token del procesador), 3 de la migración 0019 y 3 de la búsqueda en la biblioteca (un término borrado no expande, un grupo borrado tampoco, y un término borrado no se reconoce en la consulta).
   - Suite completa del backend sola, sin otras pruebas a la vez (28 dic. 2026, con 0019 y el borrado con marca): 1.225 pasan, 4 omitidas (las opcionales).
5. ~~Pantalla: campo «En inglés», aviso de lo quitado con «Agregar al glosario», filtro por idioma; pestaña «Vocabulario».~~ Hecha (28 dic. 2026), en local.
   - **Buscar fuentes:** casilla «Buscar también en inglés» (marcada por defecto; apagada envía `english=false`). Recuadro «Búsqueda en inglés»: con qué versión se buscó (del glosario o «corregida por ti»), cada traducción propuesta con «traducción propuesta, por revisar» (texto y borde discontinuo), los avisos de la API, un botón «Agregar «x» al glosario» por palabra quitada (formulario corto → `POST /glossary`; después, «Buscar de nuevo», que vuelve a usar el glosario) y el campo «Versión en inglés» con «Buscar con esta versión» (envía `q_en`; «Buscar en internet» vuelve al glosario). El recuadro se reinicia con cada búsqueda (corregido al comprobar en Chrome: «Se agregó…» quedaba visible tras buscar de nuevo).
   - Cada fuente da sus dos totales («OpenAlex: en español, 234.720 resultados; en inglés, 264.763 resultados · se muestran 40»); cada tarjeta dice «encontrado en español», «en inglés» o «en español y en inglés», y el filtro «Idioma de la búsqueda» (con recuento) solo aparece si se buscó en inglés.
   - **Pestaña «Vocabulario»** (`Vocabulary.tsx`, `vocabularyLogic.ts`), después de «Buscar fuentes», montada al abrirla. Glosario: recuento de pares y de propuestos, filtro sin tildes (español, inglés y nota), «Solo los propuestos, por revisar», «Mostrar los borrados», agregar, confirmar, editar (solo se envían los campos cambiados), borrar con confirmación en la misma fila (el foco va a «Cancelar») y recuperar. Sinónimos: grupos con sus términos (época y nota), agregar un grupo con sus términos uno por línea, agregar término, editar grupo y término, confirmar, borrar con confirmación y recuperar (grupo o término). Estados con texto y borde: propuesto discontinuo, confirmado continuo, borrado punteado. Tras cada acción, un mensaje recibe el foco.
   - Cliente de la API: `del` (DELETE, sin reintentos, como las demás escrituras).
   - **Pruebas:** 30 nuevas de Vitest (206 en total): lógica de la dirección, del idioma y del filtro; recuadro en inglés, corrección, agregar al glosario; glosario y sinónimos completos con una API falsa con estado; la pestaña en la aplicación.
   - **Comprobado en Chrome** (local, base desechable con 0019 y el vocabulario inicial, un grupo de sinónimos inventado, clave de OpenAlex): «gestión calidad de la educación Colombia» → 126 resultados, los dos totales por fuente, «gestión» quitada con su botón; agregar «gestión» → «management» y «Buscar de nuevo» cambió la versión en inglés (ERIC en inglés de 149 a 26); en «Vocabulario», filtro «gestion» sin tilde, borrar con confirmación, ver borrados con «borrado por prueba» y recuperar; agregar un término con su época al grupo. Consola sin errores. Con 82 pares los botones pasaron a la misma fila del par (en ventana estrecha bajan).
   - **No verificado:** en Render; ventana estrecha real (lista de Edge).
6. Prueba real en local y en Render; guía de uso. 0018 y el vocabulario inicial en Supabase **solo con confirmación del desarrollador**, mostrando antes la comparación de la lista de acciones.
   - **Guía de uso** (hecha con la tarea 5): apartado 8, «Español e inglés a la vez», y apartado 9 nuevo, «Vocabulario: glosario y sinónimos».
   - **Prueba en local:** la de la tarea 5 (Chrome, base desechable).
   - **Prueba en Render con la interfaz nueva (28 dic. 2026, cuenta `investigador`):** el desarrollador agregó desde «Buscar fuentes» «arquitectura» → «architecture» y «software» → «software» (n.º 242 y 243, confirmados por `investigador`). Comprobado en solo lectura: «arquitectura de software» se busca también como «architecture software» (`origin: glossary`, sin palabras quitadas); OpenAlex 130.453 / 3.314.243, Banco Mundial 0 / 418, ERIC 0 / 617, LA Referencia 3.991 / 7.489; 120 resultados, 9 posibles duplicados. El glosario de la base tiene 83 pares activos (81 propuestos) y «Saber» borrada.
   - **Defecto visto en Render y corregido (en local):** «Vocabulario» pedía las listas una sola vez, al abrirse la primera vez, así que después de agregar pares desde «Buscar fuentes» seguía mostrando «81 pares» sin ellos. Ahora se piden de nuevo cada vez que se abre la pestaña (sin cerrar los formularios abiertos). Prueba nueva en `App.test.tsx` (207 en total).
   - **0018 y el vocabulario inicial, aplicados en Supabase (28 dic. 2026, con confirmación del desarrollador):** comparación aprobada (15 acciones iguales y 8 nuevas). `migrar` aplicó 0018 sin errores y repetirlo no cambia nada; `cargar-glosario`: 79 pares nuevos, todos «propuesto, por revisar». Comprobado en solo lectura: `glossary_terms` con RLS y sin políticas, `anon` y `authenticated` sin permisos; `synonym_terms.status` NOT NULL, «confirmed» por defecto; la regla de acciones con 23 y validada; 18 filas en el registro; 12,7 MB (2,5 %).
   - **Push de `df23fb6`, `b471c8c` y `848f2ef` (28 dic. 2026):** ninguna ruta de esas versiones usa el glosario ni el estado de los sinónimos (solo el comando `cargar-glosario`). Después: `/health` 200; `/search` y `/sources/search` sin sesión, 401; `search()` y `verify()` contra Supabase desde este PC, en solo lectura, sin errores (0 resultados: la base no tiene documentos). **Con sesión en Render** (28 dic. 2026, pestaña de Claude con la sesión del desarrollador): búsqueda en la biblioteca (0 resultados, 361–518 ms), «calidad de la educación Colombia» en fuentes (60 resultados, 2,0 s) y «education quality Colombia» (80, 0,6 s), las cuatro fuentes «ok», y `/documents` 200; consola sin errores.
   - Suite completa sola, sin otras pruebas a la vez: 1.153 pasan, 4 omitidas, también `test_medicion_tool_db.py` (había fallado una vez con otras pruebas corriendo en paralelo).
   - **0019 aplicada en Supabase (28 dic. 2026, con confirmación del desarrollador):** antes, en solo lectura, igual que en la comparación (última 0018, 23 acciones, solo «Saber» n.º 73 borrada, sin las columnas nuevas). `migrar` aplicó 0019 sin errores y repetirlo no cambia nada. Después, en solo lectura: regla de acciones con 25 (incluidas `glossary_restored` y `synonym_restored`) y validada; las tres reglas «quién borró» validadas; «Saber» borrada por `usernormal`; 81 entradas activas; 0 grupos y 0 términos de sinónimos; RLS en las tres tablas y `anon` y `authenticated` sin permisos sobre ellas ni sobre sus columnas; 20 filas en el registro; 12,7 MB.
   - **Push de `6250ebc`, `c4c2d50`, `507760a` y `ae868f4` (28 dic. 2026):** Render publicó en ~1 min. `/health` 200; `/glossary`, `/synonyms`, `/search`, `/sources/search` y `/documents` sin sesión, 401. **Con sesión** (pestaña de Claude con la sesión del desarrollador, solo lecturas): `/glossary` 200 (81 pares, 81 propuestos, 185 ms), `/synonyms` 200 (0 grupos), búsqueda en la biblioteca 200 (0 resultados, 614 ms), «calidad de la educación Colombia» en fuentes → versión en inglés «education quality Colombia», 140 resultados, las cuatro fuentes «ok» en los dos idiomas (OpenAlex 361.719 / 264.763, Banco Mundial 76 / 882, ERIC 0 / 149, LA Referencia 7.299 / 3.981), 25 posibles duplicados, 3,9 s. **No verificado en Render:** la pantalla nueva en el navegador (la pestaña tenía cargada la versión anterior) ni las escrituras del vocabulario.

## 20. Subir documentos desde el PC del cliente (plan cambiado el 29 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Cambio de plan (29 dic. 2026, decisión del desarrollador):** el cliente procesa y sube los documentos **desde su propio PC**, con un programa instalado (instalador y ventana sencilla) que usa el procesador y `processor subir`. **Reemplaza la subida desde la web** (más abajo, «Plan anterior»).
- **Motivo:** es la única opción con la que los escaneos salen completos (OCR en su PC). Los documentos que pidió (actas del Congreso, Archivo General de la Nación) probablemente son escaneos. Además reutiliza la subida ya probada (DOC-064), no necesita CORS en B2 y deja el servidor liviano.
- **Costo para el cliente:** instalar un programa en Windows; subir solo desde ese PC; reinstalar con cada versión nueva. Un libro escaneado de 800 páginas tarda unos 40 min (estimación con 2–3 s por página, medidos en el PC del desarrollador), con reanudación.
- La subida desde la web queda como posible comodidad futura, con su propio plan. Los resultados de la tarea 0 se conservan.
- **Plan aprobado el 29 dic. 2026, con estas condiciones del desarrollador:**
  - **Tesseract va dentro del instalador.** Antes, se comprueban las licencias de todos sus archivos con las páginas oficiales o los avisos de cada paquete; lo que no se pueda leer se marca «no verificado». Si `libjbig` (GPL) está entre ellos, primero se busca una compilación sin `libjbig` que funcione igual; si no se puede quitar, el instalador incluye **su código fuente y su licencia** (no solo una oferta escrita), además de la carpeta de licencias.
  - **PyInstaller en modo carpeta (`--onedir`)**, no en un solo .exe. Nuitka queda descartado.
  - **El programa entra con el usuario y la contraseña del cliente** y recibe un token que **solo sirve para procesar y subir** (no borra, no lee la biblioteca ni las evidencias), **vence** y se puede revocar; «Cerrar sesión en este PC» lo revoca. La ruta de entrada limita los intentos fallidos y todo queda en el registro de acciones. La contraseña no se guarda; el token se guarda cifrado con la protección de Windows (DPAPI).
  - **Reanudar no gasta otro DOC_ID:** se asigna una sola vez por envío y el reintento usa el mismo. Si el PDF ya está subido (misma huella), se avisa **antes de procesar**.
  - **El programa envía su versión;** si es demasiado vieja, el servidor la rechaza con «hay una versión nueva» y un enlace a la guía.
  - **Al terminar bien se borra la carpeta de trabajo.** Queda un registro local para soporte, sin texto de documentos, contraseñas ni tokens.
  - **Editar la ficha de un documento ya subido desde la web** (para DOC-064). Hoy no existe: no hay ninguna ruta que cambie `documents` (verificado el 29 dic. 2026).
  - **Prueba en un Windows sin Python ni Tesseract** (Windows Sandbox si se puede).
  - Pruebas primero.
- **PC del cliente** (dato del desarrollador, 29 dic. 2026): portátil Dell, Core i7, gráficos Intel, espacio suficiente; RAM sin confirmar (se supone 16 GB o más).
- **A cargo del desarrollador:** crear la cuenta `luis.caicedo` y subir `1e07b34` y `bfaa7aa`. **Cambio de claves: no se hace** (decisión del desarrollador, 30 dic. 2026: «no son relevantes»); el instalador no lleva claves.

**Tareas**
0. Licencias de lo que va en el instalador y Tesseract sin `libjbig`. **Hecha (29 dic. 2026), salvo dos decisiones pendientes (abajo).**
   - **Descargas aprobadas por el desarrollador:** `micromamba` 2.10.0-1 (BSD-3-Clause, 11,9 MB; huella SHA-256 igual a la publicada) y los paquetes de conda-forge de Tesseract 5.5.6, en una carpeta aislada del área temporal. Nada se instaló en el sistema ni en el repositorio.
   - **Tesseract 5.5.6 de conda-forge, sin `libjbig` (verificado):** `tesseract.exe` carga **42 archivos, 59,0 MB** (la de UB Mannheim, 27 y 121,4 MB). Ninguno es `libjbig`; `tiff.dll` no la carga. `libarchive` se fija a su variante `lgpl` (3.8.12 `lgpl_heeb689f_0`): la variante `gpl`, que micromamba eligió primero, trae `lzo` (GPL).
   - **Cada paquete trae su archivo de licencia** (`info/licenses`), que irá en la carpeta de licencias. Licencias declaradas: Apache-2.0 (Tesseract, LERC, OpenSSL), BSD (Leptonica, libarchive, lz4, OpenJPEG, libssh2, libwebp, zstd), MIT (giflib, ICU, libdeflate, libpsl, libxml2), curl, Zlib, 0BSD, HPND (libtiff), libpng, bzip2-1.0.6, IJG + BSD-3 + Zlib (libjpeg-turbo) y **LGPL-2.1 (libiconv, `iconv.dll` y `charset.dll`)**.
   - **Funciona igual (verificado):**
     - las **327 pruebas del procesador pasan** con esta Tesseract;
     - **OCR de 22 páginas escaneadas** (`sample-scanned.pdf` 1–2, *Biblioteca* PDF 95–104, *History* PDF 290–299) con la 5.4.0 de UB Mannheim y con la 5.5.6: mismo número de palabras (±8), misma confianza media (±0,6) y las mismas marcas de «OCR por verificar», salvo una (*Biblioteca* PDF 102: 1 frente a 0). El texto no es idéntico: parecido mediano 98,3 %, mínimo 88,3 % (*Biblioteca* PDF 98). Las diferencias van en los dos sentidos: en PDF 98 la 5.5.6 acierta «destinado», «conservaban» y «Antonio» donde la 5.4 leía «deetinedo», «censervaban» y «Awroni0», y falla «asistente» y «Soltero». No se midió con una transcripción a mano;
     - **es 1,6 veces más rápida** en este PC (28,2 s frente a 46,4 s las 22 páginas).
   - **Hallazgo: el runtime de Visual C++ de Microsoft** (`vcruntime140.dll`, `vcruntime140_1.dll`, `msvcp140.dll`, que necesita la compilación de conda-forge, compilada con MSVC). La licencia que trae el paquete (convertida del RTF, «no autoritativa») **no permite** entregarlo «combined with any of your applications for others to use». Lo mismo vale para el `vcruntime140.dll` que PyInstaller copia junto a Python.
   - **UCRT** (`api-ms-win-*.dll`): viene con Windows 10 y 11; no se incluye.
   - **Reemplazada el mismo día (ver tarea 5): el instalador no lleva `vc_redist.x64.exe`** y el desarrollador no instala Visual Studio. Lo que sigue queda como registro de la opción A.
   - **Runtime de Visual C++: opción A** (decisión del desarrollador, 29 dic. 2026: «hay que hacer fácil la instalación y que todo quede completamente funcional»). **El instalador lleva el paquete oficial `vc_redist.x64.exe` y lo instala solo si falta** (`/install /passive /norestart`; si falta, Windows pide una vez permiso de administrador). El programa no lleva sus propias copias de `vcruntime140.dll`, `vcruntime140_1.dll` ni `msvcp140.dll`.
     - **Condición (verificada el 29 dic. 2026 en la licencia de Visual Studio Community 2022 y en la página de código distribuible de Microsoft):** redistribuir el paquete solo lo pueden hacer usuarios con licencia de Visual Studio. La licencia de Community permite a una persona usarlo para sus propias aplicaciones, «to sell or for any other purpose». Para lo que se redistribuye exige: agregar funciones principales importantes (el programa lo hace), que el usuario final acepte condiciones que protejan ese código al menos como la licencia (página de licencia del instalador), no usar marcas de Microsoft en el nombre del programa y no modificar los archivos.
     - **A cargo del desarrollador:** instalar Visual Studio Community 2022 y aceptar su licencia antes de armar el instalador.
     - Comprobar si falta: clave `HKLM\SOFTWARE\Wow6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64` (página oficial «Redistributing Visual C++ files»). Si ya hay una versión más nueva, el paquete no hace nada.
     - **Por verificar al armar el instalador:** que la lista de código distribuible cubra el paquete descargado de Microsoft (dice «limited to licensed Visual Studio users»; no lo nombra).
   - **Código fuente de `libiconv`** (LGPL-2.1): se incluye en el instalador, como se pidió para `libjbig`. La descarga se pide aparte en la tarea 5.
1. ~~API (pruebas primero): entrada del programa con token propio que vence, versión mínima, ficha en la subida y edición de la ficha desde la web; migración con las acciones nuevas del registro (con la comparación de la lista antes de aplicarla en Supabase).~~ Hecha (29 dic. 2026), en local; **0020 no está aplicada en Supabase**. Detalle en `docs/api.md` («Programa del PC del cliente»).
   - **Decisiones aprobadas (29 dic. 2026):** el token del programa vence a los **90 días** desde que se crea (se use o no) y **no puede reemplazar** documentos (reemplazar borra páginas y fragmentos; queda para la herramienta del desarrollador).
   - `POST /auth/desktop/login` (`username`, `password`, `device_name`) → token de tipo `desktop`. Comparte con la entrada web el bloqueo por intentos fallidos (por nombre de usuario) y el registro (`login` con `tipo` y `equipo`; `login_failed`, `login_blocked`). Con ese token toda ruta que no sea de subida da 403; `POST /auth/logout` lo revoca (el del procesador no: 403). Cambiar la contraseña también lo revoca. `tokens` lo muestra como «programa del PC».
   - **Versión mínima:** cabecera `X-App-Version` en la entrada y en cada petición con el token del programa; `DESKTOP_MIN_VERSION` (por defecto 0.0.0) y `DESKTOP_GUIDE_URL` (https://). Sin versión o más vieja: 426 «Hay una versión nueva del programa…» con el enlace. El token del procesador no la necesita.
   - `GET /uploads/{sha256}`: «nuevo» o «ya está en tu biblioteca como DOC-…», para avisar **antes de procesar**.
   - Ficha en la subida (`metadata`: título, autores, año o período, institución; límites 1.000 / 500 / 100 / 500) y `PATCH /documents/{doc_id}` desde la web (solo sesión web; registro `document_edited` con los nombres de los campos, sin valores). Funciones compartidas en `api.library` (`FORM_FIELDS`, `clean_form`, `update_form`).
   - **DOC_ID una sola vez (probado):** una carga que falla no gasta número (el contador sigue en 63) y un reintento tras una carga que terminó recibe «ya subido» con el mismo DOC_ID.
   - **Migración `0020_desktop_app.sql`:** tipo `desktop` en `admin.sessions`; la regla de vencimiento pasa a «solo el token del procesador no vence» (`sessions_expiry_check`, en lugar de `sessions_check`); `audit_log_action_check` se borra y se vuelve a crear con la lista de 0019 más `document_edited`. La prueba de la lista de 0019 pasa a comparar el comienzo, como las anteriores.
   - **Pruebas:** 24 de la API del programa (`test_desktop_app_db.py`), 8 de la migración y 16 unitarias de la configuración y la versión.
   - **Suite completa del backend (29 dic. 2026):** 1.242 pasan, 4 omitidas. Las 31 pruebas con los libros dieron error porque la suite se lanzó con `-p no:cacheprovider` (el JSON de los libros vive en la caché de pytest); repetidas sin esa opción, pasan 123 de 124. La que falló (`test_api_search_equals_the_function_with_the_books`) pasa sola y con su archivo (15 de 15). **Intermitente, causa no comprobada:** la API corta la aproximada a los 2 s y `search()` no, así que con el PC cargado los totales pueden diferir.
2. ~~Interfaz web: editar la ficha en «Mi biblioteca».~~ Hecha (29 dic. 2026), en local.
   - Botón «Editar ficha» en la ficha del documento: título, autor(es) / institución, año / período y organismo / institución / revista, con los mismos límites que el servidor. Aviso «Cambia solo la ficha de este sistema: tu matriz de Excel no cambia.»
   - Se envían solo los campos cambiados; vaciar uno lo borra (título vacío → se muestra el nombre del archivo). Sin cambios: «No cambiaste nada.», sin llamar al servidor. Los errores salen en español y el formulario sigue abierto.
   - Al guardar: «Ficha guardada: …», la lista de documentos se actualiza (`onDocumentChanged`) y el foco vuelve al título de la ficha (también con «Cancelar»).
   - **Pruebas:** 5 nuevas de Vitest (212 en total). Guía de uso, apartado 2.
   - **Comprobado en el navegador** (Brave, API y base locales desechables con 0020): con el teclado, el año de DOC-902 → «1968»; el mensaje, la lista y el foco; `document_edited` en el registro con `campos: ["year_period"]`, sin el valor; consola sin errores.
   - **0020 aplicada en Supabase (29 dic. 2026, con confirmación del desarrollador):**
     - antes, en solo lectura: última migración 0019; la lista de acciones actual (25) es exactamente el comienzo de la nueva (26), en el mismo orden, más `document_edited`; no se quita ni se repite ninguna; las acciones en uso siguen permitidas; las 17 sesiones (3 del procesador sin vencimiento, 14 web con vencimiento) cumplen la regla nueva;
     - `migrar` la aplicó sin errores; repetirlo no cambia nada;
     - después, en solo lectura: `audit_log_action_check` (26), `sessions_kind_check` (con `desktop`) y `sessions_expiry_check` validadas; 17 sesiones y 45 filas del registro sin cambios; RLS activo en las dos tablas; `anon` y `authenticated` sin USAGE en `admin`; 22 MB.
   - **Push de los 7 commits hasta `a92ead2` (29 dic. 2026).** Render sirve el paquete `index-Cy9ojjBG.js`, el mismo de la compilación local. En solo lectura: `/health` 200; `POST /auth/desktop/login` sin versión o con una versión inválida, 426 «Hay una versión nueva del programa. Pide el instalador nuevo al desarrollador.» (`DESKTOP_GUIDE_URL` no está puesta en Render), sin escribir en el registro; `PATCH /documents/DOC-064`, `GET /uploads/{sha256}` y `/documents` sin sesión, 401.
   - **No verificado en Render:** editar la ficha con sesión (sería un cambio real en DOC-064) y la entrada del programa con una cuenta real.
3. ~~Procesador: «procesar y subir» con avance, aviso de PDF ya subido antes de procesar, el mismo DOC_ID al reintentar, borrar la carpeta de trabajo al terminar y registro local.~~ Hecha (29 dic. 2026), en local. Procesador **0.5.0** (plan aprobado el 29 dic. 2026). Detalle en el README («Procesar y subir en un paso»).
   - **`processor.send.send`** (la usará la ventana) y comando **`enviar`**, con estos pasos:
     1. huella del PDF;
     2. `GET /uploads/{sha256}`: si ya está, «ya está en tu biblioteca como DOC-…» **sin procesar**;
     3. procesa en `%LOCALAPPDATA%\processor\envios\<sha256[:16]>\`;
     4. sube con la ficha (`metadata`, comprobada antes de conectar con los límites de la API) y `X-App-Version`;
     5. si sale bien o ya estaba, borra la carpeta (solo si está dentro de `envios`).
     - Si falla o se cancela, la carpeta queda y el reintento sigue donde quedó: «Vuelve a intentarlo: lo ya procesado se conserva…», salvo cuando reintentar no sirve (401, 403, 426).
   - **Cancelar:** `process_pdf(should_stop=…)` para entre páginas (`ProcessCancelled`); la subida para entre partes del archivo (`UploadCancelled`). Fuera, `SendCancelled`.
   - **Avance** (`SendEvent`): huella, comprobación, página n de N (reutilizada o con OCR), bytes del PDF y de los datos, carga en la base, listo.
   - **`processor.upload`:**
     - `upload_status`;
     - `upload(…, metadata, app_version, on_bytes, should_stop)`;
     - `UploadError.retry`;
     - con el token del programa, 401 → «La sesión de este PC venció o se cerró: vuelve a entrar…»; 426 → el mensaje del servidor, con el enlace a la guía.
     - Con el token del procesador, `subir` no cambia.
   - **Registro local** `%LOCALAPPDATA%\processor\registro\envios.log`:
     - una línea por paso: fecha, versión, evento y campos de una **lista cerrada** (`LOG_FIELDS`; otro campo es un error);
     - guarda el nombre del archivo, el comienzo de la huella, páginas, OCR, reutilizadas, fallidas, fragmentos, segundos, estado, DOC_ID, la etapa y el mensaje de error (o solo el tipo, si es inesperado);
     - sin ficha, texto, token ni enlaces; recortado a 1 MB con lo más reciente.
   - **Pruebas:** 12 del procesador (`test_send.py`: cancelar y reanudar, carpetas, registro, comprobaciones antes de conectar; PDF de texto inventado hecho a mano, `tests/textpdf.py`) y 9 de extremo a extremo (`test_send_e2e_db.py`, API real con uvicorn, almacén en memoria por HTTP, token del programa y `DESKTOP_MIN_VERSION`):
     - PDF nuevo: ficha, archivos y carpeta borrada;
     - ya subido: aviso sin procesar y borra una carpeta vieja;
     - falla la subida del JSON: carpeta conservada, contador DOC en 63, el reintento reanuda las 5 páginas y da DOC-064;
     - respuesta perdida tras cargar: mismo DOC_ID;
     - cancelar entre páginas;
     - versión 0.4.9: 426 con el enlace, sin procesar;
     - sesión revocada;
     - el token del programa no reemplaza;
     - comando `enviar`.
     - Procesador completo: 339 pasan. Backend de la subida (`test_upload_e2e_db`, `test_web_uploads_db`, `test_desktop_app_db`, `test_boundaries`): 40 pasan.
   - **Pendiente:**
     - el `version` de `procesador/pyproject.toml` sigue en 0.1.0 desde el Paso 1: el programa usa `processor.__version__`. Conviene unificarlas antes del instalador (tarea 5);
     - ~~el aviso de DOC_ID asignado necesitaría otro texto para la ventana~~: **no hacía falta** (revisado en la tarea 4). El texto de la API ya sirve tal cual: «DOC-0xx lo asignó el sistema (documento nuevo). Si este documento ya está en tu matriz con otro DOC_ID, avisa al desarrollador para corregirlo.» No menciona `--doc-id`; la API no se cambió;
     - para que el programa del PC funcione en Render, `DESKTOP_MIN_VERSION` puede quedar en 0.0.0 hasta publicar el instalador.
4. ~~Ventana (tkinter, de la biblioteca estándar): entrar, elegir el PDF, ficha, avance, reanudar, resultado, cerrar sesión en este PC.~~ Hecha (29 dic. 2026), en local. Procesador **0.6.0** (plan aprobado el 29 dic. 2026).
   - **Paquete `processor.desktop`** (solo biblioteca estándar: tkinter, ctypes, urllib); se abre con `python -m processor.desktop`. Ventana «Enviar documentos a mi biblioteca», letra de 11 pt.
     - `session.py`: la sesión (dirección, token, usuario, vencimiento) en `%LOCALAPPDATA%\processor\sesion.bin`, **cifrada con la protección de datos de Windows (DPAPI)** para el usuario de Windows. Si no se puede descifrar, no es válida o ya venció, se borra y se pide entrar de nuevo. La contraseña no se guarda nunca; el token no sale en `repr`.
     - `pending.py`: el envío sin terminar (ruta del PDF, ficha y DOC_ID) en `pendiente.json`, para «Continuar» o «Descartar» (borra todo `envios`) al abrir de nuevo la ventana.
     - `client.py`: `POST /auth/desktop/login` (con el nombre del equipo y la versión) y `POST /auth/logout`. Mensajes en español: usuario o contraseña incorrectos (401), bloqueo (429, con el texto del servidor), versión vieja (426, con el enlace a la guía), servidor no disponible (502–504) y sin conexión. Solo HTTPS, salvo `localhost`.
     - `controller.py`: la lógica, sin tkinter (probada aparte). El envío corre en un hilo y la ventana lee sus mensajes cada 100 ms. Antes de enviar comprueba el PDF, la ficha (límites de la API) y el DOC_ID (`DOC-` + 3 cifras o más). Si la sesión vence en medio de un envío (401), vuelve a «Entrar» con el usuario ya escrito y el envío guardado.
     - `app.py`: pantalla «Entrar» (Intro entra) y pantalla «Enviar un documento»: sesión y su vencimiento, «Cerrar sesión en este PC» (revoca el token; si no hay conexión, cierra igual en el PC y lo dice), «Envío sin terminar» con «Continuar» y «Descartar» (pregunta antes), «Elegir PDF…», ficha opcional, «DOC_ID en tu matriz» con su ayuda, barra de avance con «Cancelar» y el resultado con «Enviar otro». Mientras envía, la ficha queda bloqueada; **después de subir también, hasta «Enviar otro»**, para no volver a enviar el mismo archivo. Cerrar la ventana durante un envío pregunta antes y conserva lo procesado.
     - Dirección de la API: Render por defecto, o `PROCESSOR_API_URL`.
   - **Números con punto de miles** en los mensajes del envío («1.968 fragmentos», «página 1.051 de …»; `spanish_number`). Corregido al revisar las capturas.
   - **Pruebas:** 6 de la sesión (las de DPAPI solo en Windows), 16 del controlador, 9 de la ventana (orden con el teclado, entrar, enviar, errores, envío sin terminar en una ventana nueva, descartar, sesión vencida, cerrar sesión) y 5 de extremo a extremo con la API real (`test_desktop_client_e2e_db.py`: entrada con token del programa y su equipo, cierre que lo revoca, contraseña errada y bloqueo, versión vieja con la guía, servidor caído, la contraseña nunca en los errores). Procesador completo: **371 pasan**; backend de la subida y del programa: 54 pasan.
   - **Tcl en la suite completa:** en este PC, Tcl a veces no lee su `init.tcl` o `tk.tcl` («couldn't read file … No error») a mitad de la suite (pasó en cada ejecución completa; con el archivo solo, nunca). La prueba de la ventana reintenta crear la ventana hasta 5 veces antes de omitirse; con eso no se omite ninguna. Causa no comprobada.
   - **Prueba a mano en local (29 dic. 2026):** la ventana real contra la API local (base desechable, almacén en memoria servido por HTTP, `DESKTOP_MIN_VERSION` 0.6.0), manejada por un programa y revisada con capturas, con *History of Spanish Literature* (604 págs.; solo local): entrar; ficha; avance «Procesando la página 133 de 604»; cancelar (se detuvo en la página 136, con «Envío sin terminar»); «Continuar» reutilizó las 136 páginas e hizo OCR de 12; subido como DOC-903 con 604 páginas y 1.968 fragmentos y el aviso de DOC_ID asignado; carpeta de trabajo borrada y `pendiente.json` vacío. El registro local quedó con `inicio`, `cancelado`, `procesado`, `subido` y `carpeta_borrada`, sin la ficha ni el token. Los documentos de prueba se borraron de la base desechable.
   - **No verificado:** en Render con una cuenta real (la entrada del programa allí solo se probó con 426); el diálogo de confirmación real de Windows (las pruebas usan uno simulado); con lector de pantalla; con la escala de pantalla del portátil del cliente; que la sesión cifrada no se abra con otro usuario de Windows (lo garantiza DPAPI según Microsoft, no probado); la ventana empaquetada (tarea 5).
5. Instalador: PyInstaller `--onedir`, Tesseract y sus datos (spa, eng, fra, osd), carpeta de licencias, Inno Setup instalado solo para el usuario (sin administrador).
   - **Hecho y probado en local (29 dic. 2026); sin commit todavía.** Procesador **0.7.0** (la versión de `pyproject.toml` sale ahora de `processor.__version__`).
   - **Armado** `procesador/empaquetado/construir.py [--sin-instalador]` (todo lo generado en `.trabajo/` y `salida/`, fuera de git):
     - micromamba 2.10.0-1 y los 30 paquetes de conda-forge de `tesseract.lock`, cada uno con su sha256; entorno creado sin conexión;
     - las DLL que carga `tesseract.exe` (28 archivos de 23 paquetes, sin `libjbig` ni el runtime de Visual C++) y los cuatro idiomas con su huella;
     - PyInstaller 6.22.3 en modo carpeta, sin consola;
     - carpeta `licencias`: índice `LEEME.txt` (componentes, versiones, licencias, avisos de FreeType e IJG), los textos de cada componente y el código fuente de GNU libiconv 1.18 (firma GPG verificada) con la receta de conda-forge;
     - **inventario:** los 1.082 archivos tienen su licencia; uno desconocido, una copia del runtime de Visual C++ o un binario GPL detienen el armado (la regla mira solo binarios: los textos de licencia pueden nombrar esas bibliotecas);
     - `--comprobar` del programa armado con su propia Tesseract;
     - Inno Setup 6.7.4 (solo para el usuario). Programa: 132 MB; instalador: 44 MB.
   - **Programa:** «Enviar a mi biblioteca», editor «Sistema de apoyo a la investigación». `--comprobar` (sin ventana: resultado en el código de salida y en el registro local) y menú «Ayuda → Comprobar instalación» (en palabras sencillas); un solo programa abierto a la vez; sin consola, todo error sale en un cuadro y queda en el registro local.
   - **Visual C++ (decisión del desarrollador, 29 dic. 2026; reemplaza la opción A de la tarea 0):** el instalador **no** lleva `vc_redist.x64.exe` y no hace falta Visual Studio. Al abrirse comprueba la clave del registro de Microsoft (`…\VC\Runtimes\x64`, 14.44 o más nueva); si falta, no instala nada y muestra «Falta un componente de Microsoft que el programa necesita», con los pasos y el botón **«Abrir la página de descarga de Microsoft»** (`learn.microsoft.com/es-es/cpp/windows/latest-supported-vc-redist`, página oficial, comprobada: 200, con el enlace x64) y «Cerrar». Las cláusulas de Microsoft salieron de las condiciones de uso; queda una frase que dice que hace falta el componente y que no viene incluido.
   - **Condiciones de uso** (`licencias/CONDICIONES_DE_USO.txt`, borrador, no asesoría legal): al armar, `armar.unwrap_paragraphs` deja cada párrafo en un renglón, para que la página de licencia ajuste el texto al ancho.
   - **Desinstalar:** si hay un envío sin terminar, avisa primero y deja cancelar (en silencio, cancela). Después revoca la sesión en el servidor (si hay conexión) y borra la sesión, el envío sin terminar, las carpetas de trabajo y el registro local; conserva los idiomas de Tesseract (`tessdata`). Actualizar no borra nada.
   - **Pruebas:** 24 del empaquetado (DLL, lista fija, idiomas, inventario, recurso de versión, condiciones, instalador sin Visual C++); 346 unitarias del procesador pasan.
   - **Probado en este PC (29 dic. 2026), contra la API local y una base desechable:**
     - instalación con el asistente, sin permiso de administrador (con el instalador anterior);
     - actualización en silencio encima: la sesión, el envío sin terminar y la carpeta de trabajo quedan iguales (misma huella); las condiciones salen en 18 renglones;
     - `--comprobar` del programa instalado: código 0, «estado=ok tesseract=incluido», 3,9 s;
     - desinstalar en silencio con un envío sin terminar: se detiene («InitializeUninstall returned False»), sin borrar nada ni revocar la sesión;
     - desinstalar sin envío: sesión revocada (`logout` en el registro), datos borrados, `tessdata` conservada, sin carpeta, accesos directos ni entrada del desinstalador;
     - Visual C++ ausente, con una variante de prueba que exige 14.99: código 1, el mensaje completo en el registro y nada instalado.
     - El programa quedó desinstalado de este PC.
   - **No verificado:** la ventana del programa instalado (entrar, enviar con OCR) y el cuadro de Visual C++ con su botón; quedan para Windows Sandbox (tarea 6). El instalador no está firmado: Windows mostrará «Windows protegió su PC».
   - **Incidente (29 dic. 2026):** al probar la ventana con el teclado, dos capturas salieron de la pantalla completa y mostraron el `.env` abierto en VS Code. Se borraron; los valores quedaron en la conversación con Claude. **A cargo del desarrollador: cambiar la contraseña de la base, la clave secreta de Supabase, la clave de B2 y la de OpenAlex** (en el `.env` y en Render). **El 30 dic. 2026 el desarrollador decidió no cambiarlas.** Desde entonces, nada de teclado ni capturas en el escritorio real.
6. Prueba en un Windows sin Python ni Tesseract; guía para el cliente con capturas (incluido el aviso «Windows protegió su PC»). **Hecha en local (30 dic. 2026); sin commit ni push.** Procesador **0.7.1**.
   - **Montaje de la prueba:** Windows Sandbox (Windows 11 24H2, sin Python ni Tesseract) con un `.wsb` que comparte solo el instalador y dos PDF de prueba (solo lectura) y una carpeta de salida; nunca la carpeta del proyecto ni el `.env`. API local en la dirección de la red virtual, con una base desechable y el almacén en memoria (sin B2 ni claves del `.env`). Usuario `prueba`; la orden con su contraseña se borró en cuanto se usó. Capturas solo de la pantalla del Sandbox, con la contraseña oculta.
   - **Verificado en el Sandbox:**
     - instalación con el asistente, sin administrador; actualización encima (en silencio y con el asistente) que conserva la sesión y el envío sin terminar (mismas huellas);
     - sin Visual C++: el aviso, con **«Cerrar» como botón predeterminado** (Intro = Cerrar; Inno no admite `MB_DEFBUTTON2` en `TaskDialogMsgBox`, así que se cambió el orden de los botones). El script no envió ninguna tecla antes de que apareciera el aviso; no se sabe qué causó el clic de la primera vez;
     - entrar (4 s), «Comprobar instalación» (todo «Bien», 1–5 s), enviar un escaneo de 30 páginas con ficha (43 s, DOC_ID asignado con su aviso), «ya está en tu biblioteca» sin procesar, cancelar a los 7 s, envío sin terminar al reabrir, «Continuar» (reutilizó 9 páginas), cerrar sesión (revocada en el servidor), desinstalar con un envío sin terminar (avisa; «No» no borra nada) y desinstalar del todo (sin carpeta, datos, acceso directo ni entrada del registro; sesión revocada);
     - un solo programa abierto a la vez («El programa ya está abierto»).
   - **Arreglos hechos por lo visto en el Sandbox (con pruebas primero):**
     - **Ventana:** franja fija abajo (Enviar, avance, resultado) y solo la ficha se desplaza; abre como mucho de la altura útil; un error de un campo lleva a ese campo; **la altura sigue a lo que se ve**: cambia con la vista (Entrar ↔ programa), crece con un recuadro o mensaje y se achica cuando desaparece; **durante un envío nunca se achica**. Los renglones de mensaje (ficha y entrada) solo ocupan sitio si hay mensaje. Verificado: sin huecos en ninguna pantalla y la ventana siempre dentro de la pantalla (1360×768).
     - **Icono propio** (libro con flecha; obra del proyecto, en el inventario de licencias) en el programa, la ventana, el acceso directo y el instalador. Al actualizar encima, Windows seguía mostrando el icono viejo (caché de iconos): `ChangesAssociations=yes` en el instalador lo refresca.
     - **Consola de Tesseract:** salía una ventana negra de `tesseract.exe` al empezar el primer envío y en la primera «Comprobar instalación» de cada programa abierto. Causa comprobada en el Sandbox (dueño de la ventana): las llamadas `--version` y `--list-langs` de pytesseract, que no ocultan la ventana, incluida la comprobación de versión que hace `image_to_data` por dentro una vez por proceso. Ahora `ocr.py` pide versión e idiomas con `CREATE_NO_WINDOW` y le deja a pytesseract la versión guardada (caché `run_once` de pytesseract 0.3.13; una prueba avisa si cambia). La lectura de cada página **no se tocó** (decisión del desarrollador: sin la opción B). Verificado: 3 comprobaciones y un envío + «Continuar», cada uno con el programa recién abierto, **sin ninguna ventana de Tesseract**. `processor` importa `packaging.version`, que ya trae pytesseract.
     - **Causa en el registro local:** si Tesseract no arranca, `causa=codigo_salida_N` (con el hexadecimal si no cabe en 0–255) o el error de Windows, sin rutas; «Comprobar instalación» lo explica en palabras sencillas.
     - Concordancia en el resultado («1 fragmento», no «1 fragmentos»).
   - **Comprobación del armado intermitente:** el 29 dic. falló una vez la comprobación del programa armado (`TesseractNotFoundError`). Hipótesis: un código de salida raro de `--list-langs` (p. ej. 0xC0000142, consola que no se puede iniciar). **No confirmada:** después, 10 armados en frío seguidos y los 3 armados completos siguientes salieron bien; si vuelve a pasar, el registro guarda el código.
   - **No verificable en el Sandbox:** la escala de pantalla del 125 % (es una sesión remota; el proceso sí es consciente del DPI del sistema), y el aviso «Windows protegió su PC», que no salió (la guía lo describe solo con texto).
   - **Guía `/guia-programa`** (`api.web.guide`): pública y sin sesión, sin datos del servidor ni de usuarios, `X-Robots-Tag: noindex, nofollow` y `<meta name="robots">`, sin código ni estilos en línea (CSP estricta), 15 capturas recortadas a la ventana (revisadas: sin usuarios reales, direcciones internas ni claves; solo el usuario de prueba y DOC_ID de prueba). Archivos como datos del paquete `api.web` (comprobado en la rueda: 17 archivos). 7 pruebas; vista en Chrome en local: 15 imágenes cargadas, sin desborde ni errores.
   - **Publicado (30 dic. 2026):** push de `97939f7`; en Render, `/guia-programa`, su hoja de estilos y las 15 imágenes dan 200 con `X-Robots-Tag: noindex, nofollow`; `/documents` sin sesión 401; salir de la carpeta de la guía da 404. El desarrollador puso `DESKTOP_GUIDE_URL`: la entrada del programa sin versión da 426 con el enlace a la guía. `DESKTOP_MIN_VERSION` sigue en 0.0.0 hasta la entrega. Cambio de claves: no se hace (decisión del desarrollador, 30 dic. 2026). Instalador vigente: huella `ee2f7fe4…`, del código de `97939f7`.
   - **Primera prueba contra Render (30 dic. 2026, el desarrollador a mano en su PC; comprobado por Claude en el registro, solo lectura):** instalador `ee2f7fe4…` instalado; «Comprobar instalación» todo «Bien» y sin ventanas negras (dicho por el desarrollador); entrada con `usernormal` (`login` tipo `desktop`, equipo de desarrollo, sesión 20); *El oficio de sociólogo* → «ya está en tu biblioteca como DOC-064», sin procesar ni subir (sin `document_uploaded`); «Cerrar sesión en este PC» → `logout` de la sesión 20, que ya no está entre los accesos activos. «Windows protegió su PC» no se vio (el instalador se armó en ese PC). Cuenta del cliente `luis.caicedo` creada por el desarrollador (30 dic. 2026, 01:47), sin estrenar.
   - **Primera subida real con el programa (30 dic. 2026, el desarrollador a mano; comprobado por Claude en solo lectura):**
     - documento: **DOC-016, Decreto 2343 de 1980** (ficha de la matriz), descargado con permiso del desarrollador del sitio del MEN (`mineducacion.gov.co/1780/articles-103244_archivo_pdf.pdf`), guardado como `fixtures/Decreto_2343_de_1980_MEN.pdf` (53.817 bytes, SHA-256 `24b7372b…2d2e1db2`). Es una transcripción con capa de texto (2 páginas, sin imágenes): **no prueba el OCR**;
     - registro: `document_uploaded` de `usernormal` con `via: desktop`, ficha (título, autores, año, institución), 2 páginas y 9 fragmentos; después, `pdf_link` de DOC-016 desde la web;
     - base: ficha guardada; procesador 0.7.1, esquema 1.3; las 2 páginas con capa de texto y página impresa nula por verificar (correcto: el decreto no tiene números de página); el contador DOC sigue en 64 (el DOC_ID escrito a mano no gasta número); 2 documentos (DOC-016 y DOC-064); 22,9 MB (4,6 %);
     - B2: `original.pdf` 53.817 bytes (descargado por enlace firmado: misma huella que el archivo del MEN) y `procesado.json.gz` 7.673 bytes;
     - `search()` en DOC-016: «exámenes de estado» 8 resultados, la frase «niveles mínimos de aptitudes» 1 (artículo 1.º, PDF 1), «ICFES» 5; `verify()` del artículo 1.º bien escrito: «coincide», 98,6 % (el propio documento dice «ecuación superior»).
   - **Al terminar:** base desechable sin los documentos de prueba del Sandbox (quedan los dos libros de pruebas anteriores), API de prueba y PostgreSQL detenidos, firewall con las mismas 2.066 reglas que antes (ninguna creada) y sin redirecciones de puertos en el PC. En el Sandbox quedan el instalador, los PDF de prueba, Visual C++ 14.52 y las redirecciones de puertos internas; todo se borra al cerrarlo.

**Tarea futura, baja prioridad (decisión del 29 dic. 2026; no implementada):** archivos huérfanos en B2. Un envío abandonado no deja nada en la base (el DOC_ID se asigna solo al terminar la carga, y pedir los enlaces de subida no guarda nada), pero puede dejar el PDF o el JSON subidos en `docs/<sha256>/`. Falta una limpieza que encuentre en B2 los archivos sin documento en la base y los borre pasado un tiempo, con registro.

**Licencias del instalador (verificadas el 29 dic. 2026, páginas oficiales):**
- **PyInstaller:** GPL-2.0 con una excepción que permite distribuir el programa empaquetado con cualquier licencia, cumpliendo las de sus dependencias. No obliga a incluir su licencia ni a darle crédito. Algunos archivos son Apache-2.0.
- **Inno Setup** (para hacer el instalador): uso gratis, también comercial. Sus condiciones son para quien redistribuye Inno Setup, no para el instalador que se hace con él.
- **Tesseract** y **tessdata_fast:** Apache-2.0. Al distribuirlos hay que entregar una copia de la licencia y conservar los avisos.
- **No leídas** (la página no cargó): Leptonica y Nuitka. La página de UB Mannheim no dice la licencia de su instalador, qué incluye ni si se instala sin administrador; remite a `github.com/stweil/tesseract/wiki`.
- **Qué necesita Tesseract para ir dentro del instalador (medido en este PC, tabla de importaciones de `tesseract.exe` y sus DLL, versión 5.4.0 de UB Mannheim):** 27 archivos, 121,4 MB (101,5 MB son `libtesseract-5.dll`). Las herramientas de entrenamiento y sus DLL (pango, cairo, glib…) no hacen falta. La carpeta instalada solo trae la licencia de Tesseract, no las de las 26 DLL.
- **Licencias de los 27 archivos (verificadas el 29 dic. 2026 en el archivo de licencia de cada proyecto, salvo lo marcado):**

  | Archivo(s) | Proyecto | Licencia | Al distribuir el binario |
  |---|---|---|---|
  | `tesseract.exe`, `libtesseract-5.dll` | Tesseract | Apache-2.0 | copia de la licencia y avisos |
  | `libleptonica-6.dll` | Leptonica | BSD de 2 cláusulas | reproducir el aviso |
  | `libarchive-13.dll` | libarchive | BSD de 2 cláusulas (algunos archivos con otras permisivas) | reproducir el aviso |
  | `libb2-1.dll` | BLAKE2 libb2 | CC0-1.0 | nada |
  | `libbz2-1.dll` | bzip2 | «BSD-style» según su página; **texto de la licencia no leído** | no verificado |
  | `libcrypto-3-x64.dll` | OpenSSL 3 | Apache-2.0 | copia de la licencia |
  | `libdeflate.dll`, `libexpat-1.dll`, `libgif-7.dll` | libdeflate, Expat, giflib | MIT | incluir el aviso |
  | `libgcc_s_seh-1.dll`, `libstdc++-6.dll` | GCC | GPL-3.0 con la excepción de bibliotecas de GCC 3.1 (permite programas no GPL) | nada; **no verificado que esas DLL lleven el aviso de la excepción** |
  | `libiconv-2.dll` | GNU libiconv | LGPL (versión no dicha en su página) | licencia y DLL reemplazable |
  | **`libjbig-0.dll`** | **JBIG-KIT** | **GPL (2.0 según MSYS2)** | **código fuente** |
  | `libjpeg-8.dll` | libjpeg-turbo | IJG + BSD de 3 cláusulas + zlib | decir en la documentación que se basa en el trabajo del Independent JPEG Group |
  | `libLerc.dll` | LERC | Apache-2.0 | copia de la licencia |
  | `liblz4.dll`, `libopenjp2-7.dll` | lz4, OpenJPEG | BSD de 2 cláusulas | reproducir el aviso |
  | `liblzma-5.dll` | xz | 0BSD | nada |
  | `libpng16-16.dll` | libpng | libpng-2.0 | nada |
  | `libwebp-7.dll`, `libwebpmux-3.dll`, `libsharpyuv-0.dll` | libwebp | BSD de 3 cláusulas (archivo del repositorio; no dice nada aparte de sharpyuv ni webpmux) | reproducir el aviso |
  | `libtiff-6.dll` | libtiff | **no leído** (la página no cargó); MSYS2 la declara MIT y conda-forge HPND | no verificado |
  | `libwinpthread-1.dll` | mingw-w64 winpthreads | MIT + BSD de 3 cláusulas | incluir los avisos |
  | `libzstd.dll` | zstd | BSD de 3 cláusulas | reproducir el aviso |
  | `zlib1.dll` | zlib | zlib | nada |
  | datos `spa`, `eng`, `fra`, `osd` | tessdata_fast | Apache-2.0 | copia de la licencia |

- **`libjbig` está de verdad entre los 27 (verificado):** la carga `libtiff-6.dll` al arrancar, así que sin ella Tesseract no abre. Viene de MSYS2: su `libtiff` 4.7.2 depende de `jbigkit` 2.2 (GPL-2.0). JBIG-KIT ofrece además una licencia comercial; sus patentes vencieron en 2012.
- **Compilación sin `libjbig` (candidata; probada en la tarea 0):** conda-forge tiene Tesseract 5.5.6 para Windows de 64 bits (compilado con MSVC). En sus metadatos (`api.anaconda.org`), ni `tesseract` (Apache-2.0, 179 MB) ni `leptonica` 1.87.0, `libtiff` 4.7.2 (HPND) o `libarchive` 3.8.12 dependen de `jbig`. Falta: revisar las 19 dependencias restantes (curl, libxml2, openssl…), comprobar las DLL que de verdad carga y que el OCR dé lo mismo que la versión 5.4.0 actual.

**Contexto (28–29 dic. 2026):**
- El cliente pidió con urgencia poder subir él mismo sus documentos.
- **Eligió el «nivel básico» de la comparativa de costos (unos USD 14,50 al mes):**
  - **Render Starter** (siempre encendido, 0,5 CPU, 512 MB);
    - **Contratado el 30 dic. 2026** por el desarrollador, con su tarjeta (la titularidad con el cliente sigue pendiente, §10). Render cobró 1 USD al agregar la tarjeta (causa no verificada; probablemente una comprobación de la tarjeta). Comprobado desde fuera, sin sesión: `/health` 200 (`database: ok`), `/` 200, `/documents` y `/sources/search` 401. **No verificado desde fuera:** el tipo de instancia ni que ya no se apague. La base de Render (Basic-256mb) **no se creó todavía**: se crea con el plan de la mudanza.
  - **Render Postgres Basic-256mb con 5 GB**, que supone **mudar la base de Supabase a Render**. Es un paso aparte, con su propio plan, **después de la carga**.
  - El pago lo hacen el desarrollador o el cliente en el panel de Render.
- **Cuenta propia del cliente**, decidida el 29 dic. 2026: usuario `luis.caicedo`.
  - La contraseña la escoge el desarrollador y la crea con `crear-usuario`; no debe salir del nombre.
  - `investigador` queda con las pruebas del desarrollador.

**Plan anterior (subida desde la web; aprobado el 29 dic. 2026 y reemplazado el mismo día):**
- Ficha corta: título, autores, año, institución y DOC_ID si ya está en la matriz.
- El navegador sube el PDF directo a B2 con un enlace firmado.
- El servidor procesa en segundo plano, con el código del procesador, uno por vez y en un proceso aparte.
- **Sin OCR en el servidor:** las páginas escaneadas quedan «pendiente de OCR», sin texto y con página impresa nula. Se completan en el PC con `procesar` y `subir --reemplazar`.
- Fuera de este paso, cada uno con su plan:
  - el OCR en el servidor;
  - editar la ficha de los documentos ya cargados (DOC-064 no tiene título);
  - la mudanza de la base;
  - las fuentes institucionales y las redes sociales.

**Tareas**
0. ~~Verificar memoria, CORS de B2, Render y licencias.~~ Hecha (29 dic. 2026).
   - **Memoria (medida en Windows; en Linux puede variar).** Cada documento en un proceso nuevo, sin caché:

     | Documento | Páginas | Sin OCR: tiempo / memoria máx. | Con OCR de sus páginas en blanco: tiempo / memoria máx. |
     |---|---|---|---|
     | *Biblioteca* | 1.051 | 10,9 s / 118 MB | 27,1 s / 212 MB (21 OCR) |
     | *History* | 604 | 9,6 s / 113 MB | 15,5 s / 143 MB (12 OCR) |
     | *El oficio* | 373 | 3,8 s / 72 MB | 7,9 s / 95 MB (8 OCR) |
     | Informe del MEN | 165 | — | 1,9 s / 56 MB (0 OCR) |

     - La API sola, con boto3 y el procesador importados: unos 90 MB.
     - **Sin OCR caben de sobra en 512 MB:** unos 90 MB de la API más unos 120 MB del proceso aparte.
     - JSON comprimido: 0,6–3,2 MB.
   - **OCR en el servidor (para decidir después; estimación, no medido en Render):**
     - medido en este PC: 2–3 s por página, igual con un solo hilo (`OMP_THREAD_LIMIT=1`);
     - Tesseract usa hasta unos 120 MB por página, aparte de Python;
     - con 0,5 CPU calculo el doble, así que 800 páginas tardarían alrededor de 1 h;
     - memoria total estimada de unos 400 MB de 512: justo.
     - Además, el entorno nativo de Render no trae Tesseract. La documentación remite a Docker para «OS-level packages». Según la documentación, el entorno de un servicio existente se puede cambiar.
   - **Render** (documentación oficial, 29 dic. 2026):
     - «0.5c-512mb» a 7 USD al mes;
     - no se dice el tamaño del disco temporal, ni si un servicio web puede lanzar procesos hijos, ni el tiempo máximo de una petición, ni qué pasa al pasarse de memoria.
     - Hay que agregar `pip install ./procesador` a la compilación (pypdfium2 y pytesseract, ya revisados; **sin dependencias nuevas**).
   - **B2:**
     - el bucket **no tiene CORS** (`NoSuchCorsConfiguration`; una petición previa de prueba con PUT da 403 «CORS is not enabled»). El navegador no puede subir hasta que se agregue una regla.
     - La documentación lista la operación «S3 Put Object» para CORS. No dice qué permite el panel web: su guía da 404, y la de la línea de comandos solo trae un ejemplo de descarga.
     - **Hallazgo de seguridad:** la clave del `.env` local está limitada a `docs/`, pero **no a un bucket**, y tiene permisos de cuenta (`writeKeys`, `deleteKeys`, `deleteBuckets`, `writeBuckets`…), según `b2_authorize_account`. No es la clave maestra. No se sabe si la de Render es la misma. Recomendación: una clave nueva limitada al bucket `investigacion-docs` y a `docs/`, con solo `listFiles`, `readFiles`, `writeFiles` y `deleteFiles`, en el `.env` y en Render, y borrar la actual.
     - Con los topes en 0 USD, cada PDF que el servidor descarga para procesarlo gasta del cupo diario de 1 GB.

## 21. Fase 2, cuarto paso — Fuentes institucionales y prensa (plan aprobado el 30 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Pedido del cliente (30 dic. 2026):**
- **Primero:** BID, MEN, ICFES, DNP, Archivo General de la Nación, FECODE, ASCUN; *El Espectador* y *El Tiempo*; *Semana*, *Semana Educación* y *Educación y Cultura* (FECODE); el **Archivo Central del MEN** (actas, normas, informes).
- **Después:** OCDE, LLECE, DANE, Archivo del Congreso, Fundación Empresarios por la Educación, Fedesarrollo, Mesa Permanente de Concertación con los Pueblos Indígenas, REDTTU, UNICEF y UNESCO.
- **Agregadas por el desarrollador:** SUIN-Juriscol, Gestor Normativo de Función Pública, Gaceta del Congreso, datos.gov.co y la prensa digitalizada de la Biblioteca Nacional.

**Caminos:**
- **A.** Consulta automática, solo con una vía permitida (API o catálogo abierto).
- **B.** Ya cubierta por otra fuente (OpenAlex, LA Referencia).
- **C.** «Buscar a mano»: enlace que abre la búsqueda del sitio con el tema escrito, en el navegador del investigador. Si el sitio no acepta el tema en el enlace, abre su buscador y lo dice.

**Reglas:**
- Lo que no se pudo leer en la página oficial se marca «no verificado».
- Si en el futuro se aprueba un buscador web (Tavily u otro), a la bandeja entran solo título, enlace, fuente, fecha y un fragmento corto; nunca el texto completo de un artículo, y menos si es de pago.

**Tareas:** 0) verificación; 1) «Buscar a mano» ampliado; 2) fuentes automáticas que pasen la verificación, una por una; 3) opcional: buscador web, decisión con los datos de la tarea 0; 4) prueba en Render y guía.

**Tarea 0 (30 dic. 2026), hecha.** Solo lectura de `robots.txt` y condiciones; sin búsquedas, salvo una petición por enlace del camino C donde el `robots.txt` lo permite, y las consultas de OpenAlex pedidas (costo 0,06 USD).

**Bloqueos (no se esquivan):**
- 403 a cualquier programa: publicaciones del BID, OCDE y LLECE.
- Cortan la conexión: SUIN-Juriscol y la página de condiciones de la UNESCO.
- No responden: Secretaría del Senado y la biblioteca técnica del DANE.
- Cierran el sitio a los programas de Anthropic: *El Tiempo* (ClaudeBot, Claude-Web, anthropic-ai), UNESCO y UNESDOC (ClaudeBot).
- Todo cerrado a cualquier programa: catálogo de la Biblioteca Nacional.

**Condiciones de uso leídas:**
- **Prohíben copiar o monitorizar con programas:**
  - DNP: «robots o spiders para copiar o monitorizar»;
  - Gestor Normativo de Función Pública: «proceso manual o automático para capturar, monitorizar… o copiar»;
  - *El Espectador*: prohíbe copiar, almacenar o retransmitir sin autorización;
  - Cámara: prohíbe reproducir; permite descargar para uso personal no comercial;
  - AGN: prohíbe reproducir o publicar sus contenidos;
  - UNICEF: prohíbe usar su material sin permiso escrito.
- **Permiten reutilizar:**
  - Fedesarrollo: consulta, descarga y reproducción con fines académicos, citando la fuente; comercial, con autorización;
  - datos.gov.co: uso libre, incluidas la extracción y la copia de los datos;
  - BID: copia no comercial citando la fuente (el bloqueo de bots sigue);
  - DNP: datos abiertos con CC BY 4.0.
- **No verificado** (no se pudieron leer): OCDE, UNESCO, *Semana* (su PDF está en un almacén que cierra el `robots.txt`), *El Tiempo*, SUIN, MEN (error 500 en su página de condiciones), ICFES, FECODE, ExE, MPC, REDTTU y ASCUN (no publican condiciones en la portada).

**Camino B, OpenAlex (medido con la clave):**
- **Totales:** OCDE como editorial, 123.401 trabajos; BID, solo la colección «IDB eBooks», 1.356; UNESCO como editorial, 2.517; UNICEF, 92 en sus colecciones.
- **Consultas:** «educación Colombia» / «calidad de la educación Colombia» / «education quality Colombia»:
  - OCDE editorial 205 / 135 / 1.589;
  - BID colección 210 / 184 / 250, y como institución autora 685 / 508 / 960;
  - UNESCO editorial 5 / 2 / 13, y como institución autora 240 / 165 / 404;
  - UNICEF colecciones 0 / 0 / 0, y como institución autora 51 / 34 / 248.
  - La búsqueda incluye el texto completo: el recuento no mide relevancia.
- **Documentos de la matriz (DOC-004 a DOC-013):**
  - casi todos están, pero en inglés o como reseñas, y muchas veces sin copia gratuita conocida;
  - no están las versiones en español del informe de la OCDE de 2016 ni del BID de 2024 (sí las inglesas);
  - Jomtien, Dakar e Incheon aparecen sobre todo como reproducciones en revistas.
- **Conclusión:** B ayuda con la OCDE, poco con el BID y casi nada con la UNESCO y UNICEF. Hace falta C.

**Camino C, enlaces comprobados (una petición, tema «calidad de la educación»):**
- **Abren con el tema escrito:**
  - ICFES, FECODE, Fundación ExE y ASCUN (`/?s=`);
  - Fedesarrollo (`/publicaciones?q=`);
  - MPC (`/?s=`);
  - Cámara (`/?s=`);
  - UNICEF Colombia (`/colombia/search?query=`);
  - datos.gov.co (`/browse?q=`);
  - microdatos del DANE (`/index.php/catalog?sk=`).
- **No se puede pasar el tema:** MEN (el buscador guarda el tema en una cookie).
- **Responden pero no se pudo comprobar el resultado** (se arma en el navegador): *Semana* (`/buscador/?query=`) y *El Espectador* (`/buscador/?q=`). Nota: el lector de `robots.txt` de Python solo leyó el primer grupo de *El Espectador*, que prohíbe `/buscador/` en el segundo; se hizo una petición allí. Desde entonces esas reglas se revisan a mano.
- **Sin comprobar** (el `robots.txt` lo impide o el sitio bloquea; los comprueba el desarrollador a mano, como la CEPAL): BID, OCDE, UNESCO y UNESDOC, LLECE, *El Tiempo*, AGN, REDTTU, repositorio de Fedesarrollo, DNP, SUIN, Gestor Normativo y Biblioteca Nacional. Senado (`leyes.senado.gov.co`): la dirección probada no da resultados.
- **No verificado:** dónde se consulta hoy la Gaceta del Congreso en la fuente oficial (la Imprenta Nacional muestra una página genérica y la Secretaría del Senado no respondió), y la colección de prensa digitalizada de la Biblioteca Nacional.

**Camino A, candidatos (sus API se verifican en la tarea 2):**
- datos.gov.co: catálogo de Socrata; las condiciones permiten la extracción.
- Microdatos del DANE (catálogo NADA, sin `robots.txt`).
- Repositorio de Fedesarrollo (DSpace; el `robots.txt` cierra `/search` pero no `/server/`).

**Archivo Central del MEN:** no hay consulta en línea. Los documentos internos del MEN citan el procedimiento GD-PR-07 (consulta y préstamo) y una sala de consulta. **No verificado:** cómo pedirlo hoy.

**Tavily** (`docs.tavily.com` y `tavily.com/terms` y `/privacy`; `tavily.com/legal/` está cerrado a los programas):
- **Costo:** 1.000 créditos al mes gratis, sin tarjeta; búsqueda básica 1 crédito, avanzada 2; los créditos vuelven el día 1.
- **Consultas:** cláusula 9.2, licencia «perpetua e irrevocable» para guardar y usar lo que se envía (consultas incluidas), para mejorar sus servicios e investigar mercados. Cláusula 6.5: lo que pasa por sus funciones de IA puede usarse para entrenar modelos. Cláusula 7: puede compartir las consultas con proveedores, incluidos índices web de terceros.
- **Uso:** cláusula 3.2, solo para fines internos.


**Cambio de plan (30 dic. 2026, decisión del desarrollador): Tavily entra.** El cliente acepta que las consultas puedan usarse para entrenar (lo confirma el desarrollador). Orden nuevo de tareas, que reemplaza el de arriba:
1. **Búsqueda web en «Buscar fuentes» con Tavily** (prioridad), limitada a los sitios de la tarea 0 en tres grupos, con Brave de respaldo.
2. **«Traer a mi biblioteca»:** descarga automática de las fuentes abiertas (respetando `robots.txt` y licencia); los sitios del camino C se abren en el navegador del investigador («Descárgalo en la carpeta Para mi biblioteca»); el programa del PC vigila `Descargas\Para mi biblioteca`. Cada una con su plan.
3. Más adelante: resúmenes con IA (Groq → OpenRouter → Gemini, planes gratuitos).
4. Más adelante, sin prisa: cosecha OAI-PMH (BID, SciELO Colombia, Redalyc, CLACSO, UNAL, UdeA, UPN) y Media Cloud para prensa.

**Tarea 1 — búsqueda web (plan aprobado el 30 dic. 2026).** Una consulta por grupo (3 créditos por búsqueda); solo en español por defecto, con una casilla de inglés apagada; contador del mes en pantalla; Brave programado pero inactivo sin clave.
- **Verificado en la documentación oficial (30 dic. 2026):**
  - **Tavily:** `include_domains` hasta 300 sitios (las reglas de subdominios y comodines no están escritas); básica 1 crédito, avanzada 2; `auto_parameters` cuesta 2 y puede pasar a avanzada (por eso va apagado); `max_results` hasta 20; 100 peticiones por minuto en el plan gratis; errores 432 (límite del plan), 433 (límite de pago por uso) y 429 (con `Retry-After`).
  - **Condiciones de Tavily:** no dan derecho expreso a guardar los resultados (cláusulas 2 y 6.4), así que **se muestran y no se guardan**; la cláusula 3.2 permite integrarlo en una aplicación para un cliente.
  - **Uso oficial:** `GET https://api.tavily.com/usage` (con la clave) da `account.plan_usage` y `account.plan_limit`; límite de 10 consultas cada 10 minutos. **No verificado:** si gasta créditos y en qué día empieza el ciclo de facturación.
  - **Brave Search API:** hasta 20 resultados; los sitios van como `site:` en la consulta (no está escrito cuántos admite); prohíbe guardar los resultados (3(b)(i)), entrenar con ellos y redistribuirlos; el precio no está claro (la página dice a la vez «hasta 20 USD gratis al mes» y «5 USD») y probablemente pide tarjeta.
- **Hecho (30 dic. 2026), en local y sin red:**
  - `api.sources.tavily`, `api.sources.brave`, `api.sources.web` (grupos, plataforma de cada resultado, Tavily con paso a Brave) y `api.sources.web_usage` (contador).
  - Grupos: `web_gov` (13 sitios), `web_org` (11) y `web_press` (3); prioridad del cliente: MEN, ICFES, DNP, AGN, BID, FECODE, ASCUN, *El Espectador*, *El Tiempo* y *Semana*. *Semana Educación* y *Educación y Cultura* entran por los sitios de *Semana* y FECODE (**no verificado** que Tavily las encuentre).
  - **La web solo se consulta si la petición nombra sus grupos en `source`** (gasta créditos); sin `source`, las cuatro fuentes académicas, como antes. La pantalla los envía marcados.
  - Cada resultado: título, enlace, fragmento de 300 caracteres como mucho, fecha y plataforma; acceso «Acceso no indicado por la fuente». **Nunca `raw_content`, `extract` ni `include_answer`, en ningún sitio** (más estricto que lo pedido: así no hay que decidir sitio por sitio).
  - Sin cupo (432/433) y sin Brave: «Se acabaron las búsquedas web de este mes; vuelven el 1.º», y las fuentes académicas siguen.
  - **Contador:** migración `0021_web_search_usage.sql` (tabla `admin.web_search_usage`: mes, proveedor y créditos; nunca la consulta; RLS y sin permisos para `anon` ni `authenticated`; solo agrega una tabla, no toca la regla de acciones del registro). **No aplicada en Supabase.** Mes de Colombia; se reinicia el día 1. Se usa la consulta oficial de Tavily (como mucho cada 5 min) y, entre consultas, los créditos propios, **sin bajar nunca de lo que contó el sistema** (corregido en la prueba real: el número oficial va atrasado); sin ella, el conteo propio contra `TAVILY_MONTHLY_CREDITS` (1.000).
  - Ruta `GET /sources/web` (grupos, sitios, uso y aviso de privacidad) y bloque `web` en `/sources/search`. Configuración: `TAVILY_API_KEY`, `BRAVE_API_KEY`, `TAVILY_MONTHLY_CREDITS` (en `.env.example`, sin valores).
  - Pantalla: «Web: sitios institucionales y prensa» con los tres grupos, «Buscar también en inglés en la web (gasta el doble)», créditos por búsqueda, cuántas quedan, aviso de privacidad y «Ver los sitios incluidos»; fragmento y fecha en cada tarjeta.
  - Pruebas: Tavily 33, Brave 14, grupos 17, contador 17, ruta web 13, configuración 3 nuevas, HTTP 2 nuevas y la de seguridad del almacenamiento con la tabla nueva; suite completa del backend 1.395 pasan, 4 omitidas (las opcionales); Vitest 227 en total; la interfaz compila. Guía de uso (apartado 8) y `docs/api.md`.
- **Prueba real con la clave (30 dic. 2026, desde este PC, funciones sin servidor ni base; 4 temas × 3 grupos + 2 casos = 14 consultas, 14 créditos):**
  - todas respondieron en 0,6–2,2 s, con 20 resultados cada una y 1 crédito (lo dice `usage.credits` de cada respuesta);
  - **subdominios:** `include_domains` con el dominio principal también trae sus subdominios (`snies.` y `saces.mineducacion.gov.co`, `publications.iadb.org`, `siteal.iiep.unesco.org`, `colombia2020.elespectador.com`, `blogs.eltiempo.com`); `platform` los muestra entre paréntesis y quita `www.`;
  - **«Semana Educación calidad de la educación»** en prensa: los 20 de *Semana*, casi todos de `semana.com/educacion/`. **«revista Educación y Cultura FECODE calidad»** en organismos: los 20 de FECODE, PDF de números de la revista (`Revista_Educacion_y_Cultura_No.92.pdf`…);
  - **por grupo** (resumen; clasificación de Claude por el título, **no revisada por el investigador**): gobierno, casi todo MEN, más ICFES («pruebas Saber»), Función Pública («evaluación docente», decretos) y Senado o Cámara; organismos, Fundación ExE, Fedesarrollo, OCDE, UNESCO, BID, UNICEF y ASCUN («acreditación», 12 de 20); prensa, repartida entre los tres medios;
  - **fecha:** casi siempre en prensa (15–20 de 20), poco en gobierno (0–7) y organismos (0–9);
  - **calidad de los datos, visto:** a veces el título es la dirección del PDF (FECODE, Fundación ExE, Fedesarrollo); uno era «500 Internal Server Error» (*El Tiempo*); uno llega con letras perdidas en la propia fuente («Cul es la razn…», MEN); el MEN devuelve versiones para imprimir (`w3-printer-…`). Se muestran como vienen;
  - **uso oficial atrasado:** `GET /usage` seguía en `plan_usage: 0` minutos después de gastar los 14 créditos (al menos 4). **Corregido:** el contador nunca baja de lo que contó el sistema (con prueba). **No verificado:** cuánto tarda Tavily en actualizarlo, y si `/usage` gasta créditos (con el número en 0 no se puede saber).
- **0021 aplicada en Supabase (30 dic. 2026, con confirmación del desarrollador):** antes, en solo lectura, última migración 0020 y sin la tabla. `migrar` la aplicó sin errores; repetirlo no cambia nada. Después, en solo lectura: `admin.web_search_usage` con RLS y sin políticas, 0 filas; `anon` y `authenticated` sin permisos sobre ella ni USAGE en `admin`; la regla de acciones sigue con 26; 22,9 MB.
- **Push de `d5f6b6b`, `5c582f0`, `bd2b5c0` y `21a7184` (30 dic. 2026):** Render publicó en ~75 s; sirve el mismo paquete que la compilación local (`index-DxkgBRk2.js`). `/health` 200 (`database: ok`); `/sources/web`, `/sources/search` y `/documents` sin sesión, 401.
- **Pendiente:**
  - ~~probar en Render con sesión~~: **hecho por el desarrollador (30 dic. 2026)**, «la búsqueda web funciona» en la interfaz publicada. Los 14 créditos de la prueba real no pasaron por la base: el contador del sistema arrancó en 0 hasta que el número oficial de Tavily se ponga al día;
  - **para cuando se active Brave:** su cláusula 4(c) exige que los usuarios finales acepten unas condiciones por escrito; la web tendrá que pedir aceptarlas la primera vez.

## 22. Interfaz reorganizada y celular (plan aprobado el 30 dic. 2026)

Pedido del desarrollador antes de la entrega a Luis: interfaz más ordenada y que funcione en el celular. Refinamiento, no rediseño: mismos colores, letras y marcas de confianza.

**Hecho (30 dic. 2026), en local:**
- **Navegación:** pestañas en dos grupos con su nombre («En mi biblioteca»: Mi biblioteca, Buscar, Verificar cita, Mis evidencias; «En internet»: Buscar fuentes, Vocabulario), fijas arriba al bajar por la página. Cada sección recuerda su posición en la página al volver a ella.
- **Hasta 900 px** (tableta y celular): una barra fija con el nombre de la sección y el botón **«Menú»** (icono SVG de tres líneas + texto, `aria-expanded`, `aria-controls`). El menú es un desplegable, no un modal: secciones agrupadas, usuario y «Cerrar sesión»; se cierra al elegir (el foco queda en «Menú»), con Escape (el foco vuelve a «Menú») y al tocar fuera. Solo se dibuja abierto.
- **Encabezado igual en cada sección** (`SectionHead`, en `parts.tsx`): título y una línea que dice para qué sirve, fuera de los recuadros.
- **Mi biblioteca:** filtro «Filtrar por título, autor o DOC_ID» (todas las palabras, sin tildes ni mayúsculas, con `normText`; «Se muestran N de M documentos.» o «Ningún documento coincide con «…».»). En pantalla ancha la lista se desplaza sola junto a la ficha.
- **Lista o detalle, uno a la vez hasta 760 px** (Mi biblioteca y Mis evidencias): al elegir, el foco va a «Volver a la lista»; al volver, al elemento que estaba abierto (`isNarrow()` en `layout.ts`, con `matchMedia`; sin él, pantalla ancha).
- **Buscar y Buscar fuentes:** las opciones van en un recuadro «Opciones de búsqueda» con un resumen de lo activo («con sinónimos · con aproximada · en todos los documentos»; «4 fuentes · web: 3 grupos · también en inglés»). Abierto en pantalla ancha y cerrado en el celular; se abre solo si falta elegir una fuente. En el celular, la consulta y el botón de «Buscar» van en una línea.
- **Vocabulario:** dos pestañas («Glosario español–inglés» y «Sinónimos históricos»; patrón de pestañas con flechas, Inicio y Fin). Las dos quedan montadas: cambiar de pestaña no pierde lo escrito.
- Texto de la biblioteca vacía: dice que los documentos se suben con el programa «Enviar a mi biblioteca» (antes, «el procesador»).
- **Corregido al comprobar:** en tableta la ficha se salía de su columna (la columna del detalle crecía con el contenido); ahora `.detail-column` usa `minmax(0, 1fr)`.
- **Pruebas:** 17 nuevas de Vitest (244 en total, con las de los grupos, el menú, el filtro, «Volver a la lista», las opciones y las pestañas); `tsc` y `npm run build` sin errores. Guía de uso: apartados 1, 2, 3 y 9.
- **Comprobado en Chrome** (pila local desechable): a 1360 px y, con marcos sin las cabeceras de marco (proxy local, el producto no cambia), a 390 y 768 px: menú, ficha con «Volver a la lista», Buscar, Buscar fuentes, Vocabulario y Mis evidencias, sin desborde horizontal; pestañas fijas y posición recordada; consola sin errores.
- **Publicado (30 dic. 2026):** push de `61ef502`, `5a2a9ba` y `6fa7aea`; Render sirve el mismo paquete que la compilación local (`index-DHaKRsb9.js`); `/health` 200 (`database: ok`); `/documents`, `/sources/search` y `/glossary` sin sesión, 401.
- **Comprobado por el desarrollador en su celular** (30 dic. 2026), en Render con sesión: «funciona».
- **No verificado:** en Edge.

## 23. Paso 5 — Exportar a la matriz (plan aprobado el 30 dic. 2026)

Si algo aquí contradice una sección anterior, manda esta sección.

**Alcance:** botón «Exportar a mi matriz» en «Mis evidencias». Genera un **.xlsx aparte** (nunca la matriz) con las filas para pegar en las hojas 01 y 09 de la matriz del investigador, con **Pegado especial → Valores + Saltar blancos**. La migración 0022 va antes que «Traer a mi biblioteca», que pasa a la **0023**.

**Datos de la matriz que el sistema respeta** (revisados el 30 dic. 2026 en solo lectura; la huella del archivo no cambió):
- **Hoja 09:** encabezados en la fila 3, columnas A–Q, vacía de datos. La columna C («Documento») tiene en las filas 4–803 la fórmula `=IF($B4="","",VLOOKUP($B4,'01 Matriz Maestra'!$A$4:$D$500,4,FALSE))`.
  - **Límites:** la fórmula de «Documento» llega hasta la **fila 803**, y el VLOOKUP busca el DOC_ID solo hasta la **fila 500 de la hoja 01**. Las listas desplegables de la hoja 01 también llegan a la 500. **El sistema avisa cuando se acercan esos límites:** desde 50 filas antes. La fila se estima con los contadores: la de EVID-N es N + 3 y la de DOC-N, N + 3.
  - Listas desplegables (extensión x14, bien alineadas): B y L → DOC_ID de la hoja 01; E, F, J, K, M, N y O → hojas 12 y 02.
- **Hoja 01:** 63 DOC_ID (filas 4–66). La fórmula de «Avance de codificación (%)» (columna AP) solo está en las filas 4–66.
- openpyxl avisa al abrir la matriz que descarta las listas y el formato condicional guardados como extensión, y no ve ninguna lista en la hoja 09. Por eso:
  - **el sistema nunca guarda la matriz, ni una copia de ella, con openpyxl**;
  - las pruebas de valores válidos leen las listas de la **hoja 12** directamente, no las listas de la hoja 09.

**Decisiones (30 dic. 2026)**
- **El archivo** (`api.export`, openpyxl, un libro nuevo en memoria) tiene estas hojas:
  1. **«Cómo pegar»**, con los pasos:
     - pegar primero la hoja 01;
     - en las filas nuevas de la hoja 01, arrastrar la fórmula de «Avance (%)» (columna AP) desde la fila de arriba;
     - pegar las evidencias nuevas al final de la hoja 09;
     - para las evidencias que cambiaron, buscar su EVID_ID con Ctrl+B y pegar encima de esa fila;
     - qué hacer con las descartadas.
  2. **«Para la hoja 01»:** fichas de los documentos nuevos, columnas A–I igual que la hoja 01. «N° categoría» y «AG_ID productor» van sin valor.
  3. **«Para la hoja 09 (nuevas)»** y **«Para la hoja 09 (cambiaron)»:** columnas A–Q igual que la hoja 09.
  4. **«Descartadas»:** solo informativa, con EVID_ID, fecha y motivo del descarte.
- **Reglas de las celdas:**
  - **La columna C y cualquier campo sin dato quedan sin valor (None), nunca `""`**, para que «Saltar blancos» no pise la fórmula. Hay una prueba sobre el archivo generado.
  - **Las fechas van como fecha real** (no texto), con formato `aaaa-mm-dd`.
  - **Los textos que empiezan con `=`, `-`, `+` o `@` se guardan como texto** (tipo cadena y prefijo de comilla), nunca como fórmula.
  - Se quitan los caracteres de control que Excel no admite.
  - «Observaciones» lleva solo lo que escribió el investigador.
- **Qué va en el archivo:**
  - evidencias activas sin exportar (`exported_at` vacío);
  - evidencias activas que cambiaron después de exportarse (`updated_at > exported_at`; incluye las restauradas);
  - fichas de documentos **nuevos**, cuyo DOC_ID lo asignó el sistema, todavía sin exportar.
- **Exportada solo al pulsar «Ya las pegué en mi matriz».** Descargar el archivo no marca nada.
  - El servidor marca solo lo que iba en el archivo, y solo si no cambió desde entonces: la lista con su `updated_at` viaja de la pantalla al archivo y a la confirmación.
  - Lo que cambió entre la descarga y la confirmación queda pendiente, y se avisa.
- **Descartadas después de exportarse:** el aviso sigue hasta que el investigador pulsa **«Ya actualicé mi matriz»** (`evidences.discard_ack_at`). Si la vuelven a descartar después, el aviso vuelve.
- **Registro de acciones:** `matrix_exported` (descarga del archivo), `matrix_pasted` («Ya las pegué») y `matrix_discards_acknowledged` («Ya actualicé»). Solo guardan recuentos y EVID_ID/DOC_ID, nunca citas ni valores.
- **Migración `0022_matrix_export.sql`:**
  - `documents.doc_id_assigned`: verdadero si el sistema asignó el DOC_ID (documento nuevo, falta en la hoja 01), falso si se escribió a mano (ya está en la matriz). Lo fija la base al insertar.
  - **Relleno de los documentos existentes:** DOC-001 … DOC-063 → falso y mayor → verdadero. Es la regla de la matriz de hoy; el registro de la subida no guarda ese dato. Se muestra el resultado antes de aplicarla.
  - `documents.form_exported_at` y `evidences.discard_ack_at`.
  - `evidences_export_warnings` tiene en cuenta el «Ya actualicé».
  - `audit_log_action_check` = la lista de 0021 más las 3 acciones nuevas. **Antes de aplicarla en Supabase se muestra la comparación.**
- **Rutas** (solo sesión web): `GET /export/matrix` (resumen), `POST /export/matrix/file` (el .xlsx), `POST /export/matrix/confirm` y `POST /export/matrix/discards/ack`.
- **Pantalla:** el orden es documentos nuevos que faltan en la hoja 01, evidencias nuevas, evidencias que cambiaron, descartadas después de exportarse y avisos de los límites. Luego van «Descargar el archivo para Excel», «Cómo pegar» y «Ya las pegué en mi matriz».
- **Fuera:** fichas editadas después de exportarse (no se siguen en este paso), leer o escribir la matriz del investigador, el orden de las columnas analíticas de la hoja 01.
- **Prueba manual del desarrollador:** con una **copia** de la matriz en Excel, siguiendo una lista de comprobación. Claude no maneja Excel ni el escritorio.

**Tareas**
1. Migración 0022 y pruebas (lista de acciones, relleno y `doc_id_assigned` al insertar).
2. `api.export`: generador del .xlsx y consultas (pruebas primero, incluidas las de las condiciones 1–3 con la hoja 12 real).
3. Rutas, con pruebas (401, 403, marcar solo lo confirmado, «Ya actualicé» con registro).
4. Pantalla en «Mis evidencias» (Vitest) y comprobación en Chrome en local.
5. Guía de uso, `docs/api.md`, lista de comprobación para Excel; 0022 en Supabase con confirmación.

**Hecho (30 dic. 2026), en local; 0022 no está aplicada en Supabase**
- **Migración `0022_matrix_export.sql`** (tarea 1):
  - `documents.doc_id_assigned` (NOT NULL, lo fija `documents_assign_doc_id` al insertar) y `documents.form_exported_at`;
  - `evidences.discard_ack_at`;
  - `evidences_active` y `evidences_export_warnings` rehechas (esta última respeta el «Ya actualicé»);
  - `audit_log_action_check` = las 26 de 0021 más las 3 nuevas.
  - `discard_evidence` usa `clock_timestamp()`: el «Ya actualicé» también, para que en la misma transacción no quede antes del descarte.
  - Pruebas: 5 (`test_export_0022_db.py`).
- **Comparación con Supabase (solo lectura, 30 dic. 2026):**
  - última migración 0021;
  - la lista actual (26) es exactamente el comienzo de la nueva (29), en el mismo orden; se agregan `matrix_exported`, `matrix_pasted` y `matrix_discards_acknowledged`; no se quita ni se repite ninguna; las acciones usadas en el registro siguen permitidas;
  - ninguna de las columnas nuevas existe;
  - relleno: **DOC-016 → falso** (escrito a mano, subido con el programa del PC) y **DOC-064 → verdadero** (asignado por el sistema); DOC-064 no tiene título, así que la exportación avisará;
  - 0 evidencias; contadores DOC 64 y EVID 0; 22 MB.
- **`api.export`** (tarea 2): `build_workbook` (puro), `limit_warnings`, `pending`, `export_file`, `confirm`, `acknowledge_discards`.
  - Una ficha nueva sin título da aviso («edita su ficha en Mi biblioteca»); no se rellena con el nombre del archivo.
  - El archivo trae solo lo del `snapshot`; si algo cambió, 409 sin archivo.
  - Pruebas: 23 unitarias (`test_export_xlsx.py`), con las de las condiciones:
    - C y los campos vacíos ni siquiera existen en el XML;
    - fecha real `yyyy-mm-dd`;
    - `=`, `-`, `+` y `@` como texto con prefijo de comilla y sin `<f>`;
    - caracteres de control quitados.
  - **Con la matriz real** (solo lectura, misma huella al terminar):
    - los encabezados A–Q de la hoja 09 y A–I de la hoja 01 coinciden;
    - las listas del sistema son las de la hoja 12, leídas por su identificador de la fila 1 (`EstatutoEvidencia`, `FuentePrimaria`, `EstatusVerificacion`, `FuerzaSustentacion`, `Hipotesis`, `RiesgoEpistemologico`);
    - todo valor de lista del archivo está en la hoja 12.
  - Dos pruebas vigilan que `api.export` no abra libros del disco y que el lector de la matriz no guarde.
- **Rutas** (tarea 3) en `api.web.export`. Pruebas: 13 (`test_web_export_db.py`):
  - 401 y 403;
  - descargar no marca nada;
  - 409;
  - confirmar marca solo lo que no cambió y no marca dos veces;
  - editada después de exportarse → «cambiaron»;
  - descartada después de exportarse hasta «Ya actualicé», con registro sin el motivo;
  - un «Ya actualicé» con una fecha de descarte vieja no se aplica.
- **Pantalla** (tarea 4):
  - `ExportMatrix.tsx`, abierta con «Exportar a mi matriz» al final de los filtros de «Mis evidencias»;
  - «Ya las pegué» solo después de descargar, con confirmación en la misma pantalla (el foco va a «Todavía no»);
  - «Actualizar la lista» tras un 409;
  - `api.download` (POST que devuelve un archivo, sin reintentos).
  - Vitest: 8 nuevas (252 en total); `tsc` y la compilación sin errores.
  - **Comprobado en Chrome** (pila local desechable, evidencias de prueba sembradas): las cuatro listas, el aviso de límite (sale porque los DOC_ID de prueba son 901 y 902), la descarga con su nombre (interceptada en la página, sin guardar el archivo en el PC), confirmar → «Listo: 3 evidencias quedaron marcadas como exportadas.», «Ya actualicé» → «No hay nada pendiente»; consola sin errores.
  - **No verificado:** la descarga real en el navegador (con la CSP, `fetch` de un `blob:` se bloquea; un enlace de descarga debería funcionar) y la ventana estrecha.
- **Guía de uso:** apartado 7, «Exportar a mi matriz». `docs/api.md` (rutas). Lista de comprobación de Excel para el desarrollador: `docs/prueba_excel_matriz.md`.
