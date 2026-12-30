"""PDF de prueba hecho a mano: ahora vive en el paquete (``processor.samplepdf``), que lo usa también
«Comprobar instalación». Se conserva este nombre para las pruebas."""

from processor.samplepdf import WORDS, page_lines, sample_pdf, sample_words

text_pdf = sample_pdf

__all__ = ["WORDS", "page_lines", "sample_words", "text_pdf"]
