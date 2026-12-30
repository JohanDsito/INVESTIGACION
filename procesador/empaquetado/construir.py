"""Arma el programa del PC del cliente y su instalador (CLAUDE.md §20, tarea 5).

Uso (desde la raíz del repositorio, con el entorno ``.venv`` y ``pip install -e "procesador[build]"``)::

    .venv\\Scripts\\python procesador\\empaquetado\\construir.py [--sin-instalador]

Pasos (todo lo generado va en ``procesador/empaquetado/.trabajo`` y ``salida``, fuera de git):

1. micromamba y los paquetes de conda-forge de ``tesseract.lock``, con su sha256; entorno sin conexión.
2. Las DLL que carga ``tesseract.exe`` (sin las de Windows ni el runtime de Visual C++) y los cuatro
   idiomas (spa, eng, fra, osd) con su huella.
3. PyInstaller en modo carpeta, sin consola; se quitan las copias del runtime de Visual C++.
4. La carpeta ``licencias``: los textos de cada componente y el código fuente de GNU libiconv (LGPL).
5. Inventario: todo archivo tiene su licencia; uno desconocido o prohibido detiene el armado.
6. «Comprobar instalación» del programa armado (``--comprobar``): debe leer con su propia Tesseract.
7. Inno Setup. El instalador no trae el paquete de Microsoft Visual C++: si al PC le falta la versión
   14.44 o más nueva, no instala nada y ofrece abrir la página oficial de descarga de Microsoft.
"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import armar
import inventario

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
WORK = HERE / ".trabajo"
OUT = HERE / "salida"
UA = {"User-Agent": "armado-instalador (Enviar a mi biblioteca)"}

# Código fuente de GNU libiconv 1.18 (LGPL-2.1), el de la DLL de conda-forge. Firma verificada el
# 29 dic. 2026 con el llavero de GNU (Bruno Haible, 9001B85AF9E1B83DF1BDA942F5BE8B267C6A406D).
LIBICONV_URL = "https://ftp.gnu.org/gnu/libiconv/libiconv-1.18.tar.gz"
LIBICONV_SHA256 = "3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8"
LIBICONV_SIG_SHA256 = "012093e3d7720c75834b21bd251251ba5da614b8a4f54fb73acd8412be83142f"

# Componentes que no son de conda-forge: nombre, licencia y textos (rutas dentro de «licencias»).
PY_COMPONENTS = {
    "programa": ("Enviar a mi biblioteca (este programa)",
                 "del desarrollador. Su arranque es de PyInstaller: GPL-2.0 o posterior, con una excepción que "
                 "permite distribuir el programa con cualquier licencia", ["pyinstaller/COPYING.txt"]),
    "icono": ("Icono del programa (un libro con una flecha hacia arriba)",
              "obra propia del proyecto, sin logos ni marcas de terceros (lo dibuja empaquetado/icono.py)", []),
    "python": ("Python y su biblioteca estándar", "PSF-2.0 (incluye los avisos de OpenSSL, libffi, zlib, bzip2, "
               "Tcl/Tk y otros)", ["python/LICENSE.txt"]),
    "libffi": ("libffi (de Python)", "MIT", ["python/LICENSE.txt"]),
    "openssl": ("OpenSSL (de Python)", "Apache-2.0", ["python/LICENSE.txt"]),
    "zlib": ("zlib (de Python)", "Zlib (el mismo texto que la de Tesseract)", ["conda-forge/libzlib/"]),
    "tcltk": ("Tcl/Tk 8.6", "Licencia de Tcl/Tk (tipo BSD)", ["tcltk/license.terms"]),
    "pillow": ("Pillow", "MIT-CMU, con FreeType (FTL), libjpeg-turbo, libpng, libtiff, libwebp, OpenJPEG, lcms2, "
               "HarfBuzz, Brotli, libavif, xz y zlib-ng", ["pillow/LICENSE"]),
    "pypdfium2": ("pypdfium2 y PDFium", "Apache-2.0 o BSD-3-Clause, y las licencias de las bibliotecas de PDFium",
                  ["pypdfium2/"]),
    "tessdata_fast": ("Datos de idioma de Tesseract (tessdata_fast: spa, eng, fra, osd)", "Apache-2.0",
                      ["tessdata_fast/LICENSE"]),
    "licencias": ("Esta carpeta", "—", []),
}  # fmt: skip
# Paquetes de Python puros que van dentro del ejecutable (no son archivos sueltos).
PURE_PACKAGES = {"pytesseract": "Apache-2.0", "packaging": "Apache-2.0 o BSD-2-Clause",
                 "typing_extensions": "PSF-2.0", "pyinstaller": None}  # fmt: skip


def say(text: str) -> None:
    print(f"· {text}", flush=True)


def download(url: str, dest: Path, sha256: str) -> Path:
    if dest.is_file() and armar.sha256_file(dest) == sha256:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    say(f"Bajando {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as response:
        data = response.read()
    armar.check_sha256_bytes(data, sha256, dest.name)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)
    return dest


# --- 1. Tesseract de conda-forge -------------------------------------------------------------------


def tesseract_env() -> tuple[Path, list[armar.LockEntry]]:
    entries = armar.read_lock(armar.LOCK_FILE)
    micromamba = download(armar.MICROMAMBA_URL, WORK / "herramientas" / "micromamba.exe", armar.MICROMAMBA_SHA256)
    packages = [download(e.url, WORK / "paquetes" / e.filename, e.sha256) for e in entries]
    env, root = WORK / "tesseract-env", WORK / "mamba"
    stamp = env / ".lock.sha256"
    lock_hash = armar.sha256_file(armar.LOCK_FILE)
    if not (stamp.is_file() and stamp.read_text().strip() == lock_hash):
        say("Creando el entorno de Tesseract (sin conexión, desde los paquetes comprobados)")
        shutil.rmtree(env, ignore_errors=True)
        explicit = WORK / "explicit.txt"
        explicit.write_text("@EXPLICIT\n" + "".join(f"{p.resolve().as_uri()}#{e.md5}\n" for p, e in zip(packages, entries)),
                            encoding="utf-8")  # fmt: skip
        subprocess.run([str(micromamba), "create", "--yes", "--offline", "--root-prefix", str(root), "--prefix",
                        str(env), "--file", str(explicit)], check=True)  # fmt: skip
        stamp.write_text(lock_hash)
    return env, entries


def conda_meta(env: Path, entries: list[armar.LockEntry]) -> dict[str, dict]:
    """Metadatos de cada paquete instalado; su sha256 debe ser el de la lista fija."""
    expected = {e.name: e.sha256 for e in entries}
    metas = {}
    for path in (env / "conda-meta").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if expected.get(data["name"]) != data.get("sha256"):
            raise armar.BuildError(f"El paquete {data['name']} del entorno no es el de {armar.LOCK_FILE.name}.")
        metas[data["name"]] = data
    if set(metas) != set(expected):
        raise armar.BuildError(f"El entorno no tiene exactamente los paquetes de {armar.LOCK_FILE.name}.")
    return metas


def conda_owners(metas: dict[str, dict]) -> dict[str, str]:
    owners = {}
    for name, data in metas.items():
        for f in data.get("files", []):
            if f.replace("\\", "/").lower().startswith("library/bin/"):
                owners[Path(f).name.lower()] = name
    return owners


# --- 3. PyInstaller --------------------------------------------------------------------------------


def pyinstaller(version: str) -> Path:
    say("PyInstaller (modo carpeta, sin consola)")
    info = WORK / "version_info.txt"
    info.write_text(armar.version_info(version), encoding="utf-8")
    dist, build = WORK / "dist", WORK / "build"
    shutil.rmtree(dist, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", str(HERE / "EnviarAMiBiblioteca.spec"), "--noconfirm",
                    "--clean", "--log-level", "WARN", "--workpath", str(build), "--distpath", str(dist)],
                   check=True, env={**os.environ, "ENVIAR_VERSION_INFO": str(info)})  # fmt: skip
    return dist / armar.EXE_NAME


# --- 4. Licencias -----------------------------------------------------------------------------------


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dest)


def _dist_info_file(package: str, name_part: str) -> Path:
    files = [f for f in (metadata.files(package) or []) if name_part in str(f).upper()]
    if not files:
        raise armar.BuildError(f"No se encontró el texto de la licencia de {package}.")
    return Path(files[0].locate())


def licences(app: Path, metas: dict[str, dict], used: set[str]) -> None:
    say("Licencias y código fuente de GNU libiconv")
    lic = app / "licencias"
    shutil.rmtree(lic, ignore_errors=True)
    base = Path(sys.base_prefix)
    _copy(base / "LICENSE.txt", lic / "python" / "LICENSE.txt")
    _copy(base / "tcl" / "tk8.6" / "license.terms", lic / "tcltk" / "license.terms")
    _copy(_dist_info_file("pyinstaller", "COPYING"), lic / "pyinstaller" / "COPYING.txt")
    _copy(_dist_info_file("pillow", "LICENSE"), lic / "pillow" / "LICENSE")
    pdfium = _dist_info_file("pypdfium2", "LICENSE").parents
    _copy(next(p for p in pdfium if p.name == "licenses"), lic / "pypdfium2")
    for package in ("pytesseract", "packaging", "typing_extensions"):
        _copy(_dist_info_file(package, "LICENSE"), lic / package / "LICENSE")

    versions = {}
    for name in sorted(used):
        meta = metas[name]
        texts = Path(meta["extracted_package_dir"]) / "info" / "licenses"
        if not texts.is_dir() or not any(p.is_file() for p in texts.rglob("*")):
            raise armar.BuildError(f"El paquete {name} de conda-forge no trae el texto de su licencia.")
        _copy(texts, lic / "conda-forge" / name)
        versions[name] = (meta["version"], meta.get("license") or "no indicada")
    _copy(lic / "conda-forge" / "tesseract", lic / "tessdata_fast")  # Apache-2.0, el mismo texto que Tesseract

    source = download(LIBICONV_URL, WORK / "fuentes" / "libiconv-1.18.tar.gz", LIBICONV_SHA256)
    sig = download(LIBICONV_URL + ".sig", WORK / "fuentes" / "libiconv-1.18.tar.gz.sig", LIBICONV_SIG_SHA256)
    dest = lic / "fuentes" / "libiconv"
    _copy(source, dest / source.name)
    _copy(sig, dest / sig.name)
    recipe = Path(metas["libiconv"]["extracted_package_dir"]) / "info" / "recipe"
    if recipe.is_dir():
        _copy(recipe, dest / "receta-conda-forge")
    (dest / "LEEME.txt").write_text(
        "Código fuente de GNU libiconv 1.18 (LGPL-2.1), la biblioteca de iconv.dll y charset.dll.\n\n"
        f"- {source.name}: de {LIBICONV_URL} (sha256 {LIBICONV_SHA256}).\n"
        f"- {sig.name}: su firma, verificada con el llavero de GNU (clave de Bruno Haible).\n"
        "- receta-conda-forge: cómo la compiló conda-forge (scripts y parches), para rehacer la DLL.\n\n"
        "Puedes reemplazar iconv.dll y charset.dll de la carpeta «tesseract» por otra compilación de libiconv.\n",
        encoding="utf-8")  # fmt: skip
    _write_index(lic, versions)


def _write_index(lic: Path, conda_versions: dict[str, tuple[str, str]]) -> None:
    lines = ["LICENCIAS DE LOS COMPONENTES DE «ENVIAR A MI BIBLIOTECA»", "",
             "Cada componente conserva su licencia; los textos completos están en esta carpeta.", ""]
    for key, (name, licence, texts) in PY_COMPONENTS.items():
        if key == "licencias":
            continue
        lines.append(f"- {name}: {licence}. Textos: {', '.join(texts) or '—'}")
    for package, licence in PURE_PACKAGES.items():
        if licence:
            version = metadata.version(package)
            lines.append(f"- {package} {version} (dentro del ejecutable): {licence}. Texto: {package}/LICENSE")
    lines += ["", "Tesseract y sus bibliotecas (de conda-forge, carpeta «tesseract»):"]
    for package, (version, licence) in sorted(conda_versions.items()):
        lines.append(f"- {package} {version}: {licence}. Textos: conda-forge/{package}/")
    lines += ["", "Avisos que piden estas licencias:",
              "- Partes de este programa son copyright © The FreeType Project (www.freetype.org). Todos los derechos "
              "reservados. (Pillow incluye FreeType bajo la licencia FTL.)",
              "- Este programa se basa en parte en el trabajo del Independent JPEG Group (libjpeg-turbo).",
              "- GNU libiconv (LGPL-2.1): su código fuente está en fuentes/libiconv.",
              "- Microsoft Visual C++ Redistributable no va incluido: si falta, el instalador lleva a la página "
              "oficial de Microsoft para instalarlo aparte, con los términos de Microsoft.", ""]  # fmt: skip
    (lic / "LEEME.txt").write_text("\n".join(lines), encoding="utf-8")
    (lic / "CONDICIONES_DE_USO.txt").write_text(terms_text(), encoding="utf-8")


# --- 5 y 6. Inventario y comprobación --------------------------------------------------------------


def check_inventory(app: Path, owners: dict[str, str]) -> set[str]:
    result = inventario.classify(app, conda_owner=lambda name: owners.get(name.lower()))
    found = inventario.problems(result)
    if found:
        raise armar.BuildError("El inventario de archivos no pasa:\n  " + "\n  ".join(found))
    missing = [c for c in result.components if not c.startswith("conda:") and c not in PY_COMPONENTS]
    if missing:
        raise armar.BuildError(f"Componentes sin licencia en la lista: {', '.join(missing)}")
    say(f"Inventario: {sum(len(v) for v in result.components.values())} archivos, todos con su licencia")
    return {c.split(":", 1)[1] for c in result.components if c.startswith("conda:")}


def self_check(app: Path) -> None:
    say("Comprobando el programa armado (--comprobar, con su propia Tesseract)")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "LOCALAPPDATA": tmp, "PATH": os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"}
        env.pop("TESSDATA_PREFIX", None)
        code = subprocess.run([str(app / f"{armar.EXE_NAME}.exe"), "--comprobar"], env=env, timeout=300).returncode
        log = Path(tmp, "processor", "registro", "envios.log").read_text(encoding="utf-8")
    if code != 0 or "estado=ok" not in log or "tesseract=incluido" not in log:
        raise armar.BuildError(f"La comprobación del programa armado falló (código {code}):\n{log}")


# --- 7. Inno Setup ----------------------------------------------------------------------------------


def find_iscc() -> Path:
    for candidate in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                      Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")):  # fmt: skip
        if candidate.is_file():
            return candidate
    raise armar.BuildError("No se encontró Inno Setup 6 (ISCC.exe).")


def terms_text() -> str:
    """Las condiciones de uso con cada párrafo en un renglón (la página de licencia ajusta al ancho)."""
    return armar.unwrap_paragraphs((HERE / "licencias" / "CONDICIONES_DE_USO.txt").read_text(encoding="utf-8"))


ICON = HERE.parent / "src" / "processor" / "desktop" / "icono.ico"  # obra propia (icono.py)


def installer(app: Path, version: str) -> Path:
    terms = WORK / "CONDICIONES_DE_USO.txt"
    # Inno Setup lee el texto con BOM como UTF-8; con finales de línea de Windows
    terms.write_text(terms_text().replace("\n", "\r\n"), encoding="utf-8-sig", newline="")
    OUT.mkdir(exist_ok=True)
    say("Inno Setup")
    subprocess.run([str(find_iscc()), "/Q", f"/DAppVersion={version}", f"/DSourceDir={app}", f"/DOutputDir={OUT}",
                    f"/DTermsFile={terms}", f"/DIconFile={ICON}", str(HERE / "instalador.iss")], check=True)  # fmt: skip
    return OUT / f"Instalar-Enviar-a-mi-biblioteca-{version}.exe"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Arma el programa del PC del cliente y su instalador.")
    parser.add_argument("--tessdata", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", "")) / "processor" / "tessdata")
    parser.add_argument("--sin-instalador", action="store_true", help="solo el programa, sin Inno Setup")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(REPO / "procesador" / "src"))
    from processor import __version__ as version

    try:
        tessdata = armar.check_tessdata(args.tessdata)
        env, entries = tesseract_env()
        app = pyinstaller(version)
        bin_dir = env / "Library" / "bin"
        target = app / "tesseract"
        for dll in armar.dll_closure(bin_dir / "tesseract.exe", bin_dir):
            _copy(dll, target / dll.name)
        for data in tessdata:
            _copy(data, target / "tessdata" / data.name)
        metas = conda_meta(env, entries)
        owners = conda_owners(metas)
        used = {owners[p.name.lower()] for p in target.iterdir() if p.is_file()}
        licences(app, metas, used)
        check_inventory(app, owners)
        self_check(app)
        size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file()) / 1e6
        say(f"Programa armado: {app} ({size:.0f} MB)")
        if not args.sin_instalador:
            result = installer(app, version)
            say(f"Instalador: {result} ({result.stat().st_size / 1e6:.0f} MB; sha256 {armar.sha256_file(result)})")
    except armar.BuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
