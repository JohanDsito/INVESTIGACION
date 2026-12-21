-- 0001: extensiones y búsqueda de texto completo en español (estrategia C, CLAUDE.md §13).
--
-- Las extensiones van en el esquema "extensions", como hace Supabase. Todo el SQL del
-- proyecto las nombra con su esquema (extensions.unaccent, extensions.gin_trgm_ops,
-- OPERATOR(extensions.%)) y las configuraciones de texto con regconfig explícito, para no
-- depender del search_path ni de default_text_search_config, que cambian entre Supabase y
-- el clúster de prueba.

CREATE SCHEMA IF NOT EXISTS extensions;

CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions;  -- quitar tildes
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;   -- búsqueda aproximada

-- Forma A: quitar tildes y después sacar la raíz. "sociologia" = "sociología".
-- Efecto conocido: unaccent también convierte la ñ en n ("año" y "ano" se confunden).
CREATE TEXT SEARCH CONFIGURATION public.spanish_unaccent (COPY = pg_catalog.spanish);
ALTER TEXT SEARCH CONFIGURATION public.spanish_unaccent
    ALTER MAPPING FOR hword, hword_part, word
    WITH extensions.unaccent, pg_catalog.spanish_stem;

-- unaccent inmutable, para índices de trigramas (la función de la extensión es STABLE).
-- El cuerpo SQL estándar queda ligado a la función y al diccionario al crearse, así que no
-- depende del search_path de quien la llame.
CREATE FUNCTION public.f_unaccent(text) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
    RETURN extensions.unaccent('extensions.unaccent'::regdictionary, $1);

-- Vector de texto completo con dos formas de cada palabra:
--   A = public.spanish_unaccent (sin tildes → raíz): tolera consultas sin tildes;
--   B = pg_catalog.spanish      (raíz con tildes):   reconoce sufijos acentuados
--       ("-ación", "-logía", "-ución") y une singular y plural ("objetivación/objetivaciones").
-- Snowball solo reconoce esos sufijos con tilde, por eso ninguna forma basta sola.
--
-- ATENCIÓN: los índices se construyen sobre esta expresión. Cualquier cambio en esta función,
-- en public.spanish_unaccent o en los diccionarios que usa (unaccent, spanish_stem) obliga a
-- reconstruir esos índices (REINDEX); si no, el índice y las consultas dejan de coincidir.
CREATE FUNCTION public.es_tsvector(body text) RETURNS tsvector
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
    RETURN to_tsvector('public.spanish_unaccent'::regconfig, body)
        || to_tsvector('pg_catalog.spanish'::regconfig, body);

-- Consulta para es_tsvector: todas las palabras son obligatorias (AND) y cada una se busca
-- con sus formas alternativas (OR):
--   1. forma A y forma B de la palabra;
--   2. si termina en "-ion", forma B de "-ión" ("evaluacion" encuentra "evaluaciones");
--   3. plurales en "-es" de singulares terminados en consonante, que Snowball separa porque
--      toma "-ar", "-er" y "-en" del singular como terminaciones verbales
--      ("escolar" → escol, "escolares" → escolar):
--      - si termina en consonante (l, n, r, d, j, z), también su plural en "-es" ("-z" → "-ces");
--      - si termina en consonante + "-es" (5 letras o más), también la forma sin "-es"
--        ("-ces" → "-z").
-- Las palabras vacías se ignoran (y no generan variantes).
-- Sin sintaxis de comillas ni exclusiones: eso es de la búsqueda del Paso 3.
CREATE FUNCTION public.es_tsquery(query text) RETURNS tsquery
    LANGUAGE sql STABLE PARALLEL SAFE STRICT
BEGIN ATOMIC
    SELECT coalesce(string_agg('(' || alternatives::text || ')', ' & ' ORDER BY ord)::tsquery,
                    ''::tsquery)
    FROM (
        SELECT t.ord,
               plainto_tsquery('public.spanish_unaccent'::regconfig, t.token)
               || plainto_tsquery('pg_catalog.spanish'::regconfig, t.token)
               || plainto_tsquery('pg_catalog.spanish'::regconfig,
                                  regexp_replace(w.word, 'ion$', 'ión'))
               || CASE
                      WHEN numnode(plainto_tsquery('pg_catalog.spanish'::regconfig, t.token)) = 0
                          THEN ''::tsquery
                      WHEN w.word ~ '[^aeiouáéíóú]es$' AND length(w.word) >= 5
                          THEN plainto_tsquery('public.spanish_unaccent'::regconfig,
                                   regexp_replace(regexp_replace(w.word, 'ces$', 'z'), 'es$', ''))
                      WHEN w.word ~ '[lnrdjz]$'
                          THEN plainto_tsquery('public.spanish_unaccent'::regconfig,
                                   regexp_replace(w.word, 'z$', 'c') || 'es')
                      ELSE ''::tsquery
                  END AS alternatives
        FROM ts_parse('pg_catalog.default', query) WITH ORDINALITY AS t(tokid, token, ord)
        CROSS JOIN LATERAL (SELECT lower(t.token) AS word) AS w
    ) words
    WHERE numnode(alternatives) > 0;  -- descarta espacios, signos y palabras vacías
END;

-- Comprobación del locale. Con LC_CTYPE "C" o "POSIX", PostgreSQL trata todo carácter no
-- ASCII como letra: indexaría "«la", "¡si" o "educaciÓn" en lugar de "la", "si" y "educacion".
-- Mejor detener la migración que construir índices que no encuentran nada.
DO $$
BEGIN
    IF to_tsvector('public.spanish_unaccent'::regconfig, '«EDUCACIÓN» ¡CAMPO!')::text
       <> '''camp'':2 ''educacion'':1' THEN
        RAISE EXCEPTION
            'La base de datos usa LC_CTYPE "%": no separa los signos ni pasa a minúscula las letras con tilde, así que la búsqueda en español no funcionaría. Hace falta una base con LC_CTYPE UTF-8 (por ejemplo C.UTF-8).',
            (SELECT datctype FROM pg_database WHERE datname = current_database());
    END IF;
END
$$;

COMMENT ON TEXT SEARCH CONFIGURATION public.spanish_unaccent IS
    'Español sin tildes y con raíces (forma A de es_tsvector).';
COMMENT ON FUNCTION public.f_unaccent(text) IS
    'unaccent inmutable, para índices de trigramas y comparaciones sin tildes.';
COMMENT ON FUNCTION public.es_tsvector(text) IS
    'Vector de texto completo (formas A y B). Cambiarla obliga a reconstruir sus índices.';
COMMENT ON FUNCTION public.es_tsquery(text) IS
    'Consulta para es_tsvector: palabras en AND, formas alternativas de cada palabra en OR.';
