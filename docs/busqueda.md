# Búsqueda dentro de la biblioteca

Guía del buscador para el investigador: cómo escribir una búsqueda, cómo leer los resultados y
cómo funciona el verificador de citas.

La pantalla del buscador llega con la interfaz web (Paso 4). Mientras tanto, el buscador y el
verificador se prueban con los comandos `buscar` y `verificar` (ver el [README](../README.md));
lo que muestran es lo mismo que describe esta guía.

## Cómo escribir una búsqueda

- **Palabras sueltas:** `capital cultural` encuentra los fragmentos que tienen las dos palabras,
  en cualquier orden. No importan las tildes ni las mayúsculas, y se incluyen el singular y el
  plural (`escolar` encuentra "escolares").
- **Frase exacta:** `"capital cultural"` (comillas rectas, “curvas” o «latinas») exige las
  palabras seguidas. Las palabras vacías ("de", "la", "el"…) cuentan como un hueco:
  `"campo de la educación"` también encuentra "campo en la educación".
- **Excluir:** `educación -religión` quita los fragmentos que dicen "religión" (o "religiones").
  `-"escuela normal"` excluye la frase. El guion dentro de una palabra (`socio-económico`) no
  excluye.

## Sinónimos históricos

La lista de sinónimos la defines tú: grupos de nombres que tuvo una misma idea en distintas
épocas (por ejemplo, "calidad de la educación", "eficiencia interna", "rendimiento escolar").
Cuando escribes uno de esos términos, el buscador también busca los demás de su grupo y te
dice qué añadió:

> «calidad»: también se buscó «calidad de la educación», «eficiencia interna», «rendimiento escolar».

- Están **activos por defecto** y se pueden desactivar en cada búsqueda.
- Un sinónimo de varias palabras se busca como **frase** (las palabras seguidas).
- No importan las tildes ni las mayúsculas, ni el plural: "calidades" o "instituciones"
  activan "calidad" o "institución". Las palabras de la misma familia no: "educativa" no
  activa los sinónimos de "educación".
- Si escribes un término largo ("calidad de la educación"), se reconoce ese y no uno más
  corto que contenga ("calidad").
- Entre comillas, la frase se expande solo si es exactamente un término de la lista.
- **El menos no se expande:** `-calidad` quita solo los fragmentos que dicen "calidad", no los
  que dicen "eficiencia interna".
- **Un sinónimo pesa menos que lo que escribiste** (un 70 %; se puede cambiar). Por eso,
  entre pasajes de longitud parecida, primero van los que dicen lo que escribiste, aunque otro
  repita el sinónimo varias veces. Un sinónimo solo pasa delante cuando el pasaje es claramente
  más relevante: por ejemplo, un párrafo corto centrado en "escuela" frente a una sola mención
  de "sistema escolar" en un pasaje largo.

## Palabras de la misma familia

La búsqueda compara la **raíz** de las palabras, como hace cualquier buscador en español. Por
eso algunas palabras distintas de una misma familia se encuentran entre sí:

| Si buscas | También encuentra |
|---|---|
| educativa | educación |
| sociólogo | sociología |
| económico | economía |
| pedagógica | pedagogía |

**Buscar "educativa" también encuentra "educación"; usa la búsqueda aproximada o revisa el
resaltado si necesitas la palabra exacta.**

Cuando dos resultados son igual de relevantes, aparece primero el que contiene la palabra tal
como la escribiste (sin importar mayúsculas ni tildes). Los demás no se ocultan: pueden ser
útiles, porque hablan de lo mismo con otra palabra.

## Resultados exactos y aproximados

Cada resultado dice de dónde salió:

- **Coincidencia exacta:** el fragmento tiene las palabras buscadas (o su singular, plural o
  palabras de la misma familia). Van siempre primero, de más a menos relevante.
- **Aproximada:** el fragmento no tiene las palabras, pero su texto **se parece** a lo que
  escribiste. Sirve sobre todo para los documentos escaneados con errores de lectura (OCR): en
  *El oficio de sociólogo* el escáner leyó "nunliiative" donde el libro dice "Qualitative", y
  buscar el título bien escrito encuentra ese pasaje. También encuentra palabras que el escáner
  pegó ("campocientífico" al buscar "campo"). Van **después** de todas las exactas,
  ordenadas por parecido (de 0 a 100 %), y se resaltan las palabras parecidas a las buscadas.

Conviene saber:

- **Escribe varias palabras.** Una sola palabra muy dañada por el OCR no se encuentra: "Qualitative"
  sola no encuentra "nunliiative" (se parecen un 33 %), pero "Qualitative Analysis in Social
  Research" sí encuentra el pasaje.
- Las aproximadas solo aparecen si sobran puestos después de las exactas. Si una búsqueda tiene
  muchas coincidencias exactas, no se buscan aproximadas.
- Las exclusiones (`-palabra`) y el filtro por documento también se aplican a las aproximadas.
- **La búsqueda aproximada se corta a los 2 segundos.** En una biblioteca grande puede tardar
  más; entonces no se muestran aproximadas y un aviso lo dice. Puedes lanzarla a propósito,
  sin ese límite, eligiendo uno o más documentos (en la interfaz será un botón): en un
  documento tarda menos de medio segundo.
- Un resultado aproximado puede ser solo parecido, no lo que buscabas: revisa siempre el texto
  antes de citarlo.

## Palabras muy comunes

Ordenar por relevancia obliga a revisar cada fragmento que coincide. Si una búsqueda coincide
con **más de 1.000 fragmentos** (contando los sinónimos), el sistema no los ordena: muestra
algunos **sin ordenar por relevancia**, **alternando documentos** (el primero de cada documento,
luego el segundo…), dice **cuántos hay en cada documento** y lo avisa así:

> "calidad" aparece en 4.250 fragmentos: demasiados para ordenarlos por relevancia, así que
> se muestran sin ordenar por relevancia, alternando documentos. Para afinar, añade otra
> palabra o escribe una frase exacta entre comillas, o elige un documento (abajo, cuántos
> hay en cada uno).

Con varias palabras, el aviso propone esas mismas palabras como frase exacta («Para afinar,
búscalas como frase exacta, entre comillas: «calidad de la educación», …»); con una frase,
alargarla. En la interfaz, cada documento del recuento tiene un botón **Buscar solo aquí**; en
la línea de comandos, `buscar` lista el recuento y se usa `--doc`.

En tu biblioteca pasará con las palabras centrales de la tesis: "calidad", "educación",
"educativa". Para obtener los mejores resultados primero:

- **Busca la frase exacta:** «calidad de la educación», «evaluación docente».
- **O elige un documento:** dentro de un documento casi ninguna palabra pasa de 1.000
  fragmentos.

**Por qué alternando documentos** (Paso 4, tarea 7): en el orden de la biblioteca, los 20
primeros resultados de «educación» con cinco documentos del tema salían todos del primer
documento (*Respuestas*, el que menos trata de educación).

Si la búsqueda tiene una frase (o un sinónimo de varias palabras), el número del aviso es un
máximo ("hasta 4.250"): cuenta también fragmentos con esas palabras no seguidas.

## Verificador de citas

Sirve para comprobar que una cita de tu tesis está, tal cual, en un documento de la
biblioteca, y en qué página. Escribes o pegas la cita y el verificador responde con uno de
estos tres resultados:

| Resultado | Qué significa |
|---|---|
| **coincide** (95 % o más) | El documento dice eso. Se muestran la página y el pasaje. |
| **coincide en parte: revisar** (75–95 %) | Hay un pasaje muy parecido. Puede ser un error de lectura del escáner (OCR) o que la cita tenga palabras cambiadas: compara el pasaje con tu cita y, si hace falta, mira la página en el PDF. |
| **no encontrada: no verificada** (menos de 75 %) | La cita no está en la biblioteca. Si se muestra un pasaje "más parecido", es solo una pista, no una coincidencia. |

- No importan las mayúsculas, las tildes, la puntuación ni las palabras cortadas con guion
  al final de la línea.
- Si la cita aparece en varios lugares (por ejemplo, en el texto y en una nota), se muestran
  todos, cada uno con su propio resultado: aunque la cita salga "coincide" en una página, en
  otra puede salir "revisar" (por ejemplo, si allí el escáner leyó mal una palabra).
- Las citas largas se comprueban por partes. Si una parte no está, la cita no sale
  "coincide".
- **No usa sinónimos:** busca tu cita tal cual la escribiste.
- En los documentos escaneados, una cita bien escrita suele salir "revisar" y no
  "coincide", porque el escáner cometió errores. En las pruebas (con errores de escáner
  simulados), ninguna cita correcta se perdió, ni siquiera con una de cada cinco letras dañada.

En la página, la pestaña **Verificar cita** tiene un recuadro para pegar la cita y, si quieres,
la opción de verificar solo en algunos documentos. Cada aparición trae su página y el botón
**Abrir PDF en esa página**. Si la cita no se encuentra, puede aparecer «Lo más parecido»: úsalo
solo como pista para buscar a mano, nunca como cita verificada.

## Más resultados

La búsqueda muestra 20 resultados. **Mostrar más** agrega otros 20 debajo, hasta 200. Los que
ya estaban no se mueven ni cambian: el orden es siempre el mismo (a igual relevancia, o sin
ordenar, decide el documento y la posición del fragmento). Si llegas a 200, añade una palabra o
elige un documento para ver otros.

## Abrir el PDF en la página del resultado

**Abrir PDF en esa página** abre el documento en otra pestaña, en la página **del archivo PDF**
donde está la coincidencia, no en la página impresa: en *Respuestas*, el resultado marcado
«p. 44» abre la página 40 del PDF, que es la que lleva impreso el 44. El enlace vale 5 minutos;
si el navegador bloquea la pestaña, aparece un enlace para abrirla a mano.

## Cuánto tarda

Medido con el sistema publicado en internet (servicios gratuitos) y una biblioteca de prueba
de 15.000 páginas, el tamaño previsto para tu biblioteca completa:

- Casi todas las búsquedas responden en menos de un segundo, también las de palabras muy
  comunes (que salen sin ordenar, ver arriba).
- Una palabra común dentro de un solo documento, con sus sinónimos, puede tardar unos dos o
  tres segundos.
- La búsqueda aproximada se corta a los 2 segundos.
- El verificador de citas responde en uno o dos segundos.
- Si nadie ha usado el sistema en los últimos 15 minutos, la primera consulta tarda alrededor
  de un minuto: el servidor gratuito se apaga y tiene que despertar.

Detalle de las mediciones en `docs/api.md`.

## Página de cada resultado

Cada resultado indica la **página impresa** en la que está la coincidencia, no solo la del
fragmento. Si el fragmento cruza de página y la coincidencia está en la segunda, se da la
segunda.

| Cómo aparece | Qué significa |
|---|---|
| p. 44 | Página leída con seguridad. |
| pp. 44–45 | La coincidencia ocupa dos páginas seguras y seguidas. |
| p. 45 (inferida; se leyó «4 5») | El número se corrigió o se dedujo de las páginas vecinas: compruébalo antes de citar. |
| sin página impresa (PDF 40) | No se pudo saber el número impreso; se da la página del archivo PDF. |
| · por verificar | La página está marcada para revisar. |

Nunca se muestra como segura una página dudosa.
