"""Armado del instalador (CLAUDE.md §20, tarea 5): las partes que se pueden probar sin armarlo.

Qué DLL de Tesseract se copian, la lista fija de paquetes de conda-forge con su huella, los datos de
idioma y el inventario de archivos (todo archivo del paquete tiene su licencia; los prohibidos detienen
el armado).
"""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "empaquetado"))

import armar  # noqa: E402
import inventario  # noqa: E402

SHA = "a" * 64


# --- DLL que necesita Tesseract ---------------------------------------------------------------------


def _tree(tmp_path, names):
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in names:
        (folder / name).write_bytes(b"MZ")
    system = tmp_path / "System32"
    system.mkdir()
    (system / "KERNEL32.dll").write_bytes(b"MZ")
    (system / "WS2_32.dll").write_bytes(b"MZ")
    return folder, system


def test_closure_follows_imports_and_leaves_windows_and_visual_cpp_out(tmp_path):
    graph = {
        "tesseract.exe": ["tesseract55.dll", "KERNEL32.dll", "VCRUNTIME140.dll", "api-ms-win-crt-runtime-l1-1-0.dll"],
        "tesseract55.dll": ["leptonica-1.87.0.dll", "MSVCP140.dll", "vcomp140.dll", "WS2_32.dll"],
        "leptonica-1.87.0.dll": ["libpng16.dll", "tesseract55.dll"],
        "libpng16.dll": ["zlib.dll"],
        "zlib.dll": [],
        "no-se-usa.dll": [],
    }
    folder, system = _tree(tmp_path, [n for n in graph] + ["VCRUNTIME140.dll", "msvcp140.dll", "vcomp140.dll"])
    found = armar.dll_closure(folder / "tesseract.exe", folder, imports=lambda p: graph[p.name], system_dir=system)
    assert sorted(p.name for p in found) == ["leptonica-1.87.0.dll", "libpng16.dll", "tesseract.exe",
                                             "tesseract55.dll", "zlib.dll"]  # fmt: skip


def test_closure_fails_when_a_dll_is_nowhere(tmp_path):
    folder, system = _tree(tmp_path, ["tesseract.exe"])
    with pytest.raises(armar.BuildError, match="libfalta.dll"):
        armar.dll_closure(folder / "tesseract.exe", folder, imports=lambda p: ["libfalta.dll"], system_dir=system)


def test_closure_is_case_insensitive(tmp_path):
    folder, system = _tree(tmp_path, ["tesseract.exe", "Zlib.DLL"])
    graph = {"tesseract.exe": ["ZLIB.dll"], "Zlib.DLL": []}
    found = armar.dll_closure(folder / "tesseract.exe", folder, imports=lambda p: graph[p.name], system_dir=system)
    assert sorted(p.name for p in found) == ["Zlib.DLL", "tesseract.exe"]


# --- Lista fija de paquetes de conda-forge ---------------------------------------------------------


def _lock(tmp_path, rows):
    path = tmp_path / "tesseract.lock"
    lines = ["# nombre\tversión\tvariante\tsha256\tmd5\turl"]
    lines += ["\t".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _row(name="tesseract", build="h02c1b1d_0", url=None, sha=SHA):
    url = url or f"https://conda.anaconda.org/conda-forge/win-64/{name}-1.0-{build}.conda"
    return (name, "1.0", build, sha, "b" * 32, url)


def test_lock_is_read(tmp_path):
    (entry,) = armar.read_lock(_lock(tmp_path, [_row()]))
    assert entry.name == "tesseract" and entry.sha256 == SHA and entry.url.endswith(".conda")
    assert entry.filename == "tesseract-1.0-h02c1b1d_0.conda"


@pytest.mark.parametrize("row, problem", [
    (_row(url="https://otro.example.org/conda-forge/win-64/x-1.0-h_0.conda"), "conda-forge"),
    (_row(url="http://conda.anaconda.org/conda-forge/win-64/x-1.0-h_0.conda"), "conda-forge"),
    (_row(sha="1234"), "sha256"),
    (_row(name="jbig"), "prohibido"),
    (_row(name="lzo"), "prohibido"),
    (_row(name="libarchive", build="gpl_hbd9c514_100"), "prohibido"),
])  # fmt: skip
def test_lock_rejects_other_sources_bad_hashes_and_gpl_packages(tmp_path, row, problem):
    with pytest.raises(armar.BuildError, match=problem):
        armar.read_lock(_lock(tmp_path, [row]))


def test_lock_accepts_the_lgpl_variant_of_libarchive(tmp_path):
    (entry,) = armar.read_lock(_lock(tmp_path, [_row(name="libarchive", build="lgpl_heeb689f_0")]))
    assert entry.build == "lgpl_heeb689f_0"


def test_the_lock_in_the_repository_is_valid():
    entries = armar.read_lock(armar.LOCK_FILE)
    names = {e.name for e in entries}
    assert {"tesseract", "leptonica", "libarchive", "libiconv"} <= names
    assert next(e for e in entries if e.name == "libarchive").build.startswith("lgpl_")
    assert next(e for e in entries if e.name == "tesseract").version == "5.5.6"


def test_download_checks_the_hash(tmp_path):
    data = b"contenido del paquete"
    good = hashlib.sha256(data).hexdigest()
    armar.check_sha256_bytes(data, good, "paquete.conda")
    with pytest.raises(armar.BuildError, match="huella"):
        armar.check_sha256_bytes(data, SHA, "paquete.conda")


# --- Datos de idioma --------------------------------------------------------------------------------


def test_tessdata_needs_the_four_languages_with_their_hashes(tmp_path):
    source = tmp_path / "tessdata"
    source.mkdir()
    hashes = {}
    for code in ("spa", "eng", "fra", "osd"):
        data = f"datos {code}".encode()
        (source / f"{code}.traineddata").write_bytes(data)
        hashes[code] = hashlib.sha256(data).hexdigest()
    files = armar.check_tessdata(source, hashes)
    assert sorted(p.name for p in files) == ["eng.traineddata", "fra.traineddata", "osd.traineddata",
                                             "spa.traineddata"]  # fmt: skip
    (source / "fra.traineddata").write_bytes(b"otra cosa")
    with pytest.raises(armar.BuildError, match="fra.traineddata"):
        armar.check_tessdata(source, hashes)
    (source / "fra.traineddata").unlink()
    with pytest.raises(armar.BuildError, match="Falta"):
        armar.check_tessdata(source, hashes)


def test_tessdata_hashes_in_the_repository_cover_the_four_languages():
    assert sorted(armar.TESSDATA_SHA256) == ["eng", "fra", "osd", "spa"]


# --- Inventario -------------------------------------------------------------------------------------


def _dist(tmp_path, files):
    root = tmp_path / "EnviarAMiBiblioteca"
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    return root


KNOWN = [
    "EnviarAMiBiblioteca.exe",
    "_internal/python312.dll",
    "_internal/base_library.zip",
    "_internal/_ssl.pyd",
    "_internal/libcrypto-3.dll",
    "_internal/tcl86t.dll",
    "_internal/_tcl_data/init.tcl",
    "_internal/PIL/_imaging.cp312-win_amd64.pyd",
    "_internal/pypdfium2_raw/pdfium.dll",
    "tesseract/tessdata/spa.traineddata",
    "licencias/LEEME.txt",
]


def test_inventory_classifies_every_known_file(tmp_path):
    root = _dist(tmp_path, KNOWN + ["tesseract/tesseract.exe", "tesseract/leptonica-1.87.0.dll"])
    owners = {"tesseract.exe": "tesseract", "leptonica-1.87.0.dll": "leptonica"}
    result = inventario.classify(root, conda_owner=owners.get)
    assert result.unknown == [] and result.forbidden == []
    assert result.components["python"] and result.components["conda:leptonica"] == ["tesseract/leptonica-1.87.0.dll"]
    assert result.components["tessdata_fast"] == ["tesseract/tessdata/spa.traineddata"]


def test_inventory_reports_unknown_and_forbidden_files(tmp_path):
    root = _dist(tmp_path, KNOWN + ["_internal/vcruntime140.dll", "tesseract/libjbig-0.dll", "_internal/raro.dll",
                                    "tesseract/sin-paquete.dll", "tesseract/tessdata/deu.traineddata"])  # fmt: skip
    result = inventario.classify(root, conda_owner=lambda name: None)
    assert result.forbidden == ["_internal/vcruntime140.dll", "tesseract/libjbig-0.dll"]
    assert result.unknown == ["_internal/raro.dll", "tesseract/sin-paquete.dll", "tesseract/tessdata/deu.traineddata"]
    problems = inventario.problems(result)
    assert any("vcruntime140.dll" in p and "prohibido" in p for p in problems)
    assert any("raro.dll" in p and "sin licencia conocida" in p for p in problems)


def test_inventory_allows_licence_texts_that_name_gpl_libraries(tmp_path):
    # pypdfium2 trae los avisos de sus compilaciones para Linux («libgcc_and_libstdc++.txt»): son textos.
    root = _dist(tmp_path, KNOWN + ["licencias/pypdfium2/BUILD_LICENSES/cibw_musl/libgcc_and_libstdc++.txt"])
    result = inventario.classify(root, conda_owner=lambda name: None)
    assert result.forbidden == [] and result.unknown == []


# --- Recurso de versión de Windows ---------------------------------------------------------------


def test_version_resource_has_the_name_and_no_microsoft_marks():
    text = armar.version_info("0.7.0")
    assert "filevers=(0, 7, 0, 0)" in text
    assert "'ProductName', 'Enviar a mi biblioteca'" in text
    assert "'CompanyName', 'Sistema de apoyo a la investigación'" in text
    for mark in ("Microsoft", "Windows", "Visual"):
        assert mark not in text


# --- Condiciones de uso e instalador sin el paquete de Visual C++ ----------------------------------

EMPAQUETADO = Path(__file__).resolve().parents[2] / "empaquetado"


def test_unwrap_joins_paragraph_lines_and_keeps_headings_and_items():
    text = (
        "TÍTULO\n\n"
        "Primera línea del párrafo\n"
        "que sigue aquí.\n\n"
        "1. Encabezado\n"
        "Texto del apartado\n"
        "en dos líneas.\n"
        "  a) Un punto\n"
        "     que continúa.\n"
        "  - Otro punto\n"
        "Texto después de la lista\n"
        "partido.\n"
    )
    assert armar.unwrap_paragraphs(text) == (
        "TÍTULO\n\n"
        "Primera línea del párrafo que sigue aquí.\n\n"
        "1. Encabezado\n"
        "Texto del apartado en dos líneas.\n"
        "a) Un punto que continúa.\n"
        "- Otro punto Texto después de la lista partido.\n"
    )


def test_unwrap_keeps_windows_line_ends_out_and_blank_lines_single():
    assert armar.unwrap_paragraphs("Uno\r\ndos.\r\n\r\n\r\nTres\r\n") == "Uno dos.\n\nTres\n"


def test_terms_have_no_microsoft_clauses_and_unwrap_cleanly():
    text = (EMPAQUETADO / "licencias" / "CONDICIONES_DE_USO.txt").read_text(encoding="utf-8")
    for clause in ("código distribuible", "ingeniería inversa", "no es de Microsoft", "respaldado por Microsoft",
                   "Componentes de Microsoft"):
        assert clause not in text
    unwrapped = armar.unwrap_paragraphs(text)
    headings = [line for line in unwrapped.splitlines() if line[:1].isdigit()]
    assert [h.split(".")[0] for h in headings] == [str(n) for n in range(1, len(headings) + 1)]
    for paragraph in unwrapped.split("\n\n")[1:]:
        lines = paragraph.splitlines()
        # cada apartado: su encabezado y un solo renglón de texto, sin cortes a mitad de frase
        assert len(lines) <= 2, paragraph


def test_installer_script_does_not_bundle_visual_cpp_and_links_to_microsoft():
    iss = (EMPAQUETADO / "instalador.iss").read_text(encoding="utf-8")
    code = "\n".join(line for line in iss.splitlines() if not line.lstrip().startswith((";", "{", "//")))
    for gone in ("VcRedist", "Suffix", "runas", "ExtractTemporaryFile", "PRUEBA", "PrepareToInstall"):
        assert gone.lower() not in code.lower(), gone
    files = code[code.index("[Files]"):code.index("[Icons]")]
    assert "vc_redist" not in files.lower()  # el paquete de Microsoft no va dentro del instalador
    assert "https://learn.microsoft.com/es-es/cpp/windows/latest-supported-vc-redist" in iss
    assert "VcMinMajor = 14;" in iss and "VcMinMinor = 44;" in iss
    assert "function InitializeSetup(): Boolean;" in iss
    assert "Abrir la página de descarga de Microsoft" in iss
    assert "vuelve a abrir este instalador" in iss


def test_build_script_has_no_visual_cpp_package_option():
    source = (EMPAQUETADO / "construir.py").read_text(encoding="utf-8")
    for gone in ("--vc-redist", "check_vc_redist", "VcRedist", "PRUEBA-sin-VisualCpp"):
        assert gone not in source
    assert "unwrap_paragraphs" in source


def test_the_visual_cpp_warning_answers_enter_with_close():
    # Enter (o una tecla perdida) no debe abrir el navegador: el botón predeterminado es «Cerrar»
    # (CLAUDE.md §20, tarea 6). Inno no acepta MB_DEFBUTTON2 en TaskDialogMsgBox («Invalid Buttons», visto en
    # el Sandbox el 29 dic. 2026) y el predeterminado es el primer botón: «Cerrar» va primero (IDYES) y «Abrir
    # la página…» segundo (IDNO); con los avisos suprimidos, la respuesta es «Cerrar».
    iss = (EMPAQUETADO / "instalador.iss").read_text(encoding="utf-8")
    setup = iss[iss.index("function InitializeSetup"):]
    assert "MB_DEFBUTTON" not in setup[:setup.index("\nend;")]
    assert "Labels[0] := 'Cerrar';" in iss
    assert "Labels[1] := 'Abrir la página de descarga de Microsoft';" in iss
    assert "mbError, MB_YESNO, Labels, 0, IDYES) = IDNO then" in iss


# --- Icono propio (CLAUDE.md §20, tarea 6) ---------------------------------------------------------

ICON = Path(__file__).resolve().parents[2] / "src" / "processor" / "desktop" / "icono.ico"
ICON_SIZES = {16, 20, 24, 32, 40, 48, 64, 256}


def _ico_sizes(data: bytes) -> set[int]:
    import struct

    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1) and count > 0  # 1 = icono
    sizes = set()
    for i in range(count):
        width, height, _colors, _res, _planes, bits, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        width, height = width or 256, height or 256
        assert width == height and bits == 32 and offset + size <= len(data)
        sizes.add(width)
    return sizes


def test_the_icon_has_the_sizes_windows_asks_for():
    assert _ico_sizes(ICON.read_bytes()) == ICON_SIZES


def test_the_icon_is_made_by_the_project_script(tmp_path):
    import icono

    out = icono.build(tmp_path / "icono.ico")
    assert _ico_sizes(out.read_bytes()) == ICON_SIZES
    source = (EMPAQUETADO / "icono.py").read_text(encoding="utf-8")
    assert "obra propia" in source.lower() and "sin logos ni marcas de terceros" in source


def test_the_icon_is_used_by_the_program_the_window_the_shortcut_and_the_installer():
    spec = (EMPAQUETADO / "EnviarAMiBiblioteca.spec").read_text(encoding="utf-8")
    assert "icon=ICON" in spec and '(ICON, "processor/desktop")' in spec
    iss = (EMPAQUETADO / "instalador.iss").read_text(encoding="utf-8")
    assert "SetupIconFile={#IconFile}" in iss
    # Los accesos directos toman el icono del programa (IconFilename no hace falta), y la ventana lo carga.
    app = (Path(__file__).resolve().parents[2] / "src" / "processor" / "desktop" / "app.py").read_text(encoding="utf-8")
    assert 'with_name("icono.ico")' in app and "iconbitmap(default=" in app



def test_an_update_tells_windows_to_refresh_the_icons():
    # Visto en el Sandbox: al actualizar encima, el acceso directo y la barra de tareas seguían con el icono
    # viejo (caché de iconos de Windows) hasta avisar del cambio. Inno avisa al terminar con esta directiva.
    iss = (EMPAQUETADO / "instalador.iss").read_text(encoding="utf-8")
    assert "\nChangesAssociations=yes\n" in iss


def test_the_icon_is_in_the_inventory_as_the_projects_own_work(tmp_path):
    import construir

    root = _dist(tmp_path, KNOWN + ["_internal/processor/desktop/icono.ico"])
    result = inventario.classify(root, conda_owner=lambda name: None)
    assert result.unknown == [] and result.components["icono"] == ["_internal/processor/desktop/icono.ico"]
    name, licence, _texts = construir.PY_COMPONENTS["icono"]
    assert "obra propia" in licence
