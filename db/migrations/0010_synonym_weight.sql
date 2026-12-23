-- 0010: los sinónimos pesan menos que lo escrito (decisión del 23 dic. 2026, CLAUDE.md §14).
--
-- Igual que es_rank_groups de 0009, con un factor por alternativa (factor_of, uno por raíz):
--
--   puntuación = Σ por cláusula  peso · max por alternativa ( factor · media de sus palabras )
--
-- Lo escrito lleva factor 1 y cada sinónimo el factor configurado (0,7 por defecto): con
-- textos de longitud parecida, lo escrito queda por encima aunque el sinónimo aparezca
-- varias veces; un sinónimo solo pasa delante si es claramente más relevante (p. ej. un
-- pasaje corto centrado en él frente a una sola mención en un pasaje largo).
-- Con factor 1 en todo, el resultado es idéntico al de 0009 (y, sin sinónimos, a es_rank).

DROP FUNCTION public.es_rank_groups(
    text, text[], integer[], integer[], integer[], double precision[], double precision
);

CREATE FUNCTION public.es_rank_groups(
    body text, lexemes text[], slot_of integer[], alt_of integer[], clause_of integer[],
    weight_of double precision[], factor_of double precision[], avg_len double precision DEFAULT 70
) RETURNS double precision
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
BEGIN ATOMIC
    WITH q AS (
        SELECT u.l, u.w, u.a, u.c, u.k, u.x
        FROM unnest(lexemes, slot_of, alt_of, clause_of, weight_of, factor_of) AS u(l, w, a, c, k, x)
    ),
    slots AS (
        SELECT DISTINCT q.w, q.a, q.c, q.k, q.x FROM q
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
               max(slots.x) * avg(coalesce(tf.f * 2.2 / (tf.f + 1.2 * (0.25 + 0.75 * doc.n / avg_len)), 0)) AS s
        FROM slots CROSS JOIN doc LEFT JOIN tf ON tf.w = slots.w
        GROUP BY slots.c, slots.k, slots.a
    ),
    clauses AS (
        SELECT alts.k * max(alts.s) AS s FROM alts GROUP BY alts.c, alts.k
    )
    SELECT coalesce(sum(clauses.s), 0) FROM clauses;
END;

REVOKE EXECUTE ON FUNCTION public.es_rank_groups(
    text, text[], integer[], integer[], integer[], double precision[], double precision[], double precision
) FROM PUBLIC;
