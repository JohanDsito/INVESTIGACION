"""Icono de «Enviar a mi biblioteca» (CLAUDE.md §20, tarea 6): un libro con una flecha hacia arriba.

Obra propia del proyecto, dibujada aquí con figuras simples (sin logos ni marcas de terceros). Colores de
la interfaz web: azul #1F5F8B y fondo claro. Se dibuja cada tamaño por separado, a 8 veces su tamaño y
reducido con suavizado, para que los tamaños pequeños queden nítidos.

Uso: ``python icono.py`` escribe ``src/processor/desktop/icono.ico``. Usa Pillow, que ya va dentro del
programa (la trae pytesseract); el icono resultante se guarda en el repositorio.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
OUT = Path(__file__).resolve().parents[1] / "src" / "processor" / "desktop" / "icono.ico"
COVER = (31, 95, 139, 255)  # #1F5F8B
SPINE = (21, 66, 97, 255)
PAGES = (246, 246, 243, 255)  # #F6F6F3
EDGE = (190, 190, 182, 255)
ARROW = (255, 255, 255, 255)
SUPER = 8


def draw(size: int) -> Image.Image:
    """El icono de ``size`` píxeles. Las medidas están en una rejilla de 32 y se escalan."""
    big = size * SUPER
    unit = big / 32
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def box(x0, y0, x1, y1):
        return [round(x0 * unit), round(y0 * unit), round(x1 * unit), round(y1 * unit)]

    # Hojas del libro (asoman por la derecha y por abajo) y la tapa, con el lomo a la izquierda.
    d.rounded_rectangle(box(6, 4, 28, 30), radius=round(2.5 * unit), fill=EDGE)
    d.rounded_rectangle(box(6, 3.5, 27, 28.5), radius=round(2.5 * unit), fill=PAGES)
    d.rounded_rectangle(box(4, 2, 25, 27), radius=round(2.5 * unit), fill=COVER)
    d.rounded_rectangle(box(4, 2, 9, 27), radius=round(2.5 * unit), fill=SPINE)
    d.rectangle(box(7, 2, 9, 27), fill=SPINE)

    # Flecha hacia arriba, centrada en la tapa: punta triangular y cuerpo.
    cx = 17
    d.polygon([tuple(round(v * unit) for v in point) for point in ((cx, 6.5), (cx + 6, 13.5), (cx - 6, 13.5))],
              fill=ARROW)  # fmt: skip
    d.rectangle(box(cx - 2.3, 13, cx + 2.3, 22.5), fill=ARROW)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def build(out: Path = OUT) -> Path:
    images = [draw(size) for size in SIZES]
    out.parent.mkdir(parents=True, exist_ok=True)
    largest = images[-1]
    largest.save(out, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT))
