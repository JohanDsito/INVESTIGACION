-- 0012: el registro de acciones anota quién pidió cada enlace de PDF (Paso API, tarea 5).
--
-- Decisión del 24 dic. 2026: se guarda quién, cuándo y de qué documento (en detail.doc_id),
-- nunca el enlace ni la firma. Solo se amplía la lista de acciones permitidas.

ALTER TABLE admin.audit_log DROP CONSTRAINT audit_log_action_check;

ALTER TABLE admin.audit_log ADD CONSTRAINT audit_log_action_check CHECK (action IN (
    'login', 'login_failed', 'login_blocked', 'logout',
    'user_created', 'password_changed',
    'token_created', 'token_revoked',
    'document_uploaded', 'document_replaced',
    'pdf_link'
));
