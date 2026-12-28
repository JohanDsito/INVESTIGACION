-- 0018: glosario español–inglés y estado de los sinónimos (CLAUDE.md §19, tarea 1; plan aprobado el 27 dic. 2026).
--
-- El glosario traduce al inglés la búsqueda de «Buscar fuentes». Una entrada es un par de términos
-- (español → inglés); un término en español puede tener varios en inglés. El vocabulario inicial lo
-- escribe Claude (vocabulario general de investigación educativa) y entra como «propuesto, por revisar»
-- (origin = 'seed'); el investigador lo confirma, lo edita o lo borra desde la interfaz. Lo que agrega él
-- mismo entra confirmado (origin = 'user').
--
-- `seed_key` guarda el par del archivo del que salió la entrada (normalizado), y no cambia aunque el
-- investigador la edite: así `cargar-glosario` no vuelve a proponer un par que él ya cambió. Borrar es
-- marcar deleted_at, por lo mismo: la entrada borrada conserva su seed_key y su par. Las pantallas no
-- muestran los borrados.
--
-- Sinónimos: synonym_terms recibe un estado («propuesto» o «confirmado», confirmado por defecto), para
-- confirmar en la pestaña «Vocabulario». Quién y cuándo, en el registro de acciones.
--
-- Registro de acciones: como 0012 y 0013, se borra y se vuelve a crear la regla de acciones permitidas,
-- con la lista de 0013 más las ocho acciones del vocabulario. No toca filas.

CREATE TABLE public.glossary_terms (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    term_es            text NOT NULL CHECK (public.f_norm_term(term_es) <> '' AND length(term_es) <= 200),
    term_en            text NOT NULL CHECK (public.f_norm_term(term_en) <> '' AND length(term_en) <= 200),
    note               text CHECK (note IS NULL OR length(note) <= 2000),
    status             text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'confirmed')),
    origin             text NOT NULL DEFAULT 'seed' CHECK (origin IN ('seed', 'user')),
    seed_key           text UNIQUE,  -- «español|inglés» normalizado del archivo; nulo si lo agregó una persona
    confirmed_at       timestamptz,
    confirmed_by       bigint REFERENCES admin.users (id) ON DELETE SET NULL,
    confirmed_username text,
    edited_at          timestamptz,  -- última edición hecha por una persona (no por cargar-glosario)
    deleted_at         timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT glossary_terms_confirmed_check CHECK ((status = 'confirmed') = (confirmed_at IS NOT NULL)),
    CONSTRAINT glossary_terms_seed_check CHECK ((origin = 'seed') = (seed_key IS NOT NULL))
);
CREATE UNIQUE INDEX glossary_terms_pair_key
    ON public.glossary_terms (public.f_norm_term(term_es), public.f_norm_term(term_en));
CREATE INDEX glossary_terms_es_idx ON public.glossary_terms (public.f_norm_term(term_es)) WHERE deleted_at IS NULL;
CREATE TRIGGER glossary_terms_set_updated_at
    BEFORE UPDATE ON public.glossary_terms
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

COMMENT ON TABLE public.glossary_terms IS
    'Glosario español–inglés para buscar fuentes en los dos idiomas (propuesto o confirmado por el investigador).';

ALTER TABLE public.synonym_terms
    ADD COLUMN status text NOT NULL DEFAULT 'confirmed' CHECK (status IN ('proposed', 'confirmed'));

-- Seguridad (regla de §13): RLS sin políticas y nada para los roles de la API de Supabase.
ALTER TABLE public.glossary_terms ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.glossary_terms FROM %I', r);
        END IF;
    END LOOP;
END
$$;

ALTER TABLE admin.audit_log DROP CONSTRAINT audit_log_action_check;

ALTER TABLE admin.audit_log ADD CONSTRAINT audit_log_action_check CHECK (action IN (
    'login', 'login_failed', 'login_blocked', 'logout',
    'user_created', 'password_changed',
    'token_created', 'token_revoked',
    'document_uploaded', 'document_replaced',
    'pdf_link',
    'evidence_saved', 'evidence_edited', 'evidence_discarded', 'evidence_restored',
    'glossary_added', 'glossary_edited', 'glossary_confirmed', 'glossary_deleted',
    'synonym_added', 'synonym_edited', 'synonym_confirmed', 'synonym_deleted'
));
