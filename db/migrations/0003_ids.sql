-- 0003: DOC_ID y EVID_ID compatibles con la matriz (CLAUDE.md §13).
--
-- Los asigna el sistema con next_id(), que usa una fila por tipo en id_counters en lugar de
-- una secuencia: UPDATE ... RETURNING bloquea la fila hasta el final de la transacción, así
-- que dos usuarios a la vez nunca reciben el mismo número y, si la transacción falla, el
-- número no se consume (no hay huecos). Una secuencia de PostgreSQL sí dejaría huecos.
--
-- Un contador nunca baja: next_id() no reutiliza un número aunque se borre el registro.
-- Un ID escrito a mano (p. ej. un DOC_ID de la matriz) se acepta; si es mayor que el
-- contador, el contador sube hasta él.

CREATE TABLE public.id_counters (
    kind       text PRIMARY KEY CHECK (kind IN ('DOC', 'EVID')),
    last_value integer NOT NULL CHECK (last_value >= 0)
);

-- La matriz llega hoy hasta DOC-063 y no tiene evidencias. Si la base ya tiene documentos
-- con un número mayor, el contador arranca en él.
INSERT INTO public.id_counters (kind, last_value)
SELECT 'DOC', greatest(63, coalesce(max(substring(doc_id FROM 5)::integer), 0))
FROM public.documents;
INSERT INTO public.id_counters (kind, last_value) VALUES ('EVID', 0);

-- "DOC-064"; desde 1000 sin truncar ("DOC-1000").
CREATE FUNCTION public.format_id(kind text, number integer) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
    RETURN kind || '-' || lpad(number::text, greatest(3, length(number::text)), '0');

CREATE FUNCTION public.next_id(p_kind text) RETURNS text
    LANGUAGE plpgsql
AS $$
DECLARE
    v_number integer;
BEGIN
    UPDATE public.id_counters
       SET last_value = last_value + 1
     WHERE kind = p_kind
    RETURNING last_value INTO v_number;
    IF v_number IS NULL THEN
        RAISE EXCEPTION 'Tipo de identificador desconocido: % (se esperaba DOC o EVID)', p_kind;
    END IF;
    RETURN public.format_id(p_kind, v_number);
END
$$;

-- Sube el contador si un ID escrito a mano es mayor. Nunca lo baja.
CREATE FUNCTION public.bump_id_counter(p_kind text, p_id text) RETURNS void
    LANGUAGE sql
BEGIN ATOMIC
    UPDATE public.id_counters
       SET last_value = substring(p_id FROM length(p_kind) + 2)::integer
     WHERE kind = p_kind
       AND p_id ~ ('^' || p_kind || '-[0-9]{3,}$')
       AND substring(p_id FROM length(p_kind) + 2)::integer > last_value;
END;

-- documents: DOC_ID vacío → el siguiente libre; DOC_ID a mano → el contador sube si hace falta.
CREATE FUNCTION public.documents_assign_doc_id() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.doc_id IS NULL THEN
        NEW.doc_id := public.next_id('DOC');
    ELSE
        PERFORM public.bump_id_counter('DOC', NEW.doc_id);
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER documents_assign_doc_id
    BEFORE INSERT OR UPDATE OF doc_id ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.documents_assign_doc_id();

COMMENT ON TABLE public.id_counters IS
    'Último número asignado de DOC_ID y EVID_ID. Solo sube (next_id, IDs a mano, sincronizar-ids).';
COMMENT ON FUNCTION public.next_id(text) IS
    'Siguiente DOC_ID o EVID_ID, sin huecos ni repetidos; se deshace si la transacción falla.';
