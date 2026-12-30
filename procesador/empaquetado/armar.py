"""Piezas del armado del instalador que se pueden probar solas (CLAUDE.md §20, tarea 5).

Las usa ``construir.py``. Nada de aquí va dentro del programa.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK_FILE = HERE / "tesseract.lock"
CONDA_FORGE = "https://conda.anaconda.org/conda-forge/"
APP_NAME = "Enviar a mi biblioteca"
APP_PUBLISHER = "Sistema de apoyo a la investigación"
EXE_NAME = "EnviarAMiBiblioteca"

# micromamba (BSD-3-Clause), para crear el entorno de Tesseract. Huella comprobada en la tarea 0.
MICROMAMBA_URL = "https://github.com/mamba-org/micromamba-releases/releases/download/2.10.0-1/micromamba-win-64"
MICROMAMBA_SHA256 = "6435d25936a58e4c23c83429f5e9d925405929725a10107aa2c6b38527eadb79"

# Datos de idioma de tessdata_fast (Apache-2.0), los mismos que usa el procesador desde el Paso 1.
TESSDATA_SHA256 = {
    "spa": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca",
    "osd": "9cf5d576fcc47564f11265841e5ca839001e7e6f38ff7f7aacf46d15a96b00ff",
}

# El runtime de Visual C++ no va en el paquete: si falta, el instalador lleva a la página oficial de Microsoft.
VC_RUNTIME = re.compile(r"^(vcruntime140(_\d+)?|msvcp140(_\w+)?|vcomp140|concrt140)\.dll$", re.IGNORECASE)
SYSTEM_PREFIXES = ("api-ms-win-", "ext-ms-")
# Paquetes que no pueden entrar (GPL o lo traen). libarchive solo en su variante «lgpl».
FORBIDDEN_PACKAGES = re.compile(r"jbig|lzo", re.IGNORECASE)


class BuildError(Exception):
    """El armado no puede seguir. Mensaje en español."""


# --- Lista fija de paquetes --------------------------------------------------------------------------


@dataclass(frozen=True)
class LockEntry:
    name: str
    version: str
    build: str
    sha256: str
    md5: str
    url: str

    @property
    def filename(self) -> str:
        return self.url.rsplit("/", 1)[-1]


def read_lock(path: Path) -> list[LockEntry]:
    entries = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 6:
            raise BuildError(f"{path.name}, línea {number}: se esperaban 6 columnas separadas por tabuladores.")
        entry = LockEntry(*parts)
        where = f"{path.name}, línea {number} ({entry.name})"
        if not entry.url.startswith(CONDA_FORGE):
            raise BuildError(f"{where}: el paquete no viene de conda-forge ({CONDA_FORGE}).")
        if not re.fullmatch(r"[0-9a-f]{64}", entry.sha256):
            raise BuildError(f"{where}: el sha256 no es válido.")
        if not re.fullmatch(r"[0-9a-f]{32}", entry.md5):
            raise BuildError(f"{where}: el md5 no es válido.")
        if FORBIDDEN_PACKAGES.search(entry.name) or (entry.name == "libarchive" and not entry.build.startswith("lgpl")):
            raise BuildError(f"{where}: paquete prohibido (GPL o lo trae).")
        entries.append(entry)
    return entries


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_sha256_bytes(data: bytes, expected: str, label: str) -> None:
    got = hashlib.sha256(data).hexdigest()
    if got != expected:
        raise BuildError(f"La huella de {label} no coincide (esperada {expected[:12]}…, obtenida {got[:12]}…).")


def check_sha256_file(path: Path, expected: str) -> None:
    got = sha256_file(path)
    if got != expected:
        raise BuildError(f"La huella de {Path(path).name} no coincide (esperada {expected[:12]}…, obtenida {got[:12]}…).")


# --- Datos de idioma ---------------------------------------------------------------------------------


def check_tessdata(source: Path, hashes: dict[str, str] = TESSDATA_SHA256) -> list[Path]:
    files = []
    for code, expected in hashes.items():
        path = Path(source) / f"{code}.traineddata"
        if not path.is_file():
            raise BuildError(f"Falta {path.name} en {source}.")
        check_sha256_file(path, expected)
        files.append(path)
    return files


# --- DLL que necesita Tesseract ---------------------------------------------------------------------


def pe_imports(path: Path) -> list[str]:
    """DLL que importa un ejecutable o una DLL (también las de carga diferida)."""
    import pefile  # solo para armar (MIT, viene con PyInstaller)

    pe = pefile.PE(str(path), fast_load=True)
    try:
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])  # fmt: skip
        names = [e.dll.decode("ascii") for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        names += [e.dll.decode("ascii") for e in getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])]
        return names
    finally:
        pe.close()


def dll_closure(
    start: Path,
    search_dir: Path,
    *,
    imports: Callable[[Path], Iterable[str]] = pe_imports,
    system_dir: Path | None = None,
) -> list[Path]:
    """``start`` y las DLL de ``search_dir`` que carga, directa o indirectamente.

    Quedan fuera las de Windows (``System32`` y los «api-ms-win-*» del CRT universal) y el runtime de
    Visual C++. Una DLL que no está ni aquí ni en Windows detiene el armado.
    """
    system_dir = system_dir or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    local = {p.name.lower(): p for p in Path(search_dir).iterdir() if p.is_file()}
    found: dict[str, Path] = {}
    todo = [Path(start)]
    while todo:
        current = todo.pop()
        if current.name.lower() in found:
            continue
        found[current.name.lower()] = current
        for name in imports(current):
            lower = name.lower()
            if lower in found or lower.startswith(SYSTEM_PREFIXES) or VC_RUNTIME.match(lower):
                continue
            if lower in local:
                todo.append(local[lower])
            elif not (system_dir / name).exists():
                raise BuildError(f"{current.name} necesita {name}, que no está ni en {search_dir} ni en Windows.")
    return sorted(found.values(), key=lambda p: p.name.lower())


# --- Recurso de versión de Windows ---------------------------------------------------------------


def version_info(version: str) -> str:
    """Texto del recurso de versión para PyInstaller (lo que se ve en «Propiedades → Detalles»)."""
    numbers = [int(n) for n in version.split(".")] + [0] * 4
    vers = tuple(numbers[:4])
    strings = [
        ("CompanyName", APP_PUBLISHER),
        ("FileDescription", APP_NAME),
        ("FileVersion", version),
        ("InternalName", EXE_NAME),
        ("OriginalFilename", f"{EXE_NAME}.exe"),
        ("ProductName", APP_NAME),
        ("ProductVersion", version),
    ]
    table = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings)
    return (
        "VSVersionInfo(\n"
        f"  ffi=FixedFileInfo(filevers={vers}, prodvers={vers}, mask=0x3f, flags=0x0, OS=0x40004,\n"
        "                    fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        f"  kids=[StringFileInfo([StringTable('0C0A04B0', [{table}])]),\n"
        "        VarFileInfo([VarStruct('Translation', [3082, 1200])])]\n"
        ")\n"
    )


# --- Condiciones de uso para la página de licencia del instalador -----------------------------------

_HEADING = re.compile(r"^\d+\.\s")
_ITEM = re.compile(r"^([a-z]\)|-)\s")


def unwrap_paragraphs(text: str) -> str:
    """Une las líneas de cada párrafo: la página de licencia de Inno Setup ajusta el texto al ancho.

    Los párrafos van separados por una línea en blanco. Un encabezado numerado («1. Uso») queda en su
    propio renglón, y cada punto de una lista («a) …», «- …») empieza renglón; el resto se une con un
    espacio. Así el texto fuente se puede seguir escribiendo con renglones cortos.
    """
    paragraphs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines: list[str] = []
        for line in (raw.strip() for raw in block.splitlines()):
            if not lines or _HEADING.match(line) or _ITEM.match(line) or _HEADING.match(lines[-1]):
                lines.append(line)
            else:
                lines[-1] += " " + line
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs) + "\n"
