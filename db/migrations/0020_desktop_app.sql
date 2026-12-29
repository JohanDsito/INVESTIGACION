-- 0020: programa del PC del cliente (CLAUDE.md §20, tarea 1).
--
-- 1. Tipo de token nuevo, 'desktop': lo recibe el programa al entrar con usuario y contraseña.
--    Solo sirve para subir, vence (90 días, lo pone la API) y se revoca al cerrar sesión en el PC.
--    La regla de vencimiento pasa a ser: solo el token del procesador ('processor') no vence.
-- 2. Acción nueva del registro: 'document_edited' (editar la ficha de un documento desde la web).
--    Como 0012, 0013, 0018 y 0019, se borra y se vuelve a crear la regla de acciones permitidas,
--    con la lista de 0019 más la nueva.

ALTER TABLE admin.sessions DROP CONSTRAINT sessions_kind_check;
ALTER TABLE admin.sessions ADD CONSTRAINT sessions_kind_check
    CHECK (kind IN ('web', 'processor', 'desktop'));

ALTER TABLE admin.sessions DROP CONSTRAINT sessions_check;
ALTER TABLE admin.sessions ADD CONSTRAINT sessions_expiry_check
    CHECK ((kind = 'processor') = (expires_at IS NULL));

COMMENT ON COLUMN admin.sessions.kind IS
    'web: sesión del navegador (12 h sin uso, 30 días como máximo). processor: token del procesador '
    '(no vence; se revoca con un comando). desktop: token del programa del PC del cliente (vence; '
    'solo sirve para subir; se revoca al cerrar sesión en el PC).';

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
    'glossary_restored', 'synonym_restored',
    'document_edited'
));
