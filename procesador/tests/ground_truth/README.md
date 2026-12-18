# Tablas de referencia de páginas impresas

Una tabla por libro de prueba. **Solo contienen números y descripciones**, ningún texto de los libros.

| Columna | Significado |
|---|---|
| `pdf_page` | Página del archivo PDF (la primera es 1). |
| `printed_page` | Página impresa real del libro. **Vacía** si no se puede determinar con seguridad. |
| `numero_en_capa_texto` | Lo que la capa de texto del PDF dice en el encabezado o pie (puede estar mal por OCR). Vacío si no hay número. |
| `caso` | Por qué se eligió esta página. "TRAMPA" = el número del texto está mal y el sistema no debe creerle. |
| `estado` | `no_verificada` hasta que el desarrollador la compare con el PDF; luego `verificada`. |

## Cómo verificar

1. Abrir el PDF y saltar a la página `pdf_page` (la del visor, no la impresa).
2. Mirar el número impreso en la imagen de la página (encabezado o pie).
3. Si coincide con `printed_page`, cambiar `estado` a `verificada`. Si no, corregir `printed_page` y anotarlo.
4. Si la página no tiene número visible, confirmar que el valor se deduce de las páginas vecinas (o que no es determinable).

## Cómo se usan en las pruebas (tarea 4c)

Solo las filas con `estado = verificada`. Regla "mejor nulo que equivocado":

- Si `printed_page` tiene valor: el sistema puede dar ese número (confianza alta o inferida) o dejarlo en nulo,
  pero **nunca otro número**.
- Si `printed_page` está vacía: el sistema debe dejarla en nulo.
- Ninguna página puede salir con confianza alta y un número incorrecto.
