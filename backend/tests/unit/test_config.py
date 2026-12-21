"""Lectura de la configuración: archivo .env y DATABASE_URL."""

import pytest

from api.db.config import ConfigError, database_url, find_repo_root, parse_env_file


def test_parses_env_file(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comentario\n"
        "\n"
        "DATABASE_URL=postgresql://u:p@h:5432/d\n"
        "export OTRA = valor con espacios  \n"
        "COMILLAS=\"a # no es comentario\"\n"
        "SIMPLES='x=y'\n"
        "LITERAL=abc#def\n"
        "LINEA_SIN_IGUAL\n",
        encoding="utf-8",
    )
    values = parse_env_file(env)
    assert values == {
        "DATABASE_URL": "postgresql://u:p@h:5432/d",
        "OTRA": "valor con espacios",
        "COMILLAS": "a # no es comentario",
        "SIMPLES": "x=y",
        "LITERAL": "abc#def",
    }


def test_environment_variable_wins_over_env_file(tmp_path):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=postgresql://archivo\n", encoding="utf-8")
    assert database_url({"DATABASE_URL": "postgresql://entorno"}, env) == "postgresql://entorno"
    assert database_url({}, env) == "postgresql://archivo"


def test_missing_url_gives_spanish_error(tmp_path):
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        database_url({}, tmp_path / ".env")
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        database_url({"DATABASE_URL": "   "}, None)


def test_find_repo_root_walks_up_to_db_migrations(tmp_path):
    (tmp_path / "db" / "migrations").mkdir(parents=True)
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    assert find_repo_root(deep) == tmp_path
    assert find_repo_root(tmp_path.parent / "otro_sitio_inexistente") is None
