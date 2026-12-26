# Guía: almacenamiento de los PDF en Backblaze B2

Para el desarrollador y, si crea la cuenta él mismo, para el investigador. Escrita el 24 dic. 2026
con la documentación oficial de Backblaze de esa fecha; los nombres de botones pueden cambiar.

**Decisión del 24 dic. 2026:** Backblaze B2, salvo que el cliente diga otra cosa. La cuenta se
crea **a nombre del cliente**, con acceso del desarrollador. **Pendiente: titularidad de las
cuentas por confirmar con el cliente.**

Qué se guarda allí: el PDF original y el JSON completo de cada documento
(`docs/<sha256>/original.pdf` y `docs/<sha256>/procesado.json.gz`). Los archivos van del PC al
almacenamiento sin pasar por Render, con enlaces firmados que da la API.

> **Regla:** si en cualquier paso Backblaze pide una tarjeta o un medio de pago, **detente y
> avisa**. Según su página de alta, la cuenta gratis no la pide.

## 0. Antes de empezar

- **Correo de la cuenta:** el del cliente. Los avisos de gasto llegan a ese correo, así que el
  cliente debe reenviarlos al desarrollador (o acordar quién los mira).
- **Acceso del desarrollador:** para que el sistema funcione basta la **clave limitada al bucket**
  (paso 3). Una cuenta de B2 tiene un solo inicio de sesión; no verifiqué si permite invitar a
  otros usuarios. Acordar con el cliente cómo entra el desarrollador al panel (por ejemplo, la
  contraseña guardada en un gestor de contraseñas compartido).
- Tener a mano un gestor de contraseñas o un lugar seguro para guardar la clave del paso 3: se
  muestra **una sola vez**.

## 1. Crear la cuenta (sin tarjeta)

1. Abrir <https://www.backblaze.com/sign-up/cloud-storage> (el enlace «Get started» de la
   página de B2 lleva al mismo sitio).
2. Escribir el correo y pulsar **Get started for free**.
3. Abrir el correo de verificación y pulsar el enlace **en el mismo navegador**. El enlace
   vence a los **15 minutos**.
4. Escribir y confirmar la contraseña (hasta 64 caracteres, sin espacios al principio ni al
   final). Guardarla en el gestor de contraseñas.
5. **Región: US East.** Es la de Reston, Virginia, la más cercana a Render (Virginia) y a
   Supabase (`us-east-1`).
   - **No se puede cambiar después**, y los datos no se pueden mover de región: habría que
     crear otra cuenta y volver a subir todo.
6. Aceptar los términos de servicio y pulsar **Create Account**.
7. Recomendado: activar la verificación en dos pasos, si el panel la ofrece en la configuración
   de la cuenta (no lo verifiqué en la documentación).

Si la cuenta ya existía para otro producto de Backblaze: **My Settings → Enabled Products →**
marcar **B2 Cloud Storage → OK**.

## 2. Crear el bucket privado

1. En el menú de la izquierda, **B2 Cloud Storage → Buckets → Create a Bucket**.
2. **Nombre:** por ejemplo `investigacion-docs-` seguido de algo propio (si el nombre ya está en
   uso, el panel avisa). Solo letras minúsculas, números y guiones.
3. **Files in Bucket are: Private.** Con «privado» nadie descarga sin autenticarse; el sistema
   da enlaces firmados que vencen en 5 minutos.
4. **Object Lock: desactivado** (el valor por defecto).
5. **Default Encryption:** dejar el valor por defecto. Cambiarlo no está probado con el sistema.
6. Pulsar **Create a Bucket**.
7. **Anotar el campo `Endpoint`** que aparece en la ficha del bucket, por ejemplo
   `s3.us-east-005.backblazeb2.com`. La parte entre `s3.` y `.backblazeb2.com` es el **código de
   región** (en el ejemplo, `us-east-005`). Anotar lo que muestre el panel: el número puede ser
   otro.
8. **Lifecycle Settings:** recomendado **Keep only the last version of the file**. Al reemplazar
   un documento se sube de nuevo con el mismo nombre; con el valor por defecto («Keep all
   versions») las versiones viejas se quedan y ocupan espacio. (Opción tomada de la ayuda de
   Backblaze; comprobar que aparece con ese nombre.)

No hace falta configurar CORS: el navegador abre el PDF con un enlace normal y el procesador sube
desde el PC, no desde una página web.

## 3. Crear la clave limitada a ese bucket

La clave maestra de la cuenta **no sirve** con la API compatible con S3, y tampoco se debe usar:
da acceso a todo.

1. **B2 Cloud Storage → Application Keys → Add a New Application Key.**
2. **Name of Key:** `investigacion-api` (letras, números y guiones).
3. **Allow access to Bucket(s):** el bucket del paso 2 (no «All»).
4. **Type of Access:** **Read and Write**.
5. **Allow List All Bucket Names:** sin marcar. El sistema no lista buckets. Si la prueba real
   fallara por esto, se marca.
6. **File name prefix:** `docs/`. Así la clave solo alcanza los archivos del sistema.
7. **Duration:** vacío (sin vencimiento; se revoca borrándola).
8. Pulsar **Create New Key**. Aparecen `keyID` y `applicationKey`.
   - **`applicationKey` se muestra una sola vez.** Copiarla directo al lugar seguro.
   - **No enviarla por correo ni por chat.** Va solo en el `.env` del PC de desarrollo y en las
     variables de entorno de Render.

Si la clave se filtra: borrarla (**Your Application Keys → Delete Key**), crear otra y cambiar
las variables.

## 4. Topes y avisos de gasto

Sin topes, el uso (y el cobro) de B2 **no tiene límite**. Con topes en todas las categorías, la
contradicción sobre los cupos diarios gratis (ver `docs/api.md`) no puede generar cobros
mayores que los topes.

**Cómo funcionan (documentación oficial):**

- Son topes **diarios en dólares**: cuánto se puede gastar al día en cada categoría. Los
  contadores vuelven a cero a las 00:00 GMT (19:00 en Colombia).
- Se pueden poner en **almacenamiento** y en las operaciones de **clase A, B y C**. La descarga
  aparece como categoría propia en la ayuda de Backblaze: si el panel la muestra, también se le
  pone tope.
- **La clase D no admite tope.** Solo la generan las notificaciones de eventos (Event
  Notifications), que el sistema no usa: **no activarlas**. Además, tiene 2.500 llamadas
  gratis al día.
- Los avisos llegan **por correo** al 75 % y al 100 % de cada tope, de forma automática.
- **Si se alcanza un tope, B2 bloquea esa operación hasta el día siguiente.** En el sistema,
  una subida o la apertura de un PDF daría error, y nada se cobra de más. (Las páginas oficiales
  de topes no lo describen; ver `docs/api.md`.)
- **Si una descarga o una subida falla sin explicación, lo primero que hay que revisar son los
  topes** y los correos de aviso.

**Lo que muestra el panel de una cuenta nueva sin tarjeta** (visto el 26 dic. 2026 en la cuenta
del proyecto; **corrige** la versión anterior de esta guía, que proponía topes de 0,01 USD):

| Categoría | Tope | Cupo gratis diario |
|---|---|---|
| Almacenamiento | 0,00 USD | 10 GB |
| Descarga | 0,00 USD | **1 GB al día** |
| Clase B (abrir un PDF, comprobar una subida) | — | **2.500 al día** |
| Clase C (listados, gestión de claves) | — | **2.500 al día** |

La clase A (subidas) no aparece: es gratis sin cupo.

- **Los topes vienen en 0 USD: dejarlos así.** Con 0 USD no se puede cobrar nada; lo que pasa
  del cupo gratis se bloquea hasta el día siguiente. Esto resuelve en la práctica la
  contradicción sobre los cupos diarios: sin tarjeta, rigen los cupos diarios.
- **No subirlos a 0,01 USD** (lo que proponía esta guía antes de ver el panel).
- Comprobar que los avisos van al correo correcto (casilla «Send alerts to»).

**Cuánto usa el sistema:**

- Los dos libros de prueba ocupan 9–10 MB cada uno (176 y 373 páginas), más su JSON comprimido.
  A ese ritmo, 10 GB alcanzan para varios cientos de documentos; un escaneo de 800 páginas puede
  pesar bastante más.
- Cada documento subido son 2 subidas (clase A) y 2 comprobaciones (clase B). Cada PDF abierto
  es 1 descarga (clase B) y su tamaño en descarga.
- **El límite que más se nota es la descarga: 1 GB al día**, unos 100 PDF de 10 MB. Un PDF
  grande (el de 800 páginas) gasta ese cupo mucho antes.

## 5. Datos que necesita el desarrollador

| Dato | Variable | Ejemplo |
|---|---|---|
| Endpoint del bucket, con `https://` | `STORAGE_ENDPOINT` | `https://s3.us-east-005.backblazeb2.com` |
| Código de región (del endpoint) | `STORAGE_REGION` | `us-east-005` |
| Nombre del bucket | `STORAGE_BUCKET` | `investigacion-docs-…` |
| `keyID` | `STORAGE_ACCESS_KEY_ID` | (no es secreto, pero tampoco se publica) |
| `applicationKey` | `STORAGE_SECRET_ACCESS_KEY` | **secreto** |

`STORAGE_REGION` es obligatoria con B2: el valor por defecto (`auto`) es el de Cloudflare R2.

## 6. Lo que hace el desarrollador después

1. ~~Migración 0012 en Supabase.~~ Aplicada el 24 dic. 2026.
2. ~~Prueba real~~ Hecha el 26 dic. 2026, con la API en el PC y una base desechable (sin gastar
   un DOC_ID de la base real). Resultados en `docs/api.md`. Para repetirla:
   `pytest tests/integration/test_storage_real_db.py --almacenamiento-real -s` (desde `backend/`,
   ~5 min). Borra del bucket lo que sube.
3. Las variables `STORAGE_*` en **Render** (Environment → Add Environment Variable), con los
   mismos valores que en el `.env`. Render vuelve a publicar el servicio al guardarlas.
