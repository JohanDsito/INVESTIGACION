"""Inventario de archivos del programa empaquetado (CLAUDE.md §20, tarea 5).

Cada archivo del paquete tiene que estar en una regla con su componente (y por tanto con su licencia,
ver ``armar.COMPONENTS``). Un archivo sin regla o uno prohibido detiene el armado:

- prohibidos: las copias del runtime de Visual C++ (no se redistribuyen: si falta, el instalador lleva a la
  página oficial de Microsoft) y lo que es GPL o lo trae (libjbig, lzo, el runtime de GCC);
- los archivos de Tesseract (``tesseract/*.exe|dll``) cuentan solo si pertenecen a un paquete de la
  lista fija de conda-forge (``tesseract.lock``): su componente es ``conda:<paquete>``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

FORBIDDEN = re.compile(
    r"^(vcruntime140(_\d+)?|msvcp140(_\w+)?|vcomp140|concrt140)\.dll$"
    r"|jbig|lzo|^libgcc|^libstdc\+\+|^libwinpthread",
    re.IGNORECASE,
)
# La regla de prohibidos mira solo los binarios: los textos de licencia pueden nombrar esas bibliotecas.
BINARY_SUFFIXES = (".dll", ".exe", ".pyd")

# (patrón, componente); gana la primera regla que coincide. En fnmatch, «*» cruza carpetas.
RULES: tuple[tuple[str, str], ...] = (
    ("enviaramibiblioteca.exe", "programa"),
    ("_internal/processor/desktop/icono.ico", "icono"),
    ("_internal/pil/*.pyd", "pillow"),
    ("_internal/pypdfium2/*", "pypdfium2"),
    ("_internal/pypdfium2_raw/*", "pypdfium2"),
    ("_internal/tcl86t.dll", "tcltk"),
    ("_internal/tk86t.dll", "tcltk"),
    ("_internal/_tcl_data/*", "tcltk"),
    ("_internal/_tk_data/*", "tcltk"),
    ("_internal/tcl8/*", "tcltk"),
    ("_internal/libffi-*.dll", "libffi"),
    ("_internal/libcrypto-*.dll", "openssl"),
    ("_internal/libssl-*.dll", "openssl"),
    ("_internal/zlib1.dll", "zlib"),
    ("_internal/base_library.zip", "python"),
    ("_internal/python3*.dll", "python"),
    ("_internal/*.pyd", "python"),
    ("tesseract/tessdata/spa.traineddata", "tessdata_fast"),
    ("tesseract/tessdata/eng.traineddata", "tessdata_fast"),
    ("tesseract/tessdata/fra.traineddata", "tessdata_fast"),
    ("tesseract/tessdata/osd.traineddata", "tessdata_fast"),
    ("licencias/*", "licencias"),
)


@dataclass
class Inventory:
    components: dict[str, list[str]] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)


def classify(root: Path, *, conda_owner: Callable[[str], str | None]) -> Inventory:
    """``conda_owner(nombre)`` da el paquete de conda-forge dueño de un archivo de ``tesseract/``."""
    result = Inventory()
    for path in sorted(p for p in Path(root).rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        lower = rel.lower()
        if lower.endswith(BINARY_SUFFIXES) and FORBIDDEN.search(path.name):
            result.forbidden.append(rel)
            continue
        component = next((c for pattern, c in RULES if fnmatchcase(lower, pattern)), None)
        if component is None and lower.startswith("tesseract/") and "/" not in lower[len("tesseract/"):]:
            owner = conda_owner(path.name) if lower.endswith((".dll", ".exe")) else None
            component = f"conda:{owner}" if owner else None
        if component is None:
            result.unknown.append(rel)
        else:
            result.components.setdefault(component, []).append(rel)
    return result


def problems(inventory: Inventory) -> list[str]:
    out = [f"{rel}: archivo prohibido en el paquete (runtime de Visual C++ o código GPL)" for rel in inventory.forbidden]
    out += [f"{rel}: archivo sin licencia conocida en el inventario" for rel in inventory.unknown]
    return out
