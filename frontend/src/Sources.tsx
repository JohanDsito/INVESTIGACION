// Buscar fuentes en internet (CLAUDE.md §17): OpenAlex y Banco Mundial, con su acceso. Nada se une ni se esconde:
// los posibles duplicados llevan su motivo y el investigador decide (puede ocultarlos con un botón).
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Api } from "./api";
import { errorText } from "./parts";
import {
  ACCESS_LABELS,
  ACCESS_ORDER,
  accessCounts,
  filterResults,
  duplicateOfText,
  languageName,
  metaText,
  resultLinks,
  SOURCES,
  sourcesPath,
  statusText,
  summaryText,
  typeName,
} from "./sourcesLogic";
import type { AccessCode, SourceId, SourceResult, SourcesResponse } from "./types";

interface Props {
  api: Api;
}

export function Sources({ api }: Props) {
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState<Set<SourceId>>(() => new Set(SOURCES.map((s) => s.id)));
  const [result, setResult] = useState<SourcesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [access, setAccess] = useState<Set<AccessCode>>(() => new Set(ACCESS_ORDER));
  const [shownSources, setShownSources] = useState<Set<SourceId>>(() => new Set(SOURCES.map((s) => s.id)));
  const [hideDuplicates, setHideDuplicates] = useState(false);
  const request = useRef(0);
  const busy = useRef(false);
  const summaryRef = useRef<HTMLParagraphElement>(null);
  const focusAfter = useRef(false);

  useEffect(() => {
    if (focusAfter.current && !loading && result) {
      focusAfter.current = false;
      summaryRef.current?.focus();
    }
  }, [result, loading]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    const q = text.trim();
    if (!q) {
      setError("Escribe qué quieres buscar.");
      return;
    }
    if (chosen.size === 0) {
      setError("Elige al menos una fuente.");
      return;
    }
    const id = ++request.current;
    busy.current = true;
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<SourcesResponse>(sourcesPath(q, SOURCES.map((s) => s.id).filter((s) => chosen.has(s))));
      if (id !== request.current) return;
      setResult(response);
      setAccess(new Set(ACCESS_ORDER));
      setShownSources(new Set(response.sources.map((s) => s.source)));
      setHideDuplicates(false);
      focusAfter.current = true;
    } catch (e) {
      if (id !== request.current) return;
      setError(errorText(e));
      setResult(null);
    } finally {
      if (id === request.current) {
        busy.current = false;
        setLoading(false);
      }
    }
  }

  function toggle<T>(set: Set<T>, value: T, apply: (next: Set<T>) => void) {
    const next = new Set(set);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    apply(next);
  }

  const counts = result ? accessCounts(result.results) : new Map<AccessCode, number>();
  const visible = result ? filterResults(result.results, access, shownSources, hideDuplicates) : [];
  const visibleNumbers = new Set(visible.map((r) => r.number));
  const answered = result ? result.sources.filter((s) => s.status === "ok") : [];

  return (
    <div className="search sources">
      <form className="panel search-form" onSubmit={submit} noValidate>
        <h1>Buscar fuentes en internet</h1>
        <div className="search-row">
          <label htmlFor="sources-q" className="sr-only">
            Tema de búsqueda
          </label>
          <input
            id="sources-q"
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-describedby="sources-help"
            autoComplete="off"
          />
          <button type="submit" className="primary" aria-disabled={loading || undefined}>
            Buscar en internet
          </button>
        </div>
        <p id="sources-help" className="help">
          Las palabras se buscan tal como las escribes. En el Banco Mundial las tildes cuentan: «educación» y «educacion» dan
          resultados distintos. Prueba también en inglés.
        </p>
        <fieldset className="options source-choice">
          <legend className="sr-only">Fuentes en las que buscar</legend>
          {SOURCES.map((s) => (
            <label key={s.id} className="check">
              <input type="checkbox" checked={chosen.has(s.id)} onChange={() => toggle(chosen, s.id, setChosen)} />
              <span>
                {s.label} <span className="muted">({s.help})</span>
              </span>
            </label>
          ))}
        </fieldset>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
      </form>

      <section className="results" aria-label="Hallazgos" aria-busy={loading}>
        {loading && <p className="muted loading">Buscando en las fuentes… puede tardar unos segundos.</p>}
        {result && (
          <>
            <p className="summary" role="status" ref={summaryRef} tabIndex={-1}>
              {summaryText(result.results, result.possible_duplicates)} · las fuentes se alternan, cada una por su relevancia
            </p>
            <ul className="source-status">
              {result.sources.map((s) => (
                <li key={s.source} className={s.status === "error" ? "notice" : "muted"}>
                  {statusText(s)}
                </li>
              ))}
            </ul>
            {result.notes.map((n) => (
              <p key={n} className="notice">
                {n}
              </p>
            ))}
            {result.results.length > 0 && (
              <div className="panel access-filters">
                <fieldset>
                  <legend>Acceso</legend>
                  <div className="toggles">
                    {ACCESS_ORDER.filter((a) => counts.has(a)).map((a) => (
                      <button
                        key={a}
                        type="button"
                        className={`toggle access-${a}`}
                        aria-pressed={access.has(a)}
                        onClick={() => toggle(access, a, setAccess)}
                      >
                        {ACCESS_LABELS[a]} ({counts.get(a)})
                      </button>
                    ))}
                  </div>
                </fieldset>
                {answered.length > 1 && (
                  <fieldset>
                    <legend>Fuente</legend>
                    <div className="toggles">
                      {answered.map((s) => (
                        <button
                          key={s.source}
                          type="button"
                          className="toggle"
                          aria-pressed={shownSources.has(s.source)}
                          onClick={() => toggle(shownSources, s.source, setShownSources)}
                        >
                          {s.name}
                        </button>
                      ))}
                    </div>
                  </fieldset>
                )}
                {result.possible_duplicates > 0 && (
                  <fieldset>
                    <legend>Posibles duplicados</legend>
                    <div className="toggles">
                      <button
                        type="button"
                        className="toggle"
                        aria-pressed={hideDuplicates}
                        onClick={() => setHideDuplicates(!hideDuplicates)}
                      >
                        Ocultar posibles duplicados ({result.possible_duplicates})
                      </button>
                    </div>
                  </fieldset>
                )}
              </div>
            )}
            {result.results.length === 0 ? (
              <p className="panel empty">No se encontró nada. Prueba con otras palabras, sin tildes o en inglés.</p>
            ) : visible.length === 0 ? (
              <p className="panel empty">Ningún hallazgo cumple los filtros elegidos.</p>
            ) : (
              <>
                {visible.length < result.results.length && (
                  <p className="muted">
                    Se muestran {visible.length} de {result.results.length} resultados (filtros activos).
                  </p>
                )}
                <ol className="hits">
                  {visible.map((r) => (
                    <li key={r.number}>
                      <SourceCard
                        result={r}
                        duplicateOf={duplicateOfText(r, result.results)}
                        headShown={r.duplicate !== null && visibleNumbers.has(r.duplicate.of)}
                      />
                    </li>
                  ))}
                </ol>
              </>
            )}
            <p className="muted attribution">{result.attribution}</p>
          </>
        )}
      </section>
    </div>
  );
}

function cardId(n: number): string {
  return `fuente-${n}`;
}

interface CardProps {
  result: SourceResult;
  duplicateOf: string | null;
  headShown: boolean;
}

function SourceCard({ result: r, duplicateOf, headShown }: CardProps) {
  const meta = metaText(r);
  const links = resultLinks(r);
  const language = languageName(r.language);
  const goToHead = () => {
    const head = r.duplicate ? document.getElementById(cardId(r.duplicate.of)) : null;
    head?.focus();
    head?.scrollIntoView?.({ block: "nearest" });
  };
  return (
    <article
      id={cardId(r.number)}
      tabIndex={-1}
      className={r.duplicate ? "hit source-card duplicate enter" : "hit source-card enter"}
      aria-label={`n.º ${r.number}: ${r.title ?? "sin título"}`}
    >
      {r.duplicate && (
        <div className="duplicate-note">
          <p>
            Posible duplicado del {duplicateOf}: {r.duplicate.label}
          </p>
          {headShown ? (
            <button type="button" className="link" onClick={goToHead}>
              Ir al n.º {r.duplicate.of}
            </button>
          ) : (
            <span className="muted">(el n.º {r.duplicate.of} está oculto por los filtros)</span>
          )}
        </div>
      )}
      <div className="tags">
        <span className="number">n.º {r.number}</span>
        <span className={`access access-${r.access}`}>{r.access_label}</span>
        {r.in_library.length > 0 && <span className="source">Ya está en tu biblioteca · {r.in_library.join(", ")}</span>}
      </div>
      <h3>{r.title ?? "[sin título en la fuente]"}</h3>
      {meta && <p className="source-meta">{meta}</p>}
      <p className="muted source-found">
        {[`Fuente: ${r.source_name}`, typeName(r), language ? `idioma: ${language}` : null].filter(Boolean).join(" · ")}
      </p>
      {links.length > 0 && (
      <div className="actions">
        {links.map((link, i) => (
          <a
            key={link.href}
            className={i === 0 ? "link-button primary" : "link-button"}
            href={link.href}
            target="_blank"
            rel="noopener noreferrer"
          >
            {link.label}
            <span className="sr-only"> (se abre en otra pestaña)</span>
          </a>
        ))}
      </div>
      )}
    </article>
  );
}
