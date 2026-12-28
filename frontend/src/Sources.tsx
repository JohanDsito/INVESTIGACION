// Buscar fuentes en internet (CLAUDE.md §17 y §18): OpenAlex, Banco Mundial, ERIC y LA Referencia, con su acceso.
// La CEPAL no permite consultas automáticas: se ofrece buscar a mano, como a LA Referencia si está bloqueada. Nada se une ni se esconde:
// los posibles duplicados llevan su motivo y el investigador decide (puede ocultarlos con un botón). Cada resultado
// del Banco Mundial dice su tipo, con un filtro en pantalla, y se puede elegir qué tipos traer (por defecto, todo).
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Api } from "./api";
import { errorText } from "./parts";
import {
  ACCESS_LABELS,
  ACCESS_ORDER,
  accessCounts,
  archiveUrl,
  copyLabel,
  DOC_GROUP_LABELS,
  DOC_GROUP_ORDER,
  filterResults,
  groupCounts,
  duplicateOfText,
  languageName,
  LINK_HELP,
  metaText,
  resultLinks,
  scholarUrl,
  SOURCES,
  sourcesPath,
  statusText,
  summaryText,
  typeName,
  WB_SCOPES,
} from "./sourcesLogic";
import type { AccessCode, DocGroup, SourceId, SourceResult, SourcesResponse, WorldBankScope } from "./types";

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
  const [wbScope, setWbScope] = useState<WorldBankScope>("all");
  const [groups, setGroups] = useState<Set<DocGroup>>(() => new Set(DOC_GROUP_ORDER));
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
      const ids = SOURCES.map((s) => s.id).filter((s) => chosen.has(s));
      const response = await api.get<SourcesResponse>(sourcesPath(q, ids, undefined, wbScope));
      if (id !== request.current) return;
      setResult(response);
      setAccess(new Set(ACCESS_ORDER));
      setShownSources(new Set(response.sources.map((s) => s.source)));
      setHideDuplicates(false);
      setGroups(new Set(DOC_GROUP_ORDER));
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
  const groupsFound = result ? groupCounts(result.results) : new Map<DocGroup, number>();
  const visible = result ? filterResults(result.results, access, shownSources, hideDuplicates, groups) : [];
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
          resultados distintos. ERIC está casi todo en inglés: para ver sus resultados, busca también en inglés.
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
        {chosen.has("worldbank") && (
          <fieldset className="options wb-scope" aria-describedby="wb-scope-help">
            <legend>Banco Mundial: qué traer</legend>
            {WB_SCOPES.map((option) => (
              <label key={option.id} className="check">
                <input
                  type="radio"
                  name="wb-scope"
                  value={option.id}
                  checked={wbScope === option.id}
                  onChange={() => setWbScope(option.id)}
                />
                <span>{option.label}</span>
              </label>
            ))}
            <p id="wb-scope-help" className="help">
              «Todo» incluye los documentos administrativos de los proyectos (planes de compras, ambientales, auditorías…).
              Con las otras opciones el Banco Mundial trae solo esos tipos; OpenAlex no cambia.
            </p>
          </fieldset>
        )}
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
                <li key={s.source} className={s.status === "ok" ? "muted" : "notice"}>
                  {statusText(s, result.worldbank_scope)}
                </li>
              ))}
            </ul>
            {result.manual_links.length > 0 && (
              <section className="manual-links" aria-labelledby="manual-links-title">
                <h2 id="manual-links-title">Buscar a mano</h2>
                <p className="muted">
                  La CEPAL no permite consultas automáticas: su repositorio se busca a mano (sus series también llegan por
                  OpenAlex). Cada enlace abre la misma búsqueda en el sitio de esa fuente.
                </p>
                <ul>
                  {result.manual_links.map((link) => (
                    <li key={link.key}>
                      <ExternalLink href={link.url}>{link.label}</ExternalLink>
                    </li>
                  ))}
                </ul>
              </section>
            )}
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
                {groupsFound.size > 1 && (
                  <fieldset>
                    <legend>Tipo (Banco Mundial)</legend>
                    <div className="toggles">
                      {DOC_GROUP_ORDER.filter((g) => groupsFound.has(g)).map((g) => (
                        <button
                          key={g}
                          type="button"
                          className="toggle"
                          aria-pressed={groups.has(g)}
                          onClick={() => toggle(groups, g, setGroups)}
                        >
                          {DOC_GROUP_LABELS[g]} ({groupsFound.get(g)})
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
                <p className="muted link-help">{LINK_HELP}</p>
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

function ExternalLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  return (
    <a className={className} href={href} target="_blank" rel="noopener noreferrer">
      {children}
      <span className="sr-only"> (se abre en otra pestaña)</span>
    </a>
  );
}

function SourceCard({ result: r, duplicateOf, headShown }: CardProps) {
  const meta = metaText(r);
  const links = resultLinks(r);
  const archive = archiveUrl(r);
  const scholar = scholarUrl(r);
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
        {r.doc_group && <span className={`doc-group doc-group-${r.doc_group}`}>{r.doc_group_label}</span>}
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
            <ExternalLink key={link.href} href={link.href} className={i === 0 ? "link-button primary" : "link-button"}>
              {link.label}
            </ExternalLink>
          ))}
        </div>
      )}
      {r.other_copies.length > 0 && (
        <details className="other-copies">
          <summary>Otras copias ({r.other_copies.length})</summary>
          <ul>
            {r.other_copies.map((c) => (
              <li key={c.url}>
                <ExternalLink href={c.url}>{copyLabel(c)}</ExternalLink>
              </li>
            ))}
          </ul>
        </details>
      )}
      {(archive || scholar) && (
        <p className="fallback-links">
          <span className="muted">¿No abre?</span>
          {archive && <ExternalLink href={archive}>Buscar en el archivo web</ExternalLink>}
          {scholar && <ExternalLink href={scholar}>Buscar el título en Google Académico</ExternalLink>}
        </p>
      )}
    </article>
  );
}
