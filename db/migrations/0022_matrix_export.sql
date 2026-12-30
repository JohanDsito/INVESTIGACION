-- 0022: exportar a la matriz (CLAUDE.md §23, Paso 5).
--
-- 1. documents.doc_id_assigned: verdadero si el DOC_ID lo asignó el sistema (documento nuevo, falta
--    en la hoja 01 de la matriz), falso si se escribió a mano (ya está en la matriz). Lo fija la base
--    al insertar (documents_assign_doc_id); cambiar el DOC_ID después no lo toca.
--    Relleno de los documentos que ya existen: DOC-001 … DOC-063 (los de la matriz el 30 dic. 2026)
--    → falso; mayor → verdadero. El registro de la subida no guardaba ese dato.
-- 2. documents.form_exported_at: cuándo se confirmó («Ya las pegué en mi matriz») la ficha de un
--    documento nuevo para la hoja 01.
-- 3. evidences.discard_ack_at: cuándo el investigador dijo «Ya actualicé mi matriz» para una evidencia
--    descartada después de exportarse. El aviso vuelve si se descarta de nuevo después.
-- 4. Acciones nuevas del registro: matrix_exported, matrix_pasted, matrix_discards_acknowledged. Como
--    0012, 0013, 0018, 0019 y 0020, se borra y se vuelve a crear la regla de acciones permitidas, con
--    la lista de 0020 (sin cambios en 0021) más las tres nuevas.

ALTER TABLE public.documents ADD COLUMN doc_id_assigned boolean;
ALTER TABLE public.documents ADD COLUMN form_exported_at timestamptz;

UPDATE public.documents
   SET doc_id_assigned = substring(doc_id FROM 5)::integer > 63;

ALTER TABLE public.documents ALTER COLUMN doc_id_assigned SET NOT NULL;

COMMENT ON COLUMN public.documents.doc_id_assigned IS
    'Verdadero si el sistema asignó el DOC_ID (documento nuevo: falta su ficha en la hoja 01); falso '
    'si se escribió a mano (ya está en la matriz). Lo fija la base al insertar.';
COMMENT ON COLUMN public.documents.form_exported_at IS
    'Cuándo se confirmó que la ficha del documento nuevo se pegó en la hoja 01 («Ya las pegué»).';

CREATE OR REPLACE FUNCTION public.documents_assign_doc_id() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.doc_id IS NULL THEN
        NEW.doc_id := public.next_id('DOC');
        IF TG_OP = 'INSERT' THEN
            NEW.doc_id_assigned := true;
        END IF;
    ELSE
        PERFORM public.bump_id_counter('DOC', NEW.doc_id);
        IF TG_OP = 'INSERT' THEN
            NEW.doc_id_assigned := false;
        END IF;
    END IF;
    RETURN NEW;
END
$$;
-- CREATE OR REPLACE conserva los permisos; se repite por la regla de §13.
REVOKE EXECUTE ON FUNCTION public.documents_assign_doc_id() FROM PUBLIC;

ALTER TABLE public.evidences ADD COLUMN discard_ack_at timestamptz;

COMMENT ON COLUMN public.evidences.discard_ack_at IS
    'Cuándo el investigador confirmó que actualizó su matriz tras el descarte («Ya actualicé mi matriz»).';

-- La vista de las activas lleva también la columna nueva (al final, como pide CREATE OR REPLACE).
CREATE OR REPLACE VIEW public.evidences_active WITH (security_invoker = true) AS
    SELECT * FROM public.evidences WHERE discarded_at IS NULL;

-- Descartadas que ya se habían exportado y cuyo descarte el investigador todavía no confirmó.
CREATE OR REPLACE VIEW public.evidences_export_warnings WITH (security_invoker = true) AS
    SELECT evid_id,
           exported_at,
           discarded_at,
           discard_reason,
           format('%s fue descartada: actualiza esa fila en tu matriz', evid_id) AS message
      FROM public.evidences
     WHERE discarded_at IS NOT NULL AND exported_at IS NOT NULL
       AND (discard_ack_at IS NULL OR discard_ack_at < discarded_at);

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
    'document_edited',
    'matrix_exported', 'matrix_pasted', 'matrix_discards_acknowledged'
));
