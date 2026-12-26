-- 0015: traza del verificador en la evidencia (Paso 4, tarea 6; decisión del 26 dic. 2026).
--
-- Al guardar una cita escrita a mano desde el verificador, la evidencia conserva la cita tal
-- como la escribió el investigador (`quote`) y, además, el pasaje real que encontró el
-- verificador en el documento y su parecido (0–100). Así queda la traza de dónde salió.
--
-- 1. Dos columnas nuevas en `evidences`, vacías en las evidencias guardadas desde un fragmento.
--    Van juntas: las dos llenas o las dos vacías.
-- 2. Como la cita y las páginas, no se cambian después de guardar (se reemplaza la función del
--    disparador de 0013 con las dos columnas más; el resto es igual).
-- 3. La vista `evidences_active` se vuelve a crear para que tenga las columnas nuevas (y
--    `printed_needs_review`, de 0013); las que ya tenía quedan iguales y en el mismo orden.
--
-- No borra ni modifica filas.

-- --- 1: columnas -----------------------------------------------------------------------------
ALTER TABLE public.evidences
    ADD COLUMN verifier_passage    text,
    ADD COLUMN verifier_similarity numeric(4, 1),
    ADD CONSTRAINT evidences_verifier_trace_check CHECK (
        (verifier_passage IS NULL AND verifier_similarity IS NULL)
        OR (verifier_passage IS NOT NULL AND verifier_similarity IS NOT NULL
            AND btrim(verifier_passage) <> '' AND verifier_similarity BETWEEN 0 AND 100)
    );

COMMENT ON COLUMN public.evidences.verifier_passage IS
    'Pasaje real que encontró el verificador para la cita escrita a mano (vacío si se guardó desde un fragmento).';
COMMENT ON COLUMN public.evidences.verifier_similarity IS
    'Parecido (0–100) entre la cita escrita y el pasaje encontrado.';

-- --- 2: la traza no se cambia ------------------------------------------------------------------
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
       OR NEW.printed_needs_review IS DISTINCT FROM OLD.printed_needs_review
       OR NEW.verifier_passage IS DISTINCT FROM OLD.verifier_passage
       OR NEW.verifier_similarity IS DISTINCT FROM OLD.verifier_similarity THEN
        RAISE EXCEPTION 'La cita, el documento, las páginas y la traza del verificador de % no se cambian (trazabilidad): '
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
-- CREATE OR REPLACE conserva los permisos; se repite por la regla de §13.
REVOKE EXECUTE ON FUNCTION public.evidences_before_write() FROM PUBLIC;

-- --- 3: vista de las activas con las columnas nuevas -------------------------------------------
CREATE OR REPLACE VIEW public.evidences_active WITH (security_invoker = true) AS
    SELECT * FROM public.evidences WHERE discarded_at IS NULL;
