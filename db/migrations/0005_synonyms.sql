-- 0005: sinónimos históricos que define el investigador (CLAUDE.md §5, expansión de consulta).
--
-- Un grupo reúne los nombres que tuvo una misma idea en distintas épocas, p. ej.
-- "calidad": calidad de la educación / eficiencia interna / rendimiento escolar.
-- La lista real está pendiente con el cliente: las tablas nacen vacías. La expansión de
-- consultas que las usa es del Paso 3.

-- Normalización para comparar términos: sin tildes, minúsculas y espacios simples.
CREATE FUNCTION public.f_norm_term(text) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
    RETURN lower(public.f_unaccent(btrim(regexp_replace($1, '\s+', ' ', 'g'))));

CREATE TABLE public.synonym_groups (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label      text NOT NULL CHECK (public.f_norm_term(label) <> ''),  -- nombre visible del grupo
    note       text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX synonym_groups_label_key ON public.synonym_groups (public.f_norm_term(label));
CREATE TRIGGER synonym_groups_set_updated_at
    BEFORE UPDATE ON public.synonym_groups
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE public.synonym_terms (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    group_id   bigint NOT NULL REFERENCES public.synonym_groups (id) ON DELETE CASCADE,
    term       text NOT NULL CHECK (public.f_norm_term(term) <> ''),
    period     text,  -- época en que se usó el término (opcional), p. ej. "décadas de 1960 y 1970"
    note       text,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- Un término no se repite dentro de su grupo; sí puede estar en varios grupos.
CREATE UNIQUE INDEX synonym_terms_group_term_key
    ON public.synonym_terms (group_id, public.f_norm_term(term));
-- Para encontrar los grupos de un término al expandir una consulta (Paso 3).
CREATE INDEX synonym_terms_norm_idx ON public.synonym_terms (public.f_norm_term(term));

COMMENT ON TABLE public.synonym_groups IS
    'Grupos de sinónimos históricos (expansión de consulta). El nombre del grupo no es un término.';
COMMENT ON TABLE public.synonym_terms IS
    'Términos de un grupo de sinónimos, con la época en que se usaron (opcional).';
