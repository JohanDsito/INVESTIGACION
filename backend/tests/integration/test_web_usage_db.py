"""Contador mensual de créditos de la búsqueda web en la base (migración 0021; CLAUDE.md §21, tarea 1)."""

from datetime import date

import psycopg
import pytest

from api.sources import web_usage

pytestmark = pytest.mark.postgres


def test_credits_add_up_per_month_and_provider(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        assert web_usage.month_credits(conn, "tavily") == 0
        web_usage.record(conn, {"tavily": 3})
        web_usage.record(conn, {"tavily": 2, "brave": 1})
        web_usage.record(conn, {})
        assert web_usage.month_credits(conn, "tavily") == 5
        assert web_usage.month_credits(conn, "brave") == 1


def test_the_month_is_the_colombian_one_and_last_month_does_not_count(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        (month,) = conn.execute(f"SELECT {web_usage.MONTH_SQL}").fetchone()
        assert month.day == 1
        assert web_usage.current_month(conn) == month
        conn.execute("INSERT INTO admin.web_search_usage (month, provider, credits) VALUES ('2000-01-01', 'tavily', 900)")
        assert web_usage.month_credits(conn, "tavily") == 0


def test_only_the_number_is_stored_never_a_query(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        columns = [r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'admin' "
            "AND table_name = 'web_search_usage' ORDER BY ordinal_position")]  # fmt: skip
        assert columns == ["month", "provider", "credits", "updated_at"]


@pytest.mark.parametrize("sql", [
    "INSERT INTO admin.web_search_usage (month, provider, credits) VALUES ('2026-12-02', 'tavily', 1)",
    "INSERT INTO admin.web_search_usage (month, provider, credits) VALUES ('2026-12-01', 'google', 1)",
    "INSERT INTO admin.web_search_usage (month, provider, credits) VALUES ('2026-12-01', 'tavily', -1)",
])  # fmt: skip
def test_the_table_refuses_bad_rows(migrated_db, sql):
    with psycopg.connect(migrated_db) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(sql)


def test_the_table_has_rls(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        (rls,) = conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'admin.web_search_usage'::regclass").fetchone()
        assert rls is True


def test_month_label(migrated_db):
    with psycopg.connect(migrated_db) as conn:
        assert isinstance(web_usage.current_month(conn), date)
