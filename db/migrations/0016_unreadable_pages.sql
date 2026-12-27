-- 0016: páginas cuya capa de texto no es fiable (Paso 4, tarea 7; esquema 1.1 del JSON del procesador).
--
-- Decisión del 27 dic. 2026: una página que falla la comprobación de seguridad del procesador ya
-- no rechaza el documento entero. Se rehace con OCR (text_source 'ocr') o, si no se puede, queda
-- fallida y sin texto (text_source 'none'). En los dos casos su capa de texto queda como
-- 'unreadable'. La comprobación no se debilita: solo cambia qué se hace con la página.
--
-- No toca filas: amplía las dos listas de valores permitidos de public.pages y agrega una regla.

ALTER TABLE public.pages DROP CONSTRAINT pages_text_source_check;
ALTER TABLE public.pages ADD CONSTRAINT pages_text_source_check
    CHECK (text_source IN ('pdf_text_layer', 'ocr', 'none'));

ALTER TABLE public.pages DROP CONSTRAINT pages_text_layer_status_check;
ALTER TABLE public.pages ADD CONSTRAINT pages_text_layer_status_check
    CHECK (text_layer_status IN ('text', 'no_text', 'low_quality', 'unreadable'));

-- Una página fallida ('none') es siempre una página con la capa de texto ilegible, y no tiene texto.
ALTER TABLE public.pages ADD CONSTRAINT pages_failed_page_is_unreadable
    CHECK (text_source <> 'none' OR (text_layer_status = 'unreadable' AND clean_text = ''));

COMMENT ON COLUMN public.pages.text_source IS
    'pdf_text_layer, ocr, o none (página fallida: su capa de texto no es fiable y no se pudo hacer OCR).';
COMMENT ON COLUMN public.pages.text_layer_status IS
    'text, no_text, low_quality, o unreadable (la capa de texto no pasó la comprobación de seguridad).';
