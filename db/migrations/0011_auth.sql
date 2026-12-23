-- 0011: inicio de sesión y registro de acciones (Paso API, tarea 2; CLAUDE.md §15).
--
-- Todo va en el esquema "admin", que la API de Supabase no expone. Además, RLS sin políticas y
-- sin permisos para anon/authenticated (si existen): solo el backend, propietario, lee y escribe.
--
-- - users: una cuenta por persona (investigador y desarrollador), contraseña con argon2id. El
--   hash lo calcula el backend; la base nunca ve la contraseña.
-- - sessions: tokens de sesión (web) y del procesador. Solo se guarda el SHA-256 del token.
--   Web: vence a las 12 h sin uso y a los 30 días como máximo (lo comprueba el backend con
--   last_used_at y expires_at). Procesador: no vence; vale hasta que se revoca.
-- - login_locks: bloqueo por nombre de usuario (exista o no, para no revelar qué cuentas
--   existen) tras 5 intentos fallidos en 15 minutos.
-- - audit_log: quién hizo qué y cuándo. No se modifica ni se borra.

CREATE SCHEMA IF NOT EXISTS admin;
REVOKE ALL ON SCHEMA admin FROM PUBLIC;

CREATE TABLE admin.users (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username            text NOT NULL UNIQUE
                        CHECK (username ~ '^[a-z0-9][a-z0-9._-]{2,39}$'),
    display_name        text CHECK (display_name IS NULL OR length(btrim(display_name)) > 0),
    password_hash       text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    created_at          timestamptz NOT NULL DEFAULT now(),
    password_changed_at timestamptz NOT NULL DEFAULT now(),
    disabled_at         timestamptz
);

COMMENT ON TABLE admin.users IS
    'Cuentas de la API. El nombre se guarda en minúsculas. La contraseña, solo como hash argon2id.';

CREATE TABLE admin.sessions (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES admin.users (id),
    token_hash   bytea NOT NULL UNIQUE CHECK (length(token_hash) = 32),
    kind         text NOT NULL CHECK (kind IN ('web', 'processor')),
    label        text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz,
    revoked_at   timestamptz,
    CHECK ((kind = 'web') = (expires_at IS NOT NULL))
);

CREATE INDEX sessions_user_idx ON admin.sessions (user_id);

COMMENT ON TABLE admin.sessions IS
    'Tokens de sesión (web: 12 h sin uso, 30 días como máximo) y del procesador (hasta revocarlos). '
    'Solo el SHA-256 del token.';

CREATE TABLE admin.login_locks (
    username     text PRIMARY KEY,
    count_from   timestamptz,
    locked_until timestamptz
);

COMMENT ON TABLE admin.login_locks IS
    'Bloqueo por nombre de usuario tras 5 intentos fallidos en 15 minutos. count_from: desde cuándo '
    'se cuentan los fallos (se reinicia al entrar bien o al terminar un bloqueo; nulo = últimos 15 min).';

CREATE TABLE admin.audit_log (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at       timestamptz NOT NULL DEFAULT now(),
    user_id  bigint REFERENCES admin.users (id),
    username text NOT NULL,
    action   text NOT NULL CHECK (action IN (
        'login', 'login_failed', 'login_blocked', 'logout',
        'user_created', 'password_changed',
        'token_created', 'token_revoked',
        'document_uploaded', 'document_replaced'
    )),
    origin   text NOT NULL CHECK (origin IN ('api', 'command')),
    detail   jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX audit_log_at_idx ON admin.audit_log (at);
CREATE INDEX audit_log_failures_idx ON admin.audit_log (username, at) WHERE action = 'login_failed';

COMMENT ON TABLE admin.audit_log IS
    'Registro de acciones: quién (user_id y nombre usado), qué, cuándo y desde dónde (api o comando). '
    'No se modifica ni se borra.';

CREATE FUNCTION admin.refuse_change() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '%', TG_ARGV[0];
END
$$;

REVOKE EXECUTE ON FUNCTION admin.refuse_change() FROM PUBLIC;

CREATE TRIGGER audit_log_read_only
    BEFORE UPDATE OR DELETE ON admin.audit_log
    FOR EACH ROW EXECUTE FUNCTION admin.refuse_change(
        'El registro de acciones no se modifica ni se borra.');

CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON admin.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION admin.refuse_change(
        'El registro de acciones no se vacía.');

-- Defensa en profundidad: RLS sin políticas y sin permisos para los roles de la API de Supabase.
ALTER TABLE admin.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin.login_locks ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin.audit_log ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA admin FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA admin FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA admin FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA admin FROM %I', r);
        END IF;
    END LOOP;
END
$$;
