-- 0017: OCR por verificar (Paso 4, tarea 7; esquema 1.2 del JSON del procesador).
--
-- Decisión del 27 dic. 2026: Tesseract puede saltarse líneas enteras de un escaneo con ruido sin dar
-- ninguna palabra, así que su confianza no lo delata (medido). El procesador busca tinta que no quedó
-- bajo ninguna palabra leída; si la hay, la página queda «OCR por verificar»: puede faltar texto, y
-- una cita «no encontrada» en ella puede deberse al escaneo. Es una marca distinta de la de la página
-- impresa (printed_needs_review).
--
-- Solo agrega una columna (falso en las filas existentes) y una regla. public.pages ya tiene RLS.

ALTER TABLE public.pages ADD COLUMN ocr_needs_review boolean NOT NULL DEFAULT false;

ALTER TABLE public.pages ADD CONSTRAINT pages_ocr_review_needs_ocr
    CHECK (NOT ocr_needs_review OR text_source = 'ocr');

COMMENT ON COLUMN public.pages.ocr_needs_review IS
    'El OCR dejó líneas con tinta sin leer: puede faltar texto; revisar la imagen de la página.';
