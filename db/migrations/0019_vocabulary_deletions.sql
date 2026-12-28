-- 0019: borrado con marca en los sinónimos y quién borró en el glosario (CLAUDE.md §19, tarea 4;
-- decisión del desarrollador del 28 dic. 2026).
--
-- Los grupos y términos de sinónimos son decisiones metodológicas del investigador y cambian los
-- resultados de la búsqueda en la biblioteca: deben poder reconstruirse. Por eso ya no se borran de la
-- base: borrar es marcar deleted_at y quién lo hizo, igual que en el glosario. La búsqueda ignora los
-- borrados (un término borrado, o cualquier término de un grupo borrado), y agregar de nuevo un grupo o un
-- término borrado lo recupera.
--
-- El glosario ya borraba con marca (0018); recibe aquí quién borró. Las entradas ya borradas toman quién
-- de su última acción glossary_deleted en el registro.
--
-- Registro de acciones: como 0012, 0013 y 0018, se borra y se vuelve a crear la regla de acciones
-- permitidas, con la lista de 0018 más glossary_restored y synonym_restored («recuperado»: agregar de
-- nuevo algo borrado). Solo toca filas para completar quién borró en el glosario.

ALTER TABLE public.glossary_terms
    ADD COLUMN deleted_by       bigint REFERENCES admin.users (id) ON DELETE SET NULL,
    ADD COLUMN deleted_username text,
    ADD CONSTRAINT glossary_terms_deleted_who_check
        CHECK (deleted_at IS NOT NULL OR (deleted_by IS NULL AND deleted_username IS NULL));

UPDATE public.glossary_terms g
SET deleted_by = a.user_id, deleted_username = a.username
FROM (
    SELECT DISTINCT ON ((detail ->> 'id')::bigint) (detail ->> 'id')::bigint AS entry_id, user_id, username
    FROM admin.audit_log
    WHERE action = 'glossary_deleted' AND detail ? 'id'
    ORDER BY (detail ->> 'id')::bigint, id DESC
) a
WHERE g.id = a.entry_id AND g.deleted_at IS NOT NULL;

ALTER TABLE public.synonym_groups
    ADD COLUMN deleted_at       timestamptz,
    ADD COLUMN deleted_by       bigint REFERENCES admin.users (id) ON DELETE SET NULL,
    ADD COLUMN deleted_username text,
    ADD CONSTRAINT synonym_groups_deleted_who_check
        CHECK (deleted_at IS NOT NULL OR (deleted_by IS NULL AND deleted_username IS NULL));

ALTER TABLE public.synonym_terms
    ADD COLUMN deleted_at       timestamptz,
    ADD COLUMN deleted_by       bigint REFERENCES admin.users (id) ON DELETE SET NULL,
    ADD COLUMN deleted_username text,
    ADD CONSTRAINT synonym_terms_deleted_who_check
        CHECK (deleted_at IS NOT NULL OR (deleted_by IS NULL AND deleted_username IS NULL));

COMMENT ON COLUMN public.synonym_groups.deleted_at IS
    'Borrado con marca: la búsqueda ignora el grupo y todos sus términos; agregarlo de nuevo lo recupera.';
COMMENT ON COLUMN public.synonym_terms.deleted_at IS
    'Borrado con marca: la búsqueda ignora el término; agregarlo de nuevo al grupo lo recupera.';

ALTER TABLE admin.audit_log DROP CONSTRAINT audit_log_action_check;

ALTER TABLE admin.audit_log ADD CONSTRAINT audit_log_action_check CHECK (action IN (
    'login', 'login_failed', 'login_blocked', 'logout',
    'user_created', 'password_changed',
    'token_created', 'token_revoked',
    'document_uploaded', 'document_replaced',
    'pdf_link',
    'evidence_saved', 'evidence_edited', 'evidence_discarded', 'evidence_restored',
    'glossary_added', 'glossary_edited', 'glossary_confirmed', 'glossary_deleted',
    'synonym_added', 'synonym_edited', 'synonym_confirmed', 'synonym_deleted',
    'glossary_restored', 'synonym_restored'
));
