-- 0006: espacio usado con aviso del 80 % y seguridad (CLAUDE.md §13).
--
-- Espacio: el plan gratis de Supabase da 0,5 GB de base de datos (500.000.000 bytes). El
-- límite y el umbral del aviso se guardan aquí y se pueden cambiar con un UPDATE.
-- Las funciones van en el esquema "admin" y no en "public": Supabase expone como servicio
-- (RPC) las funciones de "public".
--
-- Seguridad: solo el backend, con su credencial (propietaria de las tablas), lee y escribe.
--   1. RLS activo en todas las tablas de "public", sin políticas: cualquier otro rol ve 0 filas.
--   2. En Supabase, los roles "anon" y "authenticated" reciben por defecto todos los permisos
--      sobre lo que se crea en "public", y PUBLIC puede ejecutar cualquier función. Se quitan.
-- Toda migración futura que cree tablas o funciones en "public" debe activar RLS y quitar
-- EXECUTE a PUBLIC; la prueba test_storage_security_db.py lo comprueba.

CREATE SCHEMA IF NOT EXISTS admin;

-- --- Espacio ---------------------------------------------------------------------------------

CREATE TABLE admin.storage_settings (
    id          boolean PRIMARY KEY DEFAULT true CHECK (id),  -- una sola fila
    limit_bytes bigint  NOT NULL CHECK (limit_bytes > 0),
    warn_ratio  numeric NOT NULL CHECK (warn_ratio > 0 AND warn_ratio <= 1),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
INSERT INTO admin.storage_settings (limit_bytes, warn_ratio) VALUES (500000000, 0.80);
CREATE TRIGGER storage_settings_set_updated_at
    BEFORE UPDATE ON admin.storage_settings
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

COMMENT ON TABLE admin.storage_settings IS
    'Límite de la base (bytes) y umbral del aviso (fracción). Por defecto 0,5 GB y 80 %.';

-- Bytes usados por toda la base (lo que cuenta Supabase), límite, umbral y si hay aviso.
CREATE FUNCTION admin.storage_usage()
RETURNS TABLE (
    used_bytes  bigint,
    limit_bytes bigint,
    warn_bytes  bigint,
    used_ratio  double precision,
    warning     boolean
)
LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT u.used,
           s.limit_bytes,
           floor(s.limit_bytes * s.warn_ratio)::bigint,
           u.used::double precision / s.limit_bytes,
           u.used >= s.limit_bytes * s.warn_ratio
    FROM admin.storage_settings s
    CROSS JOIN (SELECT pg_database_size(current_database()) AS used) u;
END;

-- Tamaño de cada tabla de "public": datos (con TOAST) e índices, de mayor a menor.
CREATE FUNCTION admin.table_sizes()
RETURNS TABLE (
    table_name  text,
    table_bytes bigint,
    index_bytes bigint,
    total_bytes bigint
)
LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT c.relname::text,
           pg_table_size(c.oid),
           pg_indexes_size(c.oid),
           pg_table_size(c.oid) + pg_indexes_size(c.oid)
    FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
    ORDER BY 4 DESC, 1;
END;

REVOKE EXECUTE ON FUNCTION admin.storage_usage(), admin.table_sizes() FROM PUBLIC;

-- --- Seguridad -------------------------------------------------------------------------------

-- 1. RLS en todas las tablas de "public" (sin políticas).
DO $$
DECLARE
    t record;
BEGIN
    FOR t IN
        SELECT c.relname
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.relname);
    END LOOP;
END
$$;

-- 2. Nadie salvo el propietario ejecuta las funciones de "public".
DO $$
DECLARE
    f record;
BEGIN
    FOR f IN
        SELECT p.oid::regprocedure AS signature
        FROM pg_catalog.pg_proc p
        JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND NOT EXISTS (  -- las de extensiones no son del proyecto
              SELECT 1 FROM pg_catalog.pg_depend d
              WHERE d.classid = 'pg_catalog.pg_proc'::regclass AND d.objid = p.oid
                AND d.deptype = 'e')
    LOOP
        EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', f.signature);
    END LOOP;
END
$$;

-- 3. Roles de la API de Supabase (solo si existen: en una base de prueba no están).
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
            -- Lo que se cree después en "public" con este mismo rol tampoco les llega.
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %I', r);
        END IF;
    END LOOP;
END
$$;
