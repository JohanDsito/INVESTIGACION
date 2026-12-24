"""Pruebas del script contra la pausa de Supabase (.github/scripts/anti_pausa.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / ".github" / "scripts" / "anti_pausa.py"
WORKFLOW = SCRIPT.parents[1] / "workflows" / "anti-pausa.yml"


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("anti_pausa", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["anti_pausa"] = module  # dataclass busca el módulo aquí
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop("anti_pausa", None)


def test_judge_ok(mod):
    assert mod.judge(200, b'{"status":"ok","database":"ok"}').ok


@pytest.mark.parametrize("status, body", [
    (None, b""),
    (503, b'{"error":"La base de datos no responde."}'),
    (502, b"<html>Bad gateway</html>"),
    (200, b"<html>Render</html>"),
    (200, b"[]"),
    (200, b'{"status":"ok","database":"error"}'),
    (200, b'{"status":"ok"}'),
])
def test_judge_fails(mod, status, body):
    assert not mod.judge(status, body).ok


def _run(mod, responses, **kw):
    calls, lines, sleeps = [], [], []

    def fetcher(url, timeout):
        calls.append(url)
        return responses[min(len(calls), len(responses)) - 1]

    code = mod.run("https://api.example/health", attempts=4, fetcher=fetcher,
                   sleep=sleeps.append, out=lines.append, **kw)
    return code, calls, lines, sleeps


def test_retries_until_render_wakes(mod):
    code, calls, lines, sleeps = _run(mod, [
        (None, b"", "TimeoutError"),
        (502, b"", ""),
        (200, b'{"status":"ok","database":"ok"}', ""),
    ])
    assert code == 0
    assert len(calls) == 3 and len(sleeps) == 2
    assert not any(line.startswith("::error") for line in lines)


def test_fails_visibly_after_all_attempts(mod):
    code, calls, lines, sleeps = _run(mod, [(503, b'{"error":"x"}', "")])
    assert code == 1
    assert len(calls) == 4 and len(sleeps) == 3  # no espera tras el último intento
    assert lines[-1].startswith("::error title=Anti-pausa::")
    assert "HTTP 503" in lines[-1]


def test_rejects_plain_http(mod):
    lines = []
    assert mod.run("http://api.example/health", fetcher=lambda *_: pytest.fail("no debe llamar"),
                   sleep=lambda _: None, out=lines.append) == 1
    assert lines[0].startswith("::error")


def test_workflow_schedule_and_failure_path():
    text = WORKFLOW.read_text(encoding="utf-8")
    # Cada 2 días, fuera de la hora en punto; nunca más de 2 días entre llamadas (pausa: 7).
    assert 'cron: "23 9 */2 * *"' in text
    assert "workflow_dispatch:" in text
    # La dirección manual llega por variable de entorno, no interpolada en el comando.
    assert "TARGET_URL: ${{ inputs.url }}" in text
    assert 'anti_pausa.py "$TARGET_URL"' in text
    assert "${{ inputs.url }}\" " not in text
    assert "permissions:\n  contents: read" in text
