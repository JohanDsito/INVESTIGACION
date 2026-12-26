"""PDF de prueba con texto de dominio público (Cervantes, *Don Quijote*, 1605), hecho con pypdfium2.

Sirve para la prueba real del almacenamiento: un PDF de verdad, con capa de texto y número de
página, que el procesador puede convertir en JSON. No usa material del cliente ni del repositorio.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

PAGES = [
    [
        "En un lugar de la Mancha, de cuyo nombre no quiero acordarme,",
        "no ha mucho tiempo que vivía un hidalgo de los de lanza en",
        "astillero, adarga antigua, rocín flaco y galgo corredor.",
        "Una olla de algo más vaca que carnero, salpicón las más noches,",
        "duelos y quebrantos los sábados, lentejas los viernes, algún",
        "palomino de añadidura los domingos, consumían las tres partes",
        "de su hacienda.",
    ],
    [
        "El resto della concluían sayo de velarte, calzas de velludo",
        "para las fiestas, con sus pantuflos de lo mesmo, y los días",
        "de entresemana se honraba con su vellorí de lo más fino.",
        "Tenía en su casa una ama que pasaba de los cuarenta, y una",
        "sobrina que no llegaba a los veinte, y un mozo de campo y",
        "plaza, que así ensillaba el rocín como tomaba la podadera.",
    ],
    [
        "Frisaba la edad de nuestro hidalgo con los cincuenta años;",
        "era de complexión recia, seco de carnes, enjuto de rostro,",
        "gran madrugador y amigo de la caza. Quieren decir que tenía",
        "el sobrenombre de Quijada, o Quesada, que en esto hay alguna",
        "diferencia en los autores que deste caso escriben.",
    ],
]


def _add_text(pdfium, raw, doc, page, text: str, x: float, y: float, size: float = 12.0) -> None:
    obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(size))
    data = (text + "\x00").encode("utf-16-le")
    buffer = ctypes.create_string_buffer(data, len(data))
    raw.FPDFText_SetText(obj, ctypes.cast(buffer, raw.FPDF_WIDESTRING))
    raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    raw.FPDFPage_InsertObject(page.raw, obj)


def make_pdf(path: Path) -> Path:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    doc = pdfium.PdfDocument.new()
    try:
        for number, lines in enumerate(PAGES, start=1):
            page = doc.new_page(595, 842)
            _add_text(pdfium, raw, doc, page, "DON QUIJOTE DE LA MANCHA", 200, 800, 10)
            y = 740.0
            for line in lines:
                _add_text(pdfium, raw, doc, page, line, 60, y)
                y -= 18
            _add_text(pdfium, raw, doc, page, str(number), 292, 40, 10)
            raw.FPDFPage_GenerateContent(page.raw)
            page.close()
        doc.save(str(path))
    finally:
        doc.close()
    return path
