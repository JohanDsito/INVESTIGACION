-- 0004: códigos teóricos, riesgos, hipótesis y evidencias (hoja 09), con descarte y restauración.
--
-- Material del cliente: los códigos de la hoja 02 y la lista de riesgos de la hoja 12 NO se
-- escriben aquí; las tablas nacen vacías y se llenan con "python -m api.db cargar-codigos".
-- Las listas cortas que ya están en CLAUDE.md §3 (estatuto, fuente primaria, verificación,
-- fuerza, hipótesis) van como restricciones fijas, con el texto exacto de la hoja 12.

-- --- Códigos teóricos (hoja 02) ----------------------------------------------------------------
CREATE TABLE public.theory_codes (
    code                   text PRIMARY KEY CHECK (code ~ '^[A-Z]+(-[A-Z]+)*$'),
    position               integer NOT NULL CHECK (position >= 1),  -- orden en la hoja 02
    category               text,  -- Categoría
    operational_definition text,  -- Definición operacional
    minimum_evidence       text,  -- Evidencia mínima (umbral probatorio, Fase 3)
    code_when              text,  -- Codificar cuando...
    do_not_code_when       text,  -- No codificar cuando...
    error_prohibition      text,  -- Error/prohibición
    allowed_statuses       text,  -- Estatus permitidos
    main_sheet             text,  -- Hoja principal
    theoretical_basis      text,  -- Fundamento teórico
    updated_at             timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER theory_codes_set_updated_at
    BEFORE UPDATE ON public.theory_codes
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- --- Riesgos epistemológicos (hoja 12, columna RiesgoEpistemologico) ---------------------------
CREATE TABLE public.epistemic_risks (
    value    text PRIMARY KEY CHECK (btrim(value) <> ''),
    position integer NOT NULL CHECK (position >= 1)
);

-- --- Hipótesis -----------------------------------------------------------------------------------
-- Solo los códigos (ya listados en CLAUDE.md §3); los textos de la hoja 03 no se copian.
CREATE TABLE public.hypotheses (
    code  text PRIMARY KEY CHECK (code ~ '^HP-(G|[0-9]{2})$'),
    label text
);
INSERT INTO public.hypotheses (code)
VALUES ('HP-G'), ('HP-01'), ('HP-02'), ('HP-03'), ('HP-04'), ('HP-05');

-- --- Evidencias: una fila = una fila de la hoja 09 ---------------------------------------------
-- "Documento" (columna C) es una fórmula en la hoja 09: no se guarda.
CREATE TABLE public.evidences (
    id                       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    evid_id                  text NOT NULL UNIQUE CHECK (evid_id ~ '^EVID-[0-9]{3,}$'),
    document_id              bigint NOT NULL REFERENCES public.documents (id) ON DELETE RESTRICT,
    registered_on            date NOT NULL DEFAULT current_date,               -- Fecha de registro
    evidence_status          text CHECK (evidence_status IN ('ED', 'ES', 'EC', 'IR', 'HP', 'EN', 'NA')),
    primary_source_consulted text CHECK (primary_source_consulted IN ('No', 'Parcial', 'Sí')),
    quote                    text NOT NULL CHECK (btrim(quote) <> ''),         -- Cita / extracto probatorio
    page_locator             text,                                             -- Página / párrafo
    claim                    text,                                             -- Afirmación que sustenta u objeta
    theory_code              text REFERENCES public.theory_codes (code) ON UPDATE CASCADE,
    hypothesis               text REFERENCES public.hypotheses (code) ON UPDATE CASCADE,
    contrast_doc_id          text CHECK (contrast_doc_id ~ '^DOC-[0-9]{3,}$'), -- puede estar solo en la matriz
    verification_status      text NOT NULL DEFAULT 'Pendiente' CHECK (verification_status IN (
                                 'Pendiente', 'Verificada', 'Contrastada', 'Refutada',
                                 'Requiere fuente primaria')),
    support_strength         text CHECK (support_strength IN (                -- guion largo U+2014
                                 'E1 — Directa', 'E2 — Convergente', 'E3 — Inferencia relacional',
                                 'E4 — Hipótesis abierta')),
    epistemic_risk           text REFERENCES public.epistemic_risks (value) ON UPDATE CASCADE,
    locator                  text,                                             -- Localizador / URL / archivo
    notes                    text,                                             -- Observaciones

    -- Trazabilidad (R2): fragmento de origen (se vacía si se reprocesa el documento) y copia
    -- de las páginas en el momento de guardar, que no cambia aunque cambie el fragmento.
    chunk_id                 bigint REFERENCES public.chunks (id) ON DELETE SET NULL,
    pdf_page_start           integer CHECK (pdf_page_start >= 1),
    pdf_page_end             integer,
    printed_page_start       text,
    printed_page_end         text,
    printed_confidence_start text CHECK (printed_confidence_start IN ('high', 'inferred', 'manual', 'none')),
    printed_confidence_end   text CHECK (printed_confidence_end IN ('high', 'inferred', 'manual', 'none')),

    -- Exportación a la hoja 09 (Paso 5): última vez que la fila se exportó.
    exported_at              timestamptz,

    -- Descarte (las evidencias no se borran). Solo con discard_evidence() / restore_evidence().
    discarded_at             timestamptz,
    discard_reason           text,

    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),

    CHECK (pdf_page_start IS NULL OR pdf_page_end IS NULL OR pdf_page_start <= pdf_page_end),
    CONSTRAINT evidences_discard_complete CHECK (
        (discarded_at IS NULL AND discard_reason IS NULL)
        OR (discarded_at IS NOT NULL AND btrim(discard_reason) <> '')
    )
);
CREATE INDEX evidences_document_idx ON public.evidences (document_id);
CREATE INDEX evidences_chunk_idx ON public.evidences (chunk_id);

-- Historial de decisiones de descarte y restauración (alimenta la bitácora reflexiva).
-- No se edita ni se borra.
CREATE TABLE public.evidence_events (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    evidence_id bigint NOT NULL REFERENCES public.evidences (id) ON DELETE RESTRICT,
    action      text NOT NULL CHECK (action IN ('discard', 'restore')),
    reason      text,  -- motivo al descartar (obligatorio); nota opcional al restaurar
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (action <> 'discard' OR btrim(reason) <> '')
);
CREATE INDEX evidence_events_evidence_idx ON public.evidence_events (evidence_id);

-- --- Reglas de escritura de evidences ---------------------------------------------------------
CREATE FUNCTION public.evidences_before_write() RETURNS trigger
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
    IF NOT v_action AND (NEW.discarded_at IS DISTINCT FROM OLD.discarded_at
                         OR NEW.discard_reason IS DISTINCT FROM OLD.discard_reason) THEN
        RAISE EXCEPTION 'Para descartar o restaurar una evidencia usa discard_evidence() o '
                        'restore_evidence(): así queda registrada la decisión.';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END
$$;

CREATE TRIGGER evidences_before_write
    BEFORE INSERT OR UPDATE ON public.evidences
    FOR EACH ROW EXECUTE FUNCTION public.evidences_before_write();

CREATE FUNCTION public.refuse_delete() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '%', TG_ARGV[0];
END
$$;

CREATE TRIGGER evidences_no_delete
    BEFORE DELETE ON public.evidences
    FOR EACH ROW EXECUTE FUNCTION public.refuse_delete(
        'Las evidencias no se borran: descártala con discard_evidence(EVID_ID, motivo).');

CREATE TRIGGER evidence_events_read_only
    BEFORE UPDATE OR DELETE ON public.evidence_events
    FOR EACH ROW EXECUTE FUNCTION public.refuse_delete(
        'El historial de descartes y restauraciones no se modifica ni se borra.');

-- --- Descartar y restaurar ------------------------------------------------------------------
CREATE FUNCTION public.discard_evidence(p_evid_id text, p_reason text) RETURNS void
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
    INSERT INTO public.evidence_events (evidence_id, action, reason) VALUES (v_id, 'discard', v_reason);
END
$$;

CREATE FUNCTION public.restore_evidence(p_evid_id text, p_note text DEFAULT NULL) RETURNS void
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
    INSERT INTO public.evidence_events (evidence_id, action, reason)
    VALUES (v_id, 'restore', nullif(btrim(coalesce(p_note, '')), ''));
END
$$;

-- --- Vistas -------------------------------------------------------------------------------------
-- Lo que se usa por defecto (búsquedas, paneles, exportaciones nuevas): sin descartadas.
-- La tabla evidences, con filtro por discarded_at, muestra todo.
CREATE VIEW public.evidences_active WITH (security_invoker = true) AS
    SELECT * FROM public.evidences WHERE discarded_at IS NULL;

-- Descartadas que ya se habían exportado: la siguiente exportación debe avisar.
CREATE VIEW public.evidences_export_warnings WITH (security_invoker = true) AS
    SELECT evid_id,
           exported_at,
           discarded_at,
           discard_reason,
           format('%s fue descartada: actualiza esa fila en tu matriz', evid_id) AS message
      FROM public.evidences
     WHERE discarded_at IS NOT NULL AND exported_at IS NOT NULL;

COMMENT ON TABLE public.evidences IS
    'Una fila de la hoja 09. No se borra: se descarta (discard_evidence) y se puede restaurar.';
COMMENT ON TABLE public.evidence_events IS
    'Historial de descartes y restauraciones de evidencias (decisiones para la bitácora).';
COMMENT ON TABLE public.theory_codes IS
    'Códigos de la hoja 02. Material del cliente: se cargan con cargar-codigos, no se versionan.';
COMMENT ON TABLE public.epistemic_risks IS
    'Valores de "Riesgo epistemológico" (hoja 12). Se cargan con cargar-codigos.';
