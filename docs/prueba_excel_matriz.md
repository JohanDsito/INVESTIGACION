# Prueba manual: pegar el archivo exportado en una copia de la matriz (Paso 5)

Para el desarrollador. Se hace a mano en Excel, con una **copia** de la matriz (nunca el original).
Claude no maneja Excel ni el escritorio.

## Preparación

1. Copia `fixtures/Matriz Maestra Codificacion Bourdieu Integrada V7.xlsx` a otra carpeta, por
   ejemplo `Matriz_prueba.xlsx`.
2. En una base local desechable (o en Render, si ya hay evidencias reales), deja pendientes:
   - una ficha nueva (un documento con DOC_ID asignado por el sistema);
   - dos evidencias nuevas: una con «Observaciones» que empiece con `=`, `-`, `+` o `@`, y otra con
     campos vacíos;
   - una evidencia exportada y después editada;
   - una exportada y después descartada.
3. En «Mis evidencias» → **Exportar a mi matriz** → **Descargar el archivo para Excel**.

## Comprobaciones

Marca cada una:

- [ ] El archivo abre en Excel sin avisos de reparación.
- [ ] La pestaña «Cómo pegar» se lee completa: hoja 01 primero, columna AP, Ctrl+B y «Ya las pegué».
- [ ] **Hoja 01:** pega «Para la hoja 01» con Pegado especial → Valores + Saltar blancos en la primera
      fila vacía (la 67). El DOC_ID, el título y las demás columnas quedan en su sitio (A–I).
- [ ] En esa fila, arrastras la fórmula de AP desde la fila 66 y calcula.
- [ ] Las listas desplegables de la hoja 01 siguen en esa fila (N, O, P…).
- [ ] **Hoja 09, nuevas:** pega «Para la hoja 09 (nuevas)» en la fila 4 (o la primera vacía).
- [ ] **La columna C («Documento») conserva su fórmula** y muestra el título del documento, también el
      de la ficha nueva pegada en la hoja 01.
- [ ] «Fecha de registro» (D) es una fecha de verdad: filtra por fecha y se ve como `aaaa-mm-dd`.
- [ ] El texto que empieza con `=`, `-`, `+` o `@` se ve como texto, no como fórmula ni como `#¿NOMBRE?`.
- [ ] Los campos vacíos quedan vacíos, y en la celda C sigue la fórmula.
- [ ] Las listas desplegables de la hoja 09 aceptan los valores pegados (E, F, J, K, M, N, O): elige
      cada celda y comprueba que Excel no marca un valor inválido (Datos → Validación de datos →
      Rodear con un círculo datos no válidos).
- [ ] Los colores y el formato condicional de la columna M siguen iguales.
- [ ] **Hoja 09, cambiaron:** con Ctrl+B encuentras el EVID_ID y pegas encima; la fila se actualiza y
      la fórmula de C sigue.
- [ ] **Descartadas:** la pestaña dice el EVID_ID, la fecha y el motivo.
- [ ] De vuelta en el sistema, **Ya las pegué en mi matriz** deja la pantalla sin pendientes, salvo
      las descartadas, que siguen hasta **Ya actualicé mi matriz**.

Anota aquí lo que falle, con la celda y lo que esperabas.
