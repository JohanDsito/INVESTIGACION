-- 0008: frases exactas para el buscador (CLAUDE.md §14, tarea 2).
--
-- Por qué no basta el operador de frase de PostgreSQL (<->): es_tsvector guarda la forma A
-- (sin tildes) y la B (con tildes) en posiciones distintas, porque || desplaza las de B. Una
-- frase cuya primera palabra coincide solo por A y la segunda solo por B no queda seguida en
-- ninguna de las dos: "economia pedagogica" frente a "la economía, pedagogía" ("economia"
-- solo encuentra la raíz A de "economía"; "pedagogica", solo la raíz B de "pedagogía"). Es
-- raro (la coincidencia solo por B une familias de palabras), pero así la frase y el orden
-- (es_rank) usan el mismo modelo: A y B por separado, con las mismas posiciones, unidas.
--
-- Las posiciones son las del analizador del índice: cuenta cada palabra, palabra vacía,
-- número y parte de palabra compuesta; la puntuación no cuenta. Las palabras vacías ("de",
-- "la") son un hueco de una posición: no se comprueba cuál es.
--
-- Regla de seguridad (0006): toda función nueva en public quita EXECUTE a PUBLIC.

-- Palabras con contenido de una frase: sus raíces (lexemes, con word_of = número de palabra
-- desde 1) y la posición de cada palabra respecto a la primera (offsets[k]).
CREATE FUNCTION public.es_phrase_words(
    phrase text, OUT lexemes text[], OUT word_of integer[], OUT offsets integer[]
)
    LANGUAGE sql STABLE PARALLEL SAFE
BEGIN ATOMIC
    WITH tokens AS (
        -- Fichas que reciben posición: las que tienen diccionario (no la puntuación).
        SELECT d.token, row_number() OVER (ORDER BY d.ord) AS pos
        FROM ts_debug('public.spanish_unaccent'::regconfig, coalesce(phrase, ''))
             WITH ORDINALITY AS d(alias, description, token, dictionaries, dictionary, lexemes, ord)
        WHERE cardinality(d.dictionaries) > 0
    ),
    content AS (
        -- Palabras vacías: es_tsquery no les da raíces (ts_debug no sirve con tildes: solo
        -- aplica el primer diccionario).
        SELECT t.pos, public.es_query_lexemes(public.es_tsquery(t.token)) AS lex
        FROM tokens t
    ),
    words AS (
        SELECT row_number() OVER (ORDER BY c.pos)::integer AS k,
               (c.pos - min(c.pos) OVER ())::integer AS off,
               c.lex
        FROM content c
        WHERE cardinality(c.lex) > 0
    )
    SELECT coalesce((SELECT array_agg(l ORDER BY w.k, l) FROM words w, unnest(w.lex) AS l), '{}'::text[]),
           coalesce((SELECT array_agg(w.k ORDER BY w.k, l) FROM words w, unnest(w.lex) AS l), '{}'::integer[]),
           coalesce((SELECT array_agg(w.off ORDER BY w.k) FROM words w), '{}'::integer[]);
END;

-- Cuántas veces aparece la frase en el texto (0 = no aparece). Para cada posición de la
-- primera palabra, todas las demás deben estar en su posición relativa (offsets).
CREATE FUNCTION public.es_phrase_count(
    body text, lexemes text[], word_of integer[], offsets integer[]
) RETURNS integer
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
BEGIN ATOMIC
    WITH q AS (
        SELECT u.l, u.w FROM unnest(lexemes, word_of) AS u(l, w)
    ),
    a AS (
        SELECT t.lexeme, t.positions
        FROM unnest(to_tsvector('public.spanish_unaccent'::regconfig, coalesce(body, ''))) AS t
    ),
    b AS (
        SELECT t.lexeme, t.positions
        FROM unnest(to_tsvector('pg_catalog.spanish'::regconfig, coalesce(body, ''))) AS t
    ),
    hits AS (
        SELECT q.w, p::integer AS p FROM q JOIN a ON a.lexeme = q.l, unnest(a.positions) AS p
        UNION
        SELECT q.w, p::integer FROM q JOIN b ON b.lexeme = q.l, unnest(b.positions) AS p
    ),
    starts AS (
        SELECT h.p - offsets[h.w] AS start, count(*) AS n
        FROM hits h
        GROUP BY 1
    )
    SELECT count(*)::integer
    FROM starts s
    WHERE cardinality(offsets) > 0 AND s.n = cardinality(offsets);
END;

REVOKE EXECUTE ON FUNCTION public.es_phrase_words(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.es_phrase_count(text, text[], integer[], integer[]) FROM PUBLIC;
