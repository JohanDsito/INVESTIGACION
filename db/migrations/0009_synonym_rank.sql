-- 0009: orden con sinónimos (tarea 5 del Paso 3, CLAUDE.md §14, decisión 6).
--
-- Con sinónimos, una parte de la consulta tiene alternativas: "calidad" o "eficiencia interna"
-- o "rendimiento escolar". es_rank sumaría todas sus palabras, así que un sinónimo de dos
-- palabras puntuaría el doble que el término escrito, y un fragmento con dos alternativas
-- sumaría las dos. es_rank_groups cuenta cada cláusula una vez:
--
--   puntuación = Σ por cláusula  peso · max por alternativa ( media de sus palabras )
--
-- donde cada palabra aporta lo mismo que en es_rank (tf por posición, A y B por separado,
-- saturación y longitud estilo BM25) y el peso de la cláusula es el número de palabras con
-- contenido del término escrito. Si cada palabra es su propia cláusula con peso 1, el
-- resultado es idéntico a es_rank (comprobado en las pruebas).
--
-- Arreglos paralelos, uno por raíz: lexemes, slot_of (palabra), alt_of (alternativa),
-- clause_of (cláusula) y weight_of (peso de su cláusula).

CREATE FUNCTION public.es_rank_groups(
    body text, lexemes text[], slot_of integer[], alt_of integer[], clause_of integer[],
    weight_of double precision[], avg_len double precision DEFAULT 70
) RETURNS double precision
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
BEGIN ATOMIC
    WITH q AS (
        SELECT u.l, u.w, u.a, u.c, u.k FROM unnest(lexemes, slot_of, alt_of, clause_of, weight_of) AS u(l, w, a, c, k)
    ),
    slots AS (
        SELECT DISTINCT q.w, q.a, q.c, q.k FROM q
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
    ),
    alts AS (
        SELECT slots.c, slots.k, slots.a,
               avg(coalesce(tf.f * 2.2 / (tf.f + 1.2 * (0.25 + 0.75 * doc.n / avg_len)), 0)) AS s
        FROM slots CROSS JOIN doc LEFT JOIN tf ON tf.w = slots.w
        GROUP BY slots.c, slots.k, slots.a
    ),
    clauses AS (
        SELECT alts.k * max(alts.s) AS s FROM alts GROUP BY alts.c, alts.k
    )
    SELECT coalesce(sum(clauses.s), 0) FROM clauses;
END;

REVOKE EXECUTE ON FUNCTION public.es_rank_groups(
    text, text[], integer[], integer[], integer[], double precision[], double precision
) FROM PUBLIC;
