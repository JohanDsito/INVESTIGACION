-- 0014: nombres de los estatutos de evidencia (Paso 4, tarea 6; decisión del 26 dic. 2026).
--
-- La hoja «00 Manual Uso» de la matriz tiene la tabla «Estatuto epistemológico de la evidencia y
-- subtipos operativos»: código, categoría, definición operacional y uso, para ED, ES, EC, IR, HP,
-- EN y NA (los mismos de la hoja 12) y subtipos como EC-T. El formulario muestra
-- «ED · <categoría>». Los textos son material del cliente: la tabla nace vacía y la llena
-- `cargar-codigos` desde la matriz, en solo lectura, como los códigos teóricos.
--
-- Solo agrega una tabla: no toca filas ni tablas existentes. La lista de valores permitidos
-- en evidences.evidence_status sigue igual (los subtipos no son valores de la hoja 12).

CREATE TABLE public.evidence_statuses (
    code                   text PRIMARY KEY CHECK (
        code IN ('ED', 'ES', 'EC', 'IR', 'HP', 'EN', 'NA')
        OR code ~ '^(ED|ES|EC|IR|HP|EN|NA)-[A-Z]+$'
    ),
    -- Un subtipo («EC-T») apunta a su estatuto («EC»); un estatuto no tiene padre.
    parent_code            text REFERENCES public.evidence_statuses (code) ON DELETE RESTRICT,
    position               integer NOT NULL CHECK (position >= 1),  -- orden en la hoja 00
    category               text NOT NULL CHECK (btrim(category) <> ''),  -- Categoría
    operational_definition text,  -- Definición operacional
    usage                  text,  -- Uso
    updated_at             timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT evidence_statuses_parent_check CHECK (
        (code IN ('ED', 'ES', 'EC', 'IR', 'HP', 'EN', 'NA') AND parent_code IS NULL)
        OR (parent_code IS NOT NULL AND code LIKE parent_code || '-%')
    )
);
CREATE TRIGGER evidence_statuses_set_updated_at
    BEFORE UPDATE ON public.evidence_statuses
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

COMMENT ON TABLE public.evidence_statuses IS
    'Estatutos de evidencia y sus subtipos, de la hoja «00 Manual Uso» (se cargan con cargar-codigos).';

-- Seguridad (regla de §13): RLS sin políticas y nada para los roles de la API de Supabase.
ALTER TABLE public.evidence_statuses ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.evidence_statuses FROM %I', r);
        END IF;
    END LOOP;
END
$$;
