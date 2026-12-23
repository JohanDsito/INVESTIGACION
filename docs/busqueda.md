# Búsqueda dentro de la biblioteca

Guía del buscador para el investigador. Se completa al terminar el Paso 3 (tarea 8); por ahora
recoge las decisiones que afectan a cómo se leen los resultados.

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
- No importan las tildes ni las mayúsculas. Si escribes un término largo ("calidad de la
  educación"), se reconoce ese y no uno más corto que contenga ("calidad").
- Entre comillas, la frase se expande solo si es exactamente un término de la lista.
- **El menos no se expande:** `-calidad` quita solo los fragmentos que dicen "calidad", no los
  que dicen "eficiencia interna".
- Un sinónimo cuenta igual que lo que escribiste. A igual relevancia va primero el resultado
  con tu palabra tal como la escribiste.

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
- Un resultado aproximado puede ser solo parecido, no lo que buscabas: revisa siempre el texto
  antes de citarlo.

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
