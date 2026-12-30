"""PDF pequeño con capa de texto, hecho a mano (texto inventado, sin derechos de autor).

Lo usan las pruebas y «Comprobar instalación» del programa del PC, que lee su primera página con OCR.
Cada página lleva unas líneas de texto inventado y su número impreso al pie, en Helvetica (fuente
estándar de PDF, sin incrustar). Solo ASCII, para no depender de la codificación de la fuente.
"""

from __future__ import annotations

WORDS = (
    "la calidad de la escuela depende de los maestros y de los recursos que llegan a cada aula "
    "del municipio segun los informes de la secretaria y las pruebas que se aplican cada ano"
).split()


def page_lines(n: int, count: int = 14) -> list[str]:
    """Líneas distintas por página (texto inventado)."""
    lines = []
    for i in range(count):
        start = (n * 7 + i * 3) % len(WORDS)
        words = [WORDS[(start + k) % len(WORDS)] for k in range(11)]
        lines.append(f"Pagina {n} linea {i + 1}: " + " ".join(words) + ".")
    return lines


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def sample_pdf(n_pages: int = 3) -> bytes:
    objects: list[bytes] = []
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n_pages))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i in range(n_pages):
        n = i + 1
        body = ["BT /F1 11 Tf 14 TL 60 740 Td"]
        for line in page_lines(n):
            body.append(f"({_escape(line)}) Tj T*")
        body.append("ET")
        body.append(f"BT /F1 10 Tf 300 40 Td ({n}) Tj ET")
        stream = "\n".join(body).encode("latin-1")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def sample_words(page: int = 1) -> list[str]:
    """Las palabras de las líneas de una página, en minúsculas y sin signos (para medir el OCR)."""
    words = []
    for line in page_lines(page):
        words += [w.strip(".:,").lower() for w in line.split() if w.strip(".:,")]
    return words
