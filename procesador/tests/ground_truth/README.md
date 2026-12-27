# Tablas de referencia de páginas impresas

Una tabla por libro de prueba. **Solo contienen números y descripciones**, ningún texto de los libros.

| Tabla | Documento | Estado |
|---|---|---|
| `respuestas.csv` | *Respuestas* (Bourdieu y Wacquant) | Muestra verificada por el desarrollador. |
| `oficio.csv` | *El oficio de sociólogo* | Muestra verificada por el desarrollador. |
| `men.csv` | Informe de gestión 2020 del MEN (165 páginas) | **Todas las páginas**, sin número: el informe no tiene números de página visibles (lo confirmó el desarrollador el 27 dic. 2026). Prueba permanente: todas deben salir nulas. Las filas `TRAMPA` son los puntos de una lista y los números de fila de una tabla que antes salían como páginas seguras. |
| `restrepo.csv` | *Investigación en educación* (Restrepo, ICFES) | 12 filas, verificadas por el desarrollador (27 dic. 2026). En las PDF 2, 3 y 77 el número está solo en la capa de texto y no se ve impreso: la secuencia lo confirma (método `vecinas`). |
| `revista.csv` | *Educación y Cultura* n.º 146 | 15 filas, verificadas por el desarrollador (27 dic. 2026). Fila `TRAMPA` en la PDF 9: el pie dice «EDICIÓN 145 \| 7» (error de la revista); la página es la 7. |

| Columna | Significado |
|---|---|
| `pdf_page` | Página del archivo PDF (la primera es 1). |
| `printed_page` | Página impresa real del libro. **Vacía** si no se puede determinar con seguridad. Un valor "probable" anotado en `caso` es solo informativo: nunca es la respuesta esperada. |
| `numero_en_capa_texto` | Lo que la capa de texto del PDF dice en el encabezado o pie (puede estar mal por OCR). Vacío si no hay número. |
| `caso` | Por qué se eligió esta página. "TRAMPA" = el número del texto está mal y el sistema no debe creerle tal cual. |
| `estado` | `no_verificada` hasta que el desarrollador la confirme; luego `verificada`. |
| `metodo_verificacion` | Cómo se confirmó: `imagen` (se vio el número en la imagen de la página) o `vecinas` (se dedujo de las páginas vecinas). Vacío si no está verificada. |

## Escaneo real vs. PDF reconstruido

- **Escaneo real:** la imagen de la página es la foto del papel y la capa de texto es aparte. Mirar la
  imagen sirve para verificar: muestra el número verdadero aunque el texto tenga errores.
- **PDF reconstruido desde OCR** (caso de *Respuestas*): la imagen se volvió a generar a partir del texto
  reconocido, así que **muestra los mismos errores** que la capa de texto ("19", "13 9", "199"). Mirar la
  imagen **no sirve**: hay que verificar por la secuencia de las páginas vecinas. Excepción en
  *Respuestas*: el encabezado de la PDF 14 es una imagen real.
- Cómo distinguirlos: si la imagen muestra exactamente el mismo error que el texto, el PDF es reconstruido.

## Cómo verificar

1. Abrir el PDF y saltar a la página `pdf_page` (la del visor, no la impresa).
2. **Si es un escaneo real:** mirar el número impreso en la imagen (encabezado o pie) → método `imagen`.
3. **Si es un PDF reconstruido, o la página no tiene número visible:** comprobar que el valor encaja con
   las páginas vecinas (anterior y siguiente) → método `vecinas`. Si no se puede determinar, dejar
   `printed_page` vacía.
4. Cambiar `estado` a `verificada` y llenar `metodo_verificacion`. Si el valor era incorrecto, corregirlo y anotarlo.

## Cómo se usan en las pruebas (tarea 4c)

Solo las filas con `estado = verificada`. Regla "mejor nulo que equivocado":

- Si `printed_page` tiene valor: el sistema puede dar ese número (confianza alta o inferida) o dejarlo en nulo,
  pero **nunca otro número**.
- Si `printed_page` está vacía: el sistema debe dejarla en nulo.
- Ninguna página puede salir con confianza alta y un número incorrecto.
