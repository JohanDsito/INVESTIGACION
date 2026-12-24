# API — tiempos medidos en Render (Paso API, tarea 4)

Medición del 23 dic. 2026. La API completa (rutas, cuentas, despliegue) se documenta en la
tarea 7; aquí van los tiempos y las decisiones que salieron de ellos.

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
   relevancia**, por documento y página.
   - `ranked: false`, `order: "library"`, `order_label: "sin ordenar por relevancia (por
     documento y página)"` y `score: null` en cada resultado.
   - Un aviso sugiere añadir una palabra o elegir un documento: «"calidad" aparece en N
     fragmentos: demasiados para ordenarlos por relevancia, así que se muestran sin ordenar
     por relevancia (por documento y página). Añade otra palabra (p. ej.: calidad Banco
     Mundial) o elige un documento.»
   - El ejemplo va **sin comillas**: con comillas (rectas, curvas o latinas) la consulta sería
     una frase exacta.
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
- Con la API conectada a la base real (en la misma región): `/health` y una búsqueda sin
  documentos (la base real no tiene libros cargados).

# Almacenamiento de archivos (Paso API, tareas 5 y 6)

**Decisión del 24 dic. 2026 (opción c):** el código sirve para cualquier almacenamiento
compatible con S3 (`api.storage.S3Store`). **El proveedor y la titularidad de las cuentas están
por decidir con el cliente**: a nombre de quién quedan las cuentas y quién paga si se supera lo
gratis. Mientras tanto, las pruebas usan un almacén en memoria (`MemoryStore`) que imita los
enlaces firmados y su vencimiento.

## Rutas

- `GET /documents/{doc_id}/pdf`, solo con sesión web.
  - Devuelve `{"doc_id", "filename", "url", "expires_in": 300, "expires_at"}`. El enlace abre el
    PDF en el navegador (`inline`, con su nombre de archivo).
  - Responde 404 si el documento no existe o no tiene el PDF guardado, y 503 sin almacenamiento.
  - El registro de acciones anota `pdf_link` con quién, cuándo y `{"doc_id"}`, sin el enlace ni la
    firma (migración 0012).
- `POST /uploads` y `POST /uploads/{sha256}/complete`, con sesión web o token del procesador.
  Las usa `processor subir`; el detalle está en el README.
  - Los archivos van del PC al almacenamiento sin pasar por Render, con enlaces de subida que
    vencen en 1 hora.
  - Antes de cargar, la API comprueba que los dos archivos existan y midan lo declarado.
  - El registro anota `document_uploaded` o `document_replaced`, con `via: processor` o `web`.

## Configuración

`STORAGE_ENDPOINT`, `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY` y
`STORAGE_REGION` (opcional, `auto` por defecto). Van todas o ninguna; ver `.env.example`.

- boto3 se carga solo si el almacenamiento está configurado. Suma unos 22 MB de memoria de Python
  y 0,7 s la primera vez (medido en local con `tracemalloc`).
- Las claves solo las tiene la API (en Render). El procesador nunca las ve: sube con los enlaces
  firmados que le da la API.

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
- **Topes y avisos:** el panel tiene «Caps & Alerts», con topes por categoría (almacenamiento,
  descarga y operaciones de clase B y C). Avisan por correo o SMS al 75 % y al 100 % del tope.
  - Sin topes el uso (y el cobro) es ilimitado: hay que configurarlos a mano.
- **Contradicción a aclarar:** un artículo de ayuda habla de topes diarios gratis (1 GB de
  descarga al día y cupos de clase B y C), mientras la página de precios dice que esas
  operaciones son gratis. Puede depender de si la cuenta tiene medio de pago; no lo verifiqué.

**Foros (no oficial):** no busqué opiniones de usuarios sobre B2.

### Qué falta para la prueba real

Elegir el proveedor y la titularidad de la cuenta. Después:

1. Crear un bucket privado y una clave limitada a ese bucket.
2. Poner las variables `STORAGE_*` en `.env` y en Render.
3. Subir un documento de dominio público con `processor subir`.
4. Abrir el PDF por `GET /documents/{doc_id}/pdf` y comprobar que el enlace vence a los 5
   minutos y que sin firma no se puede leer.
5. Verificar con el proveedor elegido lo que solo se probó en memoria: que la descarga respeta el
   nombre del archivo (`response-content-disposition`) y que la subida exige el `Content-Type`
   firmado.
