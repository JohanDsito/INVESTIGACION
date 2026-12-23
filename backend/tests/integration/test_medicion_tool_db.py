"""Herramienta de medición de la API publicada (``backend/tools/medicion_render.py``; Paso API, tarea 4).

Texto sintético (no el libro de Gutenberg): corpus → carga en la base desechable → medición
contra la API arrancada de verdad (uvicorn) en un puerto libre.
"""

import json
import os
import random
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "medicion_render.py"
WORDS = ("caballero hidalgo escudero molinos viento lugar Mancha Dulcinea Toboso señora ínsula gobernador "
         "camino venta noche aventura libro historia razón amo fiel discreto valeroso").split()  # fmt: skip


def _text(seed=1, paragraphs=400):
    rng = random.Random(seed)
    lines = ["*** START OF THE PROJECT GUTENBERG EBOOK PRUEBA ***", ""]
    for _ in range(paragraphs):
        words = [rng.choice(WORDS) for _ in range(rng.randint(40, 120))]
        sentence = " ".join(words).capitalize() + "."
        lines += [sentence[i : i + 70] for i in range(0, len(sentence), 70)] + [""]
    return "\n".join(lines + ["*** END OF THE PROJECT GUTENBERG EBOOK PRUEBA ***"])


def _run(args, cwd, env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "DATABASE_URL_MEDICION")}
    env.update(env_extra, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(TOOL), *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=600)  # fmt: skip


def test_corpus_is_a_valid_processor_json(tmp_path):
    (tmp_path / "libro.txt").write_text(_text(), encoding="utf-8")
    r = _run(["corpus", "libro.txt", "--salida", "c.json"], tmp_path, {})
    assert r.returncode == 0, r.stderr
    data = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert data["document"]["page_count"] > 5
    assert "START OF THE PROJECT" not in data["pages"][0]["clean"]["text"]
    assert data["pages"][0]["printed"]["page"] == "5" and data["pages"][0]["printed"]["confidence"] == "high"


@pytest.mark.postgres
def test_load_refuses_the_production_database(migrated_db, tmp_path):
    (tmp_path / "c.json").write_text("{}", encoding="utf-8")
    r = _run(["cargar", "c.json"], tmp_path, {"DATABASE_URL": migrated_db, "DATABASE_URL_MEDICION": migrated_db})
    assert r.returncode != 0
    assert "misma base" in r.stderr


@pytest.mark.postgres
def test_load_and_measure_end_to_end(migrated_db, tmp_path):
    (tmp_path / "libro.txt").write_text(_text(), encoding="utf-8")
    assert _run(["corpus", "libro.txt", "--salida", "c.json"], tmp_path, {}).returncode == 0
    load = _run(["cargar", "c.json", "--copias", "2"], tmp_path, {"DATABASE_URL_MEDICION": migrated_db})
    assert load.returncode == 0, load.stderr
    assert "DOC-064" in load.stdout and "DOC-065" in load.stdout
    again = _run(["cargar", "c.json", "--copias", "2"], tmp_path, {"DATABASE_URL_MEDICION": migrated_db})
    assert "DOC-066" not in again.stdout  # ya estaban las dos copias

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL_MEDICION"}
    env.update(DATABASE_URL=migrated_db, PYTHONIOENCODING="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "api.web", "--puerto", str(port)], cwd=tmp_path, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # fmt: skip
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                with urllib.request.urlopen(base + "/health", timeout=2) as resp:
                    assert resp.headers["Server-Timing"].startswith("app;dur=")
                    break
            except OSError:
                time.sleep(0.5)
        r = _run(["medir", base, "--json", "c.json"], tmp_path, {"DATABASE_URL_MEDICION": migrated_db})
        assert r.returncode == 0, r.stderr + r.stdout
        assert "inicio de sesión (argon2id)" in r.stdout
        assert "buscar: palabra muy común" in r.stdout and "servidor" in r.stdout
        assert "verificar: cita copiada" in r.stdout and "coincide" in r.stdout
        assert "verificar: cita inventada" in r.stdout and "no encontrada" in r.stdout
    finally:
        server.terminate()
        log = server.communicate(timeout=30)[0].decode("utf-8", "replace")
    assert "GET /search 200" in log
    assert "caballero" not in log  # las consultas no llegan al registro del servidor
