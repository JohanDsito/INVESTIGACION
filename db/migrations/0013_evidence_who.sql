-- 0013: evidencias desde la interfaz (Paso 4, tarea 1).
--
-- 1. evidence_events guarda quién descartó o restauró (cuenta y nombre usado).
-- 2. evidences guarda si la página impresa estaba "por verificar" al guardar (R2: una página
--    dudosa nunca se ve como segura, tampoco en la evidencia).
-- 3. La base impide cambiar la trazabilidad de una evidencia ya guardada: cita, documento y
--    páginas (decisión del 26 dic. 2026). Si están mal, se descarta y se guarda otra.
-- 4. discard_evidence y restore_evidence reciben quién (opcional: sin él queda vacío).
-- 5. El registro de acciones admite guardar, editar, descartar y restaurar evidencias.
--    Como en 0012, se borra y se vuelve a crear la regla de acciones permitidas, con la
--    misma lista más las cuatro nuevas. No se tocan filas.

-- --- 1 y 2: columnas nuevas ---------------------------------------------------------------------
ALTER TABLE public.evidence_events
    ADD COLUMN user_id  bigint REFERENCES admin.users (id) ON DELETE RESTRICT,
    ADD COLUMN username text;

ALTER TABLE public.evidences
    ADD COLUMN printed_needs_review boolean NOT NULL DEFAULT false;

-- --- 3: trazabilidad fija ---------------------------------------------------------------------
-- Igual que en 0004, más la comprobación de las columnas de trazabilidad en UPDATE.
-- chunk_id sí puede cambiar: se vacía solo cuando se reprocesa el documento.
CREATE OR REPLACE FUNCTION public.evidences_before_write() RETURNS trigger
    LANGUAGE plpgsql
AS $$
DECLARE
    v_taken record;
    v_action boolean := coalesce(current_setting('app.evidence_action', true), '') = 'on';
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.discarded_at IS NOT NULL OR NEW.discard_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Una evidencia no nace descartada: usa discard_evidence() después de crearla.';
        END IF;
        IF NEW.evid_id IS NULL THEN
            NEW.evid_id := public.next_id('EVID');
        ELSE
            SELECT evid_id, discarded_at, discard_reason INTO v_taken
              FROM public.evidences WHERE evid_id = NEW.evid_id;
            IF FOUND AND v_taken.discarded_at IS NOT NULL THEN
                RAISE EXCEPTION USING
                    ERRCODE = 'unique_violation',
                    MESSAGE = format(
                        '%s pertenece a una evidencia descartada (el %s, motivo: «%s»). '
                        'Un EVID_ID no se reutiliza: deja que el sistema asigne uno nuevo.',
                        NEW.evid_id, to_char(v_taken.discarded_at, 'YYYY-MM-DD'), v_taken.discard_reason);
            ELSIF FOUND THEN
                RAISE EXCEPTION USING
                    ERRCODE = 'unique_violation',
                    MESSAGE = format('%s ya está en uso por otra evidencia.', NEW.evid_id);
            END IF;
            PERFORM public.bump_id_counter('EVID', NEW.evid_id);
        END IF;
        RETURN NEW;
    END IF;

    -- UPDATE
    IF NEW.evid_id IS DISTINCT FROM OLD.evid_id THEN
        RAISE EXCEPTION 'El EVID_ID no se cambia (%): identifica la fila en la matriz.', OLD.evid_id;
    END IF;
    IF NEW.quote IS DISTINCT FROM OLD.quote
       OR NEW.document_id IS DISTINCT FROM OLD.document_id
       OR NEW.page_locator IS DISTINCT FROM OLD.page_locator
       OR NEW.pdf_page_start IS DISTINCT FROM OLD.pdf_page_start
       OR NEW.pdf_page_end IS DISTINCT FROM OLD.pdf_page_end
       OR NEW.printed_page_start IS DISTINCT FROM OLD.printed_page_start
       OR NEW.printed_page_end IS DISTINCT FROM OLD.printed_page_end
       OR NEW.printed_confidence_start IS DISTINCT FROM OLD.printed_confidence_start
       OR NEW.printed_confidence_end IS DISTINCT FROM OLD.printed_confidence_end
       OR NEW.printed_needs_review IS DISTINCT FROM OLD.printed_needs_review THEN
        RAISE EXCEPTION 'La cita, el documento y las páginas de % no se cambian (trazabilidad): '
                        'si están mal, descártala y guarda otra.', OLD.evid_id;
    END IF;
    IF NOT v_action AND (NEW.discarded_at IS DISTINCT FROM OLD.discarded_at
                         OR NEW.discard_reason IS DISTINCT FROM OLD.discard_reason) THEN
        RAISE EXCEPTION 'Para descartar o restaurar una evidencia usa discard_evidence() o '
                        'restore_evidence(): así queda registrada la decisión.';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END
$$;

-- --- 4: descartar y restaurar con quién -------------------------------------------------------
-- Se reemplazan las de 0004 (otra firma). Llamadas con dos argumentos siguen funcionando.
DROP FUNCTION public.discard_evidence(text, text);
DROP FUNCTION public.restore_evidence(text, text);

CREATE FUNCTION public.discard_evidence(
    p_evid_id text, p_reason text, p_user_id bigint DEFAULT NULL, p_username text DEFAULT NULL
) RETURNS void
    LANGUAGE plpgsql
AS $$
DECLARE
    v_id bigint;
    v_discarded timestamptz;
    v_reason text := btrim(coalesce(p_reason, ''));
BEGIN
    IF v_reason = '' THEN
        RAISE EXCEPTION 'Para descartar % hay que indicar el motivo.', p_evid_id;
    END IF;
    SELECT id, discarded_at INTO v_id, v_discarded
      FROM public.evidences WHERE evid_id = p_evid_id FOR UPDATE;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'No existe la evidencia %.', p_evid_id;
    END IF;
    IF v_discarded IS NOT NULL THEN
        RAISE EXCEPTION '% ya está descartada (desde el %).', p_evid_id, to_char(v_discarded, 'YYYY-MM-DD');
    END IF;
    PERFORM set_config('app.evidence_action', 'on', true);
    UPDATE public.evidences
       SET discarded_at = clock_timestamp(), discard_reason = v_reason
     WHERE id = v_id;
    PERFORM set_config('app.evidence_action', 'off', true);
    INSERT INTO public.evidence_events (evidence_id, action, reason, user_id, username)
    VALUES (v_id, 'discard', v_reason, p_user_id, p_username);
END
$$;

CREATE FUNCTION public.restore_evidence(
    p_evid_id text, p_note text DEFAULT NULL, p_user_id bigint DEFAULT NULL, p_username text DEFAULT NULL
) RETURNS void
    LANGUAGE plpgsql
AS $$
DECLARE
    v_id bigint;
    v_discarded timestamptz;
BEGIN
    SELECT id, discarded_at INTO v_id, v_discarded
      FROM public.evidences WHERE evid_id = p_evid_id FOR UPDATE;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'No existe la evidencia %.', p_evid_id;
    END IF;
    IF v_discarded IS NULL THEN
        RAISE EXCEPTION '% no está descartada.', p_evid_id;
    END IF;
    PERFORM set_config('app.evidence_action', 'on', true);
    UPDATE public.evidences SET discarded_at = NULL, discard_reason = NULL WHERE id = v_id;
    PERFORM set_config('app.evidence_action', 'off', true);
    INSERT INTO public.evidence_events (evidence_id, action, reason, user_id, username)
    VALUES (v_id, 'restore', nullif(btrim(coalesce(p_note, '')), ''), p_user_id, p_username);
END
$$;

-- Regla de §13: ninguna función de public queda ejecutable por PUBLIC.
REVOKE EXECUTE ON FUNCTION public.discard_evidence(text, text, bigint, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.restore_evidence(text, text, bigint, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.evidences_before_write() FROM PUBLIC;

-- --- 5: acciones del registro -------------------------------------------------------------------
ALTER TABLE admin.audit_log DROP CONSTRAINT audit_log_action_check;

ALTER TABLE admin.audit_log ADD CONSTRAINT audit_log_action_check CHECK (action IN (
    'login', 'login_failed', 'login_blocked', 'logout',
    'user_created', 'password_changed',
    'token_created', 'token_revoked',
    'document_uploaded', 'document_replaced',
    'pdf_link',
    'evidence_saved', 'evidence_edited', 'evidence_discarded', 'evidence_restored'
));

COMMENT ON TABLE public.evidence_events IS
    'Historial de descartes y restauraciones de evidencias, con quién (decisiones para la bitácora).';
