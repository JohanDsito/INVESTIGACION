"""Cuentas, sesiones, bloqueo y registro de acciones contra la base (Paso API, tarea 2)."""

import psycopg
import pytest

from api.auth import (
    AuthError,
    LoginBlocked,
    LoginFailed,
    PasswordError,
    authenticate,
    change_password,
    create_processor_token,
    create_user,
    list_tokens,
    login,
    logout,
    revoke_token,
    revoke_user_tokens,
)

pytestmark = pytest.mark.postgres

PW = "clave de prueba larga"
PW2 = "otra clave de prueba"


@pytest.fixture
def conn(migrated_db):
    """En autocommit: cada intento con su propia hora (now()), como cada petición de la API."""
    with psycopg.connect(migrated_db, autocommit=True) as c:
        create_user(c, "investigador", PW, "Investigador")
        create_user(c, "desarrollador", PW2)
        yield c


def _audit(conn, action=None):
    q = "SELECT username, action, origin, user_id FROM admin.audit_log"
    rows = conn.execute(q + (" WHERE action = %s" if action else "") + " ORDER BY id", (action,) if action else ()).fetchall()
    return rows


def _fail(conn, username, times):
    for _ in range(times):
        with pytest.raises(LoginFailed):
            login(conn, username, "contraseña equivocada")


# --- Cuentas ------------------------------------------------------------------------------------


def test_create_user_normalizes_and_records(conn):
    create_user(conn, "  Ana.Perez ", "una clave larguísima")
    row = conn.execute("SELECT username, password_hash FROM admin.users WHERE username = 'ana.perez'").fetchone()
    assert row[1].startswith("$argon2id$")
    assert ("ana.perez", "user_created", "command") in [r[:3] for r in _audit(conn)]


def test_two_separate_accounts(conn):
    a = login(conn, "investigador", PW)
    b = login(conn, "desarrollador", PW2)
    assert a.principal.user_id != b.principal.user_id
    with pytest.raises(LoginFailed):
        login(conn, "investigador", PW2)  # cada cuenta con su propia contraseña


@pytest.mark.parametrize("name", ["ab", "con espacio", "ñandú", "-empieza", "x" * 41])
def test_bad_usernames_are_rejected(conn, name):
    with pytest.raises(AuthError, match="nombre de usuario"):
        create_user(conn, name, PW)


def test_duplicate_username_ignores_case(conn):
    with pytest.raises(AuthError, match="Ya existe"):
        create_user(conn, "INVESTIGADOR", PW)


def test_short_password_is_rejected(conn):
    with pytest.raises(PasswordError):
        create_user(conn, "nuevo", "corta")


# --- Inicio de sesión ---------------------------------------------------------------------------


def test_login_opens_a_web_session_and_records_who(conn):
    result = login(conn, "Investigador", PW)
    assert result.principal.username == "investigador"
    assert result.principal.kind == "web"
    days = conn.execute("SELECT extract(epoch FROM %s - now()) / 86400", (result.expires_at,)).fetchone()[0]
    assert 29.9 < float(days) <= 30
    who = authenticate(conn, result.token)
    assert who is not None and who.user_id == result.principal.user_id
    assert _audit(conn, "login")[-1][:3] == ("investigador", "login", "api")


def test_only_the_token_hash_is_stored(conn):
    result = login(conn, "investigador", PW)
    stored = conn.execute("SELECT token_hash FROM admin.sessions WHERE id = %s", (result.principal.session_id,)).fetchone()[0]
    assert len(stored) == 32 and result.token.encode() not in bytes(stored)


def test_wrong_password_and_unknown_user_look_the_same(conn):
    with pytest.raises(LoginFailed):
        login(conn, "investigador", "contraseña equivocada")
    with pytest.raises(LoginFailed):
        login(conn, "nadie", "contraseña equivocada")
    failed = _audit(conn, "login_failed")
    assert [(r[0], r[3] is not None) for r in failed] == [("investigador", True), ("nadie", False)]


def test_five_failures_block_for_fifteen_minutes(conn):
    _fail(conn, "investigador", 5)
    with pytest.raises(LoginBlocked) as blocked:
        login(conn, "investigador", PW)  # ni con la contraseña correcta
    minutes = conn.execute("SELECT extract(epoch FROM %s - now()) / 60", (blocked.value.until,)).fetchone()[0]
    assert 14.9 < float(minutes) <= 15
    assert _audit(conn, "login_blocked")
    login(conn, "desarrollador", PW2)  # la otra cuenta no se bloquea


def test_four_failures_do_not_block(conn):
    _fail(conn, "investigador", 4)
    login(conn, "investigador", PW)


def test_unknown_users_are_blocked_too(conn):
    _fail(conn, "nadie", 5)
    with pytest.raises(LoginBlocked):
        login(conn, "nadie", "lo que sea")


def test_after_the_lock_the_count_starts_again(conn):
    _fail(conn, "investigador", 5)
    # Fin del bloqueo simulado: como lo deja login() al bloquear (count_from = locked_until).
    conn.execute("UPDATE admin.login_locks SET locked_until = now(), count_from = now() "
                 "WHERE username = 'investigador'")  # fmt: skip
    _fail(conn, "investigador", 1)  # los 5 de antes ya no cuentan
    login(conn, "investigador", PW)


def test_failures_older_than_fifteen_minutes_do_not_count(conn):
    for _ in range(4):
        conn.execute("INSERT INTO admin.audit_log (at, username, action, origin) "
                     "VALUES (now() - interval '16 minutes', 'investigador', 'login_failed', 'api')")  # fmt: skip
    _fail(conn, "investigador", 4)
    login(conn, "investigador", PW)


def test_a_success_resets_the_count(conn):
    _fail(conn, "investigador", 4)
    login(conn, "investigador", PW)
    _fail(conn, "investigador", 4)
    login(conn, "investigador", PW)


# --- Vencimiento y cierre de sesión ------------------------------------------------------------


def test_session_expires_after_twelve_idle_hours(conn):
    result = login(conn, "investigador", PW)
    sid = result.principal.session_id
    conn.execute("UPDATE admin.sessions SET last_used_at = now() - interval '11 hours 59 minutes' WHERE id = %s", (sid,))
    assert authenticate(conn, result.token) is not None  # y renueva last_used_at
    conn.execute("UPDATE admin.sessions SET last_used_at = now() - interval '12 hours 1 minute' WHERE id = %s", (sid,))
    assert authenticate(conn, result.token) is None


def test_session_expires_after_thirty_days_even_if_used(conn):
    result = login(conn, "investigador", PW)
    conn.execute("UPDATE admin.sessions SET expires_at = now() - interval '1 second' WHERE id = %s",
                 (result.principal.session_id,))  # fmt: skip
    assert authenticate(conn, result.token) is None


def test_use_renews_last_used_at_at_most_once_a_minute(conn):
    result = login(conn, "investigador", PW)
    sid = result.principal.session_id
    conn.execute("UPDATE admin.sessions SET last_used_at = now() - interval '30 seconds' WHERE id = %s", (sid,))
    before = conn.execute("SELECT last_used_at FROM admin.sessions WHERE id = %s", (sid,)).fetchone()[0]
    authenticate(conn, result.token)
    assert conn.execute("SELECT last_used_at FROM admin.sessions WHERE id = %s", (sid,)).fetchone()[0] == before
    conn.execute("UPDATE admin.sessions SET last_used_at = now() - interval '2 minutes' WHERE id = %s", (sid,))
    authenticate(conn, result.token)
    assert conn.execute("SELECT last_used_at > now() - interval '1 second' FROM admin.sessions WHERE id = %s",
                        (sid,)).fetchone()[0]  # fmt: skip


def test_logout_invalidates_the_token(conn):
    result = login(conn, "investigador", PW)
    logout(conn, result.principal)
    assert authenticate(conn, result.token) is None
    assert _audit(conn, "logout")[-1][0] == "investigador"


def test_garbage_tokens_are_rejected(conn):
    for token in ("", "x", "a" * 500):
        assert authenticate(conn, token) is None


def test_disabled_accounts_cannot_log_in_and_lose_their_tokens(conn):
    result = login(conn, "investigador", PW)
    _, proc = create_processor_token(conn, "investigador")
    conn.execute("UPDATE admin.users SET disabled_at = now() WHERE username = 'investigador'")
    assert authenticate(conn, result.token) is None
    assert authenticate(conn, proc) is None
    with pytest.raises(LoginFailed):
        login(conn, "investigador", PW)


# --- Contraseñas y tokens del procesador --------------------------------------------------------


def test_change_password_closes_web_sessions_but_not_processor_tokens(conn):
    web = login(conn, "investigador", PW)
    _, proc = create_processor_token(conn, "investigador", "PC del investigador")
    _fail(conn, "investigador", 5)
    assert change_password(conn, "investigador", "contraseña nueva y larga") == 1
    assert authenticate(conn, web.token) is None
    assert authenticate(conn, proc) is not None
    login(conn, "investigador", "contraseña nueva y larga")  # y quitó el bloqueo
    with pytest.raises(LoginFailed):
        login(conn, "investigador", PW)


def test_processor_token_does_not_expire_until_revoked(conn):
    token_id, token = create_processor_token(conn, "investigador", "PC del investigador")
    conn.execute("UPDATE admin.sessions SET created_at = now() - interval '2 years', "
                 "last_used_at = now() - interval '1 year' WHERE id = %s", (token_id,))  # fmt: skip
    who = authenticate(conn, token)
    assert who is not None and who.kind == "processor" and who.username == "investigador"
    assert [r[0] for r in list_tokens(conn, "investigador")] == [token_id]
    assert revoke_token(conn, token_id) == "investigador"
    assert authenticate(conn, token) is None
    with pytest.raises(AuthError):
        revoke_token(conn, token_id)
    actions = [r[1] for r in _audit(conn)]
    assert "token_created" in actions and "token_revoked" in actions


def test_revoke_everything_of_an_account(conn):
    web = login(conn, "investigador", PW)
    _, proc = create_processor_token(conn, "investigador")
    other = login(conn, "desarrollador", PW2)
    assert revoke_user_tokens(conn, "investigador") == 2
    assert authenticate(conn, web.token) is None and authenticate(conn, proc) is None
    assert authenticate(conn, other.token) is not None


def test_processor_token_for_unknown_user(conn):
    with pytest.raises(AuthError, match="No existe la cuenta"):
        create_processor_token(conn, "nadie")


# --- Registro de acciones -----------------------------------------------------------------------


def test_audit_log_cannot_be_changed(conn):
    login(conn, "investigador", PW)
    for statement in ("UPDATE admin.audit_log SET username = 'otro'", "DELETE FROM admin.audit_log",
                      "TRUNCATE admin.audit_log"):  # fmt: skip
        with pytest.raises(psycopg.errors.RaiseException, match="registro de acciones"):
            conn.execute(statement)
    assert conn.execute("SELECT count(*) FROM admin.audit_log").fetchone()[0] >= 3
