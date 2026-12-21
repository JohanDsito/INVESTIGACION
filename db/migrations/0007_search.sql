-- 0007: orden de los resultados de búsqueda sin inflar por la doble forma (CLAUDE.md §14).
--
-- es_tsvector guarda cada palabra con dos raíces (A: sin tildes; B: con tildes) y, por el
-- operador ||, en dos posiciones. ts_rank y ts_rank_cd cuentan por eso distinto la misma
-- aparición según se escriba con o sin tilde ("sociologia" puntúa el doble que "sociología"
-- con ts_rank_cd). es_rank cuenta cada palabra de la consulta una sola vez por posición del
-- texto original, coincida con una raíz o con las dos.
--
-- Regla de seguridad (0006): toda función nueva en public quita EXECUTE a PUBLIC.

-- Raíces que contiene una consulta (tsquery), sin operadores. es_tsquery no produce
-- prefijos (:*) ni pesos; las comillas dentro de una raíz salen dobladas ('') en el texto.
CREATE FUNCTION public.es_query_lexemes(q tsquery) RETURNS text[]
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
BEGIN ATOMIC
    SELECT coalesce(array_agg(DISTINCT replace(m[1], '''''', '''')), '{}'::text[])
    FROM regexp_matches(q::text, '''((?:[^'']|'''')*)''', 'g') AS m;
END;

-- Raíces de cada palabra de una consulta, en dos listas paralelas para es_rank:
-- lexemes[i] es una raíz y word_of[i] el número (desde 1) de la palabra a la que pertenece.
-- Se calcula una vez por consulta; las palabras vacías no aportan raíces.
CREATE FUNCTION public.es_query_words(words text[], OUT lexemes text[], OUT word_of integer[])
    LANGUAGE sql STABLE PARALLEL SAFE
BEGIN ATOMIC
    SELECT coalesce(array_agg(l ORDER BY w.ord, l), '{}'::text[]),
           coalesce(array_agg(w.ord::integer ORDER BY w.ord, l), '{}'::integer[])
    FROM unnest(coalesce(words, '{}'::text[])) WITH ORDINALITY AS w(word, ord)
    CROSS JOIN LATERAL unnest(public.es_query_lexemes(public.es_tsquery(w.word))) AS l;
END;

-- Puntuación de un texto para una consulta (raíces de es_query_words).
--   tf(i) = posiciones del texto en las que aparece alguna raíz de la palabra i.
--   Cada palabra aporta tf·(k1+1) / (tf + k1·(1 − b + b·n/avg_len)), con k1 = 1,2 y b = 0,75
--   (saturación y normalización por longitud al estilo BM25, sin idf); n = palabras con
--   contenido del texto (sin palabras vacías). avg_len = 70: media medida en los fragmentos
--   de los dos libros de prueba (67 y 72).
-- A y B se calculan por separado (no con ||), así que sus posiciones coinciden.
-- Las raíces llegan ya calculadas: analizar la consulta en cada fila multiplicaba el tiempo
-- por seis (medido en la tarea 1).
CREATE FUNCTION public.es_rank(
    body text, lexemes text[], word_of integer[], avg_len double precision DEFAULT 70
) RETURNS double precision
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
    doc AS (
        SELECT greatest(coalesce(sum(cardinality(a.positions)), 0), 1)::double precision AS n FROM a
    ),
    hits AS (
        SELECT q.w, p FROM q JOIN a ON a.lexeme = q.l, unnest(a.positions) AS p
        UNION
        SELECT q.w, p FROM q JOIN b ON b.lexeme = q.l, unnest(b.positions) AS p
    ),
    tf AS (
        SELECT hits.w, count(*)::double precision AS f FROM hits GROUP BY hits.w
    )
    SELECT coalesce(sum(tf.f * 2.2 / (tf.f + 1.2 * (0.25 + 0.75 * doc.n / avg_len))), 0)
    FROM tf CROSS JOIN doc;
END;

REVOKE EXECUTE ON FUNCTION public.es_query_lexemes(tsquery) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.es_query_words(text[]) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.es_rank(text, text[], integer[], double precision) FROM PUBLIC;
