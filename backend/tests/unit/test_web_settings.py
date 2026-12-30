"""Configuración de la API (sin base de datos)."""

import pytest

from api.db.config import ConfigError
from api.web.settings import POOL_MAX_DEFAULT, load_settings, parse_version

URL = "postgresql://usuario:clave-secreta@db.example.org:5432/postgres"


def test_reads_database_url_and_defaults(tmp_path):
    s = load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "no.env")
    assert s.database["host"] == "db.example.org"
    assert s.database["connect_timeout"] == "15"
    assert s.pool_max == POOL_MAX_DEFAULT
    assert s.docs is False


def test_password_is_not_in_the_repr(tmp_path):
    s = load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "no.env")
    assert "clave-secreta" not in repr(s)


def test_missing_url_fails_in_spanish(tmp_path):
    with pytest.raises(ConfigError, match="Falta DATABASE_URL"):
        load_settings({}, env_file=tmp_path / "no.env")


def test_env_file_is_used_when_the_variable_is_missing(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL={URL}\n", encoding="utf-8")
    assert load_settings({}, env_file=env).database["dbname"] == "postgres"


def test_invalid_url_does_not_repeat_it(tmp_path):
    with pytest.raises(ConfigError) as info:
        load_settings({"DATABASE_URL": "postgresql://u:clave-secreta@h:notaport/x?bad=="}, env_file=tmp_path / "n")
    assert "clave-secreta" not in str(info.value)


@pytest.mark.parametrize("value, ok", [("1", True), ("10", True), ("0", False), ("11", False), ("cuatro", False)])
def test_pool_size_is_checked(tmp_path, value, ok):
    environ = {"DATABASE_URL": URL, "API_POOL_MAX": value}
    if ok:
        assert load_settings(environ, env_file=tmp_path / "n").pool_max == int(value)
    else:
        with pytest.raises(ConfigError, match="API_POOL_MAX"):
            load_settings(environ, env_file=tmp_path / "n")


def test_docs_only_when_asked(tmp_path):
    assert load_settings({"DATABASE_URL": URL, "API_DOCS": "1"}, env_file=tmp_path / "n").docs is True
    assert load_settings({"DATABASE_URL": URL, "API_DOCS": "no"}, env_file=tmp_path / "n").docs is False


def test_rank_limit_and_approximate_timeout(tmp_path):
    defaults = load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "n")
    assert (defaults.rank_limit, defaults.approximate_timeout_ms) == (1000, 2000)
    custom = load_settings({"DATABASE_URL": URL, "API_RANK_LIMIT": "0", "API_APPROXIMATE_TIMEOUT_MS": "3500"},
                           env_file=tmp_path / "n")  # fmt: skip
    assert (custom.rank_limit, custom.approximate_timeout_ms) == (0, 3500)
    with pytest.raises(ConfigError, match="API_APPROXIMATE_TIMEOUT_MS"):
        load_settings({"DATABASE_URL": URL, "API_APPROXIMATE_TIMEOUT_MS": "60000"}, env_file=tmp_path / "n")
    with pytest.raises(ConfigError, match="API_RANK_LIMIT"):
        load_settings({"DATABASE_URL": URL, "API_RANK_LIMIT": "-1"}, env_file=tmp_path / "n")


# --- Almacenamiento de archivos (tarea 5) ---------------------------------------------------------

STORAGE = {
    "STORAGE_ENDPOINT": "https://cuenta.r2.cloudflarestorage.com",
    "STORAGE_BUCKET": "biblioteca",
    "STORAGE_ACCESS_KEY_ID": "AKIDPRUEBA",
    "STORAGE_SECRET_ACCESS_KEY": "secreto-del-almacen",
}


def test_storage_is_optional(tmp_path):
    assert load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "n").storage is None


def test_storage_from_environment_or_env_file(tmp_path):
    s = load_settings({"DATABASE_URL": URL, **STORAGE}, env_file=tmp_path / "n")
    assert s.storage.bucket == "biblioteca"
    assert "secreto-del-almacen" not in repr(s)
    env = tmp_path / ".env"
    env.write_text("".join(f"{k}={v}\n" for k, v in STORAGE.items()), encoding="utf-8")
    from_file = load_settings({"DATABASE_URL": URL, "STORAGE_BUCKET": "otro"}, env_file=env)
    assert from_file.storage.bucket == "otro"  # el entorno manda sobre el archivo
    assert from_file.storage.access_key_id == "AKIDPRUEBA"


def test_incomplete_storage_fails_naming_what_is_missing(tmp_path):
    with pytest.raises(ConfigError) as info:
        load_settings({"DATABASE_URL": URL, "STORAGE_SECRET_ACCESS_KEY": "secreto-del-almacen"}, env_file=tmp_path / "n")
    assert "STORAGE_ENDPOINT" in str(info.value)
    assert "secreto-del-almacen" not in str(info.value)


# --- Buscar fuentes (CLAUDE.md §17) ---------------------------------------------------------------


def test_openalex_key_comes_from_the_environment_or_the_env_file(tmp_path):
    assert load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "n").openalex_api_key is None
    s = load_settings({"DATABASE_URL": URL, "OPENALEX_API_KEY": " clave-openalex-secreta "}, env_file=tmp_path / "n")
    assert s.openalex_api_key == "clave-openalex-secreta"
    assert "clave-openalex-secreta" not in repr(s)
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL={URL}\nOPENALEX_API_KEY=otra-clave\n", encoding="utf-8")
    assert load_settings({}, env_file=env).openalex_api_key == "otra-clave"


@pytest.mark.parametrize("value, ok", [("1", True), ("30", True), ("0", False), ("31", False), ("diez", False)])
def test_sources_timeout_is_checked(tmp_path, value, ok):
    environ = {"DATABASE_URL": URL, "SOURCES_TIMEOUT_S": value}
    if ok:
        assert load_settings(environ, env_file=tmp_path / "n").sources_timeout == int(value)
    else:
        with pytest.raises(ConfigError, match="SOURCES_TIMEOUT_S"):
            load_settings(environ, env_file=tmp_path / "n")


@pytest.mark.parametrize(
    "value, expected",
    [("", ()), ("lareferencia", ("lareferencia",)), (" LAReferencia , eric ", ("eric", "lareferencia")), ("eric,eric", ("eric",))],
)
def test_sources_can_be_disabled_without_touching_the_code(tmp_path, value, expected):
    """§18: si LA Referencia bloquea desde Render, se desactiva con SOURCES_DISABLED."""
    environ = {"DATABASE_URL": URL, "SOURCES_DISABLED": value}
    assert load_settings(environ, env_file=tmp_path / "n").sources_disabled == expected


def test_an_unknown_source_to_disable_is_an_error_in_spanish(tmp_path):
    with pytest.raises(ConfigError, match="SOURCES_DISABLED.*google.*openalex, worldbank, eric, lareferencia"):
        load_settings({"DATABASE_URL": URL, "SOURCES_DISABLED": "eric, google"}, env_file=tmp_path / "n")


# --- Programa del PC del cliente (CLAUDE.md §20) ---------------------------------------------------


def test_desktop_defaults(tmp_path):
    s = load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "no.env")
    assert s.desktop_min_version == "0.0.0" and s.desktop_guide_url is None


def test_desktop_min_version_and_guide(tmp_path):
    s = load_settings({"DATABASE_URL": URL, "DESKTOP_MIN_VERSION": " 0.5.0 ",
                       "DESKTOP_GUIDE_URL": "https://ejemplo.test/guia"}, env_file=tmp_path / "no.env")  # fmt: skip
    assert s.desktop_min_version == "0.5.0" and s.desktop_guide_url == "https://ejemplo.test/guia"


@pytest.mark.parametrize("name, value, message", [
    ("DESKTOP_MIN_VERSION", "cinco", "DESKTOP_MIN_VERSION debe ser una versión"),
    ("DESKTOP_GUIDE_URL", "http://ejemplo.test/guia", "https://"),
    ("DESKTOP_GUIDE_URL", "https://ejemplo.test/una guia", "sin espacios"),
])  # fmt: skip
def test_desktop_settings_errors(tmp_path, name, value, message):
    with pytest.raises(ConfigError, match=message):
        load_settings({"DATABASE_URL": URL, name: value}, env_file=tmp_path / "no.env")


@pytest.mark.parametrize("raw, parsed", [
    ("0.5.0", (0, 5, 0, 0)), ("1.2", (1, 2, 0, 0)), ("0.10.0", (0, 10, 0, 0)), ("1.2.3.4", (1, 2, 3, 4)),
    ("", None), (None, None), ("1", None), ("v1.2", None), ("1.2.3.4.5", None), ("1.2-beta", None),
])  # fmt: skip
def test_parse_version(raw, parsed):
    assert parse_version(raw) == parsed


def test_versions_compare_as_numbers():
    assert parse_version("0.10.0") > parse_version("0.9.9")
    assert parse_version("1.0") == parse_version("1.0.0")


def test_web_search_keys_are_optional_secret_and_read_from_env_or_file(tmp_path):
    """Búsqueda web (§21): Tavily y Brave, del entorno o del .env; nunca en ``repr``."""
    s = load_settings({"DATABASE_URL": URL}, env_file=tmp_path / "n")
    assert (s.tavily_api_key, s.brave_api_key, s.tavily_monthly_credits) == (None, None, 1000)
    s = load_settings({"DATABASE_URL": URL, "TAVILY_API_KEY": " tvly-secreta ", "BRAVE_API_KEY": "brave-secreta",
                       "TAVILY_MONTHLY_CREDITS": "4000"}, env_file=tmp_path / "n")  # fmt: skip
    assert (s.tavily_api_key, s.brave_api_key, s.tavily_monthly_credits) == ("tvly-secreta", "brave-secreta", 4000)
    assert "tvly-secreta" not in repr(s) and "brave-secreta" not in repr(s)
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL={URL}\nTAVILY_API_KEY=de-archivo\nBRAVE_API_KEY=brave-archivo\n", encoding="utf-8")
    s = load_settings({}, env_file=env)
    assert (s.tavily_api_key, s.brave_api_key) == ("de-archivo", "brave-archivo")


@pytest.mark.parametrize("raw", ["0", "cero", "2000000"])
def test_monthly_credits_must_be_a_sensible_number(tmp_path, raw):
    with pytest.raises(ConfigError, match="TAVILY_MONTHLY_CREDITS"):
        load_settings({"DATABASE_URL": URL, "TAVILY_MONTHLY_CREDITS": raw}, env_file=tmp_path / "n")


def test_web_groups_can_be_disabled_like_the_other_sources(tmp_path):
    s = load_settings({"DATABASE_URL": URL, "SOURCES_DISABLED": "web_press"}, env_file=tmp_path / "n")
    assert s.sources_disabled == ("web_press",)
