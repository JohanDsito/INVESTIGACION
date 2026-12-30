-- 0021: contador de créditos de la búsqueda web (CLAUDE.md §21, tarea 1; ajuste del 30 dic. 2026).
--
-- Una fila por mes y buscador ('tavily' o 'brave') con los créditos gastados. Es lo único que se guarda
-- de la búsqueda web: **nunca la consulta ni los resultados**. El mes es el de Colombia (America/Bogota),
-- así el contador vuelve a 0 el día 1.
-- Solo agrega una tabla en el esquema admin (que la API de Supabase no expone): no toca otras tablas ni
-- la regla de acciones del registro.

CREATE TABLE admin.web_search_usage (
    month date NOT NULL CHECK (extract(day FROM month) = 1),
    provider text NOT NULL CHECK (provider IN ('tavily', 'brave')),
    credits integer NOT NULL DEFAULT 0 CHECK (credits >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (month, provider)
);

COMMENT ON TABLE admin.web_search_usage IS
    'Créditos gastados en la búsqueda web por mes (de Colombia) y buscador. Sin consultas ni resultados.';

-- Defensa en profundidad: RLS sin políticas y sin permisos para los roles de la API de Supabase.
ALTER TABLE admin.web_search_usage ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON admin.web_search_usage FROM %I', r);
        END IF;
    END LOOP;
END
$$;
