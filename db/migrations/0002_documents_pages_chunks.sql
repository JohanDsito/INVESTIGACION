-- 0002: documentos, páginas y fragmentos (CLAUDE.md §13).
--
-- La base guarda solo lo que se busca y se cita: texto limpio por página, página impresa con
-- su confianza, fragmentos con sus páginas y page_spans, y metadatos. Las líneas originales y
-- las cajas de palabras del OCR quedan en el JSON completo, en R2 (Paso 3).

-- Mantiene updated_at al día en las tablas que lo tienen.
CREATE FUNCTION public.set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$$;

CREATE TABLE public.documents (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id               text NOT NULL UNIQUE CHECK (doc_id ~ '^DOC-[0-9]{3,}$'),

    -- Metadatos para la ficha de la hoja 01 (opcionales hasta el Paso 5).
    title                text,
    authors              text,
    year_period          text,   -- "Año / período" de la matriz
    source_type          text,   -- "Tipo de fuente"
    institution          text,   -- "Organismo / institución / revista"
    corpus_category      text,   -- "Categoría del corpus"
    referenced_period    text,   -- período al que se refiere el documento (opcional)
    matrix_extra         jsonb NOT NULL DEFAULT '{}'::jsonb
                         CHECK (jsonb_typeof(matrix_extra) = 'object'),  -- resto de la hoja 01

    -- Procesamiento.
    source_file          text NOT NULL CHECK (source_file <> ''),
    sha256               text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    page_count           integer NOT NULL CHECK (page_count > 0),
    schema_version       text NOT NULL,
    processor_version    text NOT NULL,
    processing_config    jsonb NOT NULL CHECK (jsonb_typeof(processing_config) = 'object'),
    manual_rules         jsonb NOT NULL DEFAULT '[]'::jsonb
                         CHECK (jsonb_typeof(manual_rules) = 'array'),
    printed_page_summary jsonb NOT NULL CHECK (jsonb_typeof(printed_page_summary) = 'object'),

    -- Archivos en Cloudflare R2 (Paso 3): docs/<sha256>/original.pdf y procesado.json.gz.
    r2_pdf_key           text,
    r2_json_key          text,

    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER documents_set_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE public.pages (
    document_id          bigint NOT NULL REFERENCES public.documents (id) ON DELETE CASCADE,
    pdf_page             integer NOT NULL CHECK (pdf_page >= 1),
    text_source          text NOT NULL CHECK (text_source IN ('pdf_text_layer', 'ocr')),
    text_layer_status    text NOT NULL CHECK (text_layer_status IN ('text', 'no_text', 'low_quality')),

    -- Página impresa (CLAUDE.md §6 y §12). Regla "mejor nulo que equivocado".
    printed_page         text,      -- para citar: "44", "xii"; NULL = sin determinar
    printed_value        integer,   -- valor numérico (romanos convertidos)
    printed_style        text CHECK (printed_style IN ('arabic', 'roman')),
    printed_confidence   text NOT NULL
                         CHECK (printed_confidence IN ('high', 'inferred', 'manual', 'none')),
    printed_needs_review boolean NOT NULL,
    printed_raw          text,      -- el número tal como se leyó ("13 O"), si hubo lectura

    clean_text           text NOT NULL,

    PRIMARY KEY (document_id, pdf_page),
    -- Un número impreso siempre lleva su valor y su estilo; sin número, ninguno de los dos.
    CONSTRAINT pages_printed_complete CHECK (
        (printed_page IS NULL AND printed_value IS NULL AND printed_style IS NULL)
        OR (printed_page IS NOT NULL AND printed_value IS NOT NULL AND printed_style IS NOT NULL)
    ),
    -- Alta e inferida siempre tienen número; "none" nunca. "manual" puede forzar "sin número".
    CONSTRAINT pages_printed_confidence_matches CHECK (
        CASE printed_confidence
            WHEN 'none' THEN printed_page IS NULL
            WHEN 'manual' THEN true
            ELSE printed_page IS NOT NULL
        END
    )
);

CREATE TABLE public.chunks (
    id                       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id              bigint NOT NULL REFERENCES public.documents (id) ON DELETE CASCADE,
    chunk_index              integer NOT NULL CHECK (chunk_index >= 1),
    text                     text NOT NULL CHECK (text <> ''),
    overlap_prev             integer NOT NULL CHECK (overlap_prev >= 0),

    -- Página inicial y final, del PDF e impresas, para citar un pasaje que cruza de página.
    pdf_page_start           integer NOT NULL,
    pdf_page_end             integer NOT NULL,
    printed_page_start       text,
    printed_page_end         text,
    printed_confidence_start text NOT NULL
                             CHECK (printed_confidence_start IN ('high', 'inferred', 'manual', 'none')),
    printed_confidence_end   text NOT NULL
                             CHECK (printed_confidence_end IN ('high', 'inferred', 'manual', 'none')),

    -- Qué parte de cada página cubre el fragmento (posiciones en pages.clean_text).
    page_spans               jsonb NOT NULL CHECK (
                                 jsonb_typeof(page_spans) = 'array' AND jsonb_array_length(page_spans) >= 1
                             ),

    UNIQUE (document_id, chunk_index),
    CHECK (pdf_page_start <= pdf_page_end),
    FOREIGN KEY (document_id, pdf_page_start)
        REFERENCES public.pages (document_id, pdf_page) ON DELETE CASCADE,
    FOREIGN KEY (document_id, pdf_page_end)
        REFERENCES public.pages (document_id, pdf_page) ON DELETE CASCADE
);

-- Búsqueda de texto completo (estrategia C). Cambiar es_tsvector obliga a REINDEX.
CREATE INDEX chunks_text_fts_idx ON public.chunks USING gin (public.es_tsvector(text));

-- Búsqueda aproximada por trigramas: verificador de citas y tolerancia a errores de OCR.
CREATE INDEX chunks_text_trgm_idx ON public.chunks
    USING gin (public.f_unaccent(lower(text)) extensions.gin_trgm_ops);

COMMENT ON TABLE public.documents IS 'Un documento procesado (un PDF). doc_id es el DOC_ID de la matriz.';
COMMENT ON TABLE public.pages IS 'Texto limpio y página impresa de cada página del PDF.';
COMMENT ON TABLE public.chunks IS 'Fragmentos de ~1.000 caracteres con su página inicial y final.';
COMMENT ON COLUMN public.chunks.page_spans IS
    'Lista de {pdf_page, char_start, char_end, line_start, line_end}: parte de cada página que cubre.';
