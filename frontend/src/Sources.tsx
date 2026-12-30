// Buscar fuentes en internet (CLAUDE.md §17 y §18): OpenAlex, Banco Mundial, ERIC y LA Referencia, con su acceso.
// La CEPAL no permite consultas automáticas: se ofrece buscar a mano, como a LA Referencia si está bloqueada. Nada se une ni se esconde:
// los posibles duplicados llevan su motivo y el investigador decide (puede ocultarlos con un botón). Cada resultado
// del Banco Mundial dice su tipo, con un filtro en pantalla, y se puede elegir qué tipos traer (por defecto, todo).
// Español e inglés a la vez (§19): la versión en inglés sale del glosario, se puede corregir, y una palabra que no
// está en el glosario se puede agregar desde aquí; cada resultado dice con qué versión se encontró.
// Búsqueda web (§21): tres grupos de sitios (gobierno, organismos, prensa) con Tavily; cada resultado trae título,
// enlace, fragmento corto, fecha y plataforma (nunca el texto completo). Se ve cuántas búsquedas quedan en el mes.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Api } from "./api";
import { plural } from "./logic";
import { isNarrow } from "./layout";
import { errorText, SectionHead } from "./parts";
import {
  ALL_SOURCE_IDS,
  ACCESS_LABELS,
  ACCESS_ORDER,
  accessCounts,
  archiveUrl,
  copyLabel,
  DOC_GROUP_LABELS,
  DOC_GROUP_ORDER,
  type EnglishOption,
  filterResults,
  foundWithText,
  groupCounts,
  duplicateOfText,
  languageCounts,
  languageName,
  LINK_HELP,
  metaText,
  resultLinks,
  scholarUrl,
  SEARCH_LANGUAGE_NAMES,
  SEARCH_LANGUAGES,
  sourceIsOk,
  SOURCES,
  sourcesPath,
  statusText,
  summaryText,
  typeName,
  usageText,
  visibleStatuses,
  WB_SCOPES,
  WEB_GROUPS,
  webCredits,
} from "./sourcesLogic";
import type {
  AccessCode,
  DocGroup,
  EnglishBlock,
  GlossaryEntry,
  SearchLanguage,
  SourceId,
  SourceResult,
  SourcesResponse,
  WebGroupId,
  WebInfo,
  WebUsage,
  WorldBankScope,
} from "./types";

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
  const [shownSources, setShownSources] = useState<Set<SourceId>>(() => new Set(ALL_SOURCE_IDS));
  const [hideDuplicates, setHideDuplicates] = useState(false);
  const [wbScope, setWbScope] = useState<WorldBankScope>("all");
  const [groups, setGroups] = useState<Set<DocGroup>>(() => new Set(DOC_GROUP_ORDER));
  const [english, setEnglish] = useState(true);
  const [languages, setLanguages] = useState<Set<SearchLanguage>>(() => new Set(SEARCH_LANGUAGES));
  const [enText, setEnText] = useState("");
  // Las opciones van en un recuadro: abierto en pantalla ancha, cerrado en el celular (el tema queda a la vista).
  const [optionsOpen, setOptionsOpen] = useState(() => !isNarrow());
  // Búsqueda web (§21): qué ofrece el servidor, grupos elegidos, inglés (apagado: duplica los créditos) y lo que queda.
  const [webInfo, setWebInfo] = useState<WebInfo | null>(null);
  const [webChosen, setWebChosen] = useState<Set<WebGroupId>>(() => new Set(WEB_GROUPS.map((g) => g.id)));
  const [webEnglish, setWebEnglish] = useState(false);
  const [usage, setUsage] = useState<WebUsage | null>(null);
  // La búsqueda que se muestra: con su consulta y si se pidió en inglés (para corregirla o repetirla).
  const [last, setLast] = useState<{ q: string; english: boolean } | null>(null);
  const [searchCount, setSearchCount] = useState(0); // cada búsqueda nueva reinicia el recuadro de la versión en inglés
  const request = useRef(0);
  const busy = useRef(false);
  const summaryRef = useRef<HTMLParagraphElement>(null);
  const focusAfter = useRef(false);

  useEffect(() => {
    let live = true;
    api
      .get<WebInfo>("/sources/web")
      .then((info) => {
        if (!live) return;
        setWebInfo(info);
        setUsage(info.usage);
      })
      .catch(() => {}); // sin respuesta, la búsqueda web no se ofrece (y no gasta nada)
    return () => {
      live = false;
    };
  }, [api]);

  const webOn = webInfo?.configured === true;

  useEffect(() => {
    if (focusAfter.current && !loading && result) {
      focusAfter.current = false;
      summaryRef.current?.focus();
    }
  }, [result, loading]);

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(text.trim(), { search: english });
  }

  async function run(q: string, englishOption: EnglishOption) {
    if (busy.current) return;
    if (!q) {
      setError("Escribe qué quieres buscar.");
      return;
    }
    const ids: SourceId[] = [
      ...SOURCES.map((s) => s.id).filter((s) => chosen.has(s)),
      ...(webOn ? WEB_GROUPS.map((g) => g.id).filter((g) => webChosen.has(g)) : []),
    ];
    if (ids.length === 0) {
      setOptionsOpen(true); // las fuentes se eligen ahí: con el recuadro cerrado, el aviso no se entendería
      setError("Elige al menos una fuente.");
      return;
    }
    const id = ++request.current;
    busy.current = true;
    setLoading(true);
    setError(null);
    try {
      const response = await api.get<SourcesResponse>(sourcesPath(q, ids, undefined, wbScope, englishOption, { webEnglish }));
      if (id !== request.current) return;
      setResult(response);
      if (response.web?.usage) setUsage(response.web.usage);
      setLast({ q, english: englishOption.search });
      setSearchCount((n) => n + 1);
      setEnText(response.english?.query ?? "");
      setAccess(new Set(ACCESS_ORDER));
      setShownSources(new Set(response.sources.map((s) => s.source)));
      setHideDuplicates(false);
      setGroups(new Set(DOC_GROUP_ORDER));
      setLanguages(new Set(SEARCH_LANGUAGES));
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
  const bilingual = result?.english?.searched === true;
  const languagesFound = result ? languageCounts(result.results) : new Map<SearchLanguage, number>();
  const visible = result
    ? filterResults(result.results, access, shownSources, hideDuplicates, groups, bilingual ? languages : undefined)
    : [];
  const visibleNumbers = new Set(visible.map((r) => r.number));
  const answered = result ? result.sources.filter((s) => s.status === "ok") : [];

  return (
    <div className="search sources">
      <SectionHead title="Buscar fuentes en internet">
        Busca documentos nuevos en bases académicas, sitios institucionales y prensa.
      </SectionHead>
      <form className="panel search-form" onSubmit={submit} noValidate>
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
        <details className="search-options" open={optionsOpen} onToggle={(e) => setOptionsOpen(e.currentTarget.open)}>
          <summary>
            <strong>Opciones de búsqueda:</strong>{" "}
            <span className="muted">
              {sourcesOptionsText(chosen.size, webOn ? webChosen.size : null, english)}
            </span>
          </summary>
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
          {webOn && webInfo && (
            <WebChoice
              info={webInfo}
              chosen={webChosen}
              onToggle={(g) => toggle(webChosen, g, setWebChosen)}
              english={webEnglish}
              onEnglish={() => setWebEnglish(!webEnglish)}
              usage={usage}
            />
          )}
          {webInfo && !webOn && (
            <p className="help">La búsqueda web no está configurada en este servidor: se busca solo en las fuentes de arriba.</p>
          )}
          <label className="check english-choice">
            <input type="checkbox" checked={english} onChange={() => setEnglish(!english)} aria-describedby="english-help" />
            <span>Buscar también en inglés</span>
          </label>
          <p id="english-help" className="help">
            La versión en inglés se arma con el glosario de la pestaña «Vocabulario»; después de buscar puedes corregirla.
          </p>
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
        </details>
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
            {result.web?.notice && (
              <p className="notice" role="status">
                {result.web.notice}
              </p>
            )}
            {result.web?.provider === "brave" && (
              <p className="notice">Tavily se quedó sin cupo este mes: la búsqueda web la hizo Brave.</p>
            )}
            <ul className="source-status">
              {visibleStatuses(result.sources).map((s) => (
                <li key={s.source} className={sourceIsOk(s) ? "muted" : "notice"}>
                  {statusText(s, result.worldbank_scope)}
                </li>
              ))}
            </ul>
            {result.english && last?.english && (
              <EnglishPanel
                key={searchCount}
                api={api}
                block={result.english}
                value={enText}
                onChange={setEnText}
                onSearchEdited={() => last && void run(last.q, { search: true, query: enText })}
                onSearchAgain={() => last && void run(last.q, { search: true })}
              />
            )}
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
                {bilingual && (
                  <fieldset>
                    <legend>Idioma de la búsqueda</legend>
                    <div className="toggles">
                      {SEARCH_LANGUAGES.filter((l) => languagesFound.has(l)).map((l) => (
                        <button
                          key={l}
                          type="button"
                          className="toggle"
                          aria-pressed={languages.has(l)}
                          onClick={() => toggle(languages, l, setLanguages)}
                        >
                          Encontrados en {SEARCH_LANGUAGE_NAMES[l]} ({languagesFound.get(l)})
                        </button>
                      ))}
                    </div>
                  </fieldset>
                )}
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
                        showFound={bilingual}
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
  showFound: boolean;
}

function ExternalLink({ href, className, children }: { href: string; className?: string; children: ReactNode }) {
  return (
    <a className={className} href={href} target="_blank" rel="noopener noreferrer">
      {children}
      <span className="sr-only"> (se abre en otra pestaña)</span>
    </a>
  );
}

function SourceCard({ result: r, duplicateOf, headShown, showFound }: CardProps) {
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
        {showFound && <span className="found-with">{foundWithText(r.found_with)}</span>}
        {r.in_library.length > 0 && <span className="source">Ya está en tu biblioteca · {r.in_library.join(", ")}</span>}
      </div>
      <h3>{r.title ?? "[sin título en la fuente]"}</h3>
      {meta && <p className="source-meta">{meta}</p>}
      {r.snippet && <p className="snippet">{r.snippet}</p>}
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

// --- Búsqueda web (§21) ----------------------------------------------------------------------------

interface WebChoiceProps {
  info: WebInfo;
  chosen: Set<WebGroupId>;
  onToggle: (group: WebGroupId) => void;
  english: boolean;
  onEnglish: () => void;
  usage: WebUsage | null;
}

/** Grupos de sitios de la búsqueda web, cuántos créditos gasta una búsqueda, cuántas quedan y la privacidad. */
function WebChoice({ info, chosen, onToggle, english, onEnglish, usage }: WebChoiceProps) {
  const credits = webCredits(chosen.size, english);
  return (
    <fieldset className="options web-choice" aria-describedby="web-help">
      <legend>Web: sitios institucionales y prensa</legend>
      {WEB_GROUPS.map((g) => (
        <label key={g.id} className="check">
          <input type="checkbox" checked={chosen.has(g.id)} onChange={() => onToggle(g.id)} />
          <span>{g.label}</span>
        </label>
      ))}
      <label className="check">
        <input type="checkbox" checked={english} onChange={onEnglish} />
        <span>
          Buscar también en inglés en la web <span className="muted">(gasta el doble)</span>
        </span>
      </label>
      <p id="web-help" className="help">
        {credits === 0
          ? "No se buscará en la web."
          : `Cada búsqueda gasta ${plural(credits, "crédito", "créditos")}: uno por grupo${english ? " y por idioma" : ""}.`}{" "}
        {usage && usageText(usage)}
      </p>
      <p className="help">{info.privacy}</p>
      <details className="web-sites">
        <summary>Ver los sitios incluidos</summary>
        {info.groups.map((g) => (
          <div key={g.key}>
            <h3>{g.label}</h3>
            <ul>
              {g.sites.map((site) => (
                <li key={site.domain}>
                  {site.name} <span className="muted">({site.domain})</span>
                  {site.priority && (
                    <>
                      {" "}
                      <span className="priority-tag">prioridad</span>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </details>
    </fieldset>
  );
}

// --- Búsqueda en inglés (§19) ---------------------------------------------------------------------

interface EnglishPanelProps {
  api: Api;
  block: EnglishBlock;
  value: string;
  onChange: (value: string) => void;
  onSearchEdited: () => void;
  onSearchAgain: () => void;
}

/** La versión en inglés: con qué se buscó, qué traducciones están por revisar, qué palabras quedaron
 *  fuera (con el botón para agregarlas al glosario) y el campo para corregirla. */
function EnglishPanel({ api, block, value, onChange, onSearchEdited, onSearchAgain }: EnglishPanelProps) {
  const [adding, setAdding] = useState<string | null>(null);
  const [added, setAdded] = useState<GlossaryEntry[]>([]);
  const againRef = useRef<HTMLButtonElement>(null);
  const addedWords = new Set(added.map((e) => e.term_es.toLowerCase()));

  useEffect(() => {
    if (added.length > 0) againRef.current?.focus();
  }, [added]);

  function submit(event: FormEvent) {
    event.preventDefault();
    onSearchEdited();
  }

  return (
    <section className="panel english-panel" aria-labelledby="english-title">
      <h2 id="english-title">Búsqueda en inglés</h2>
      {block.searched && (
        <p>
          {block.origin === "edited" ? "Se buscó también con tu versión (corregida por ti): " : "Se buscó también en inglés, con el glosario: "}
          <strong>«{block.query}»</strong>
        </p>
      )}
      {block.proposed.length > 0 && (
        <ul className="proposed-terms">
          {block.proposed.map((p) => (
            <li key={`${p.term_es}→${p.term_en}`}>
              <span>
                «{p.term_es}» → «{p.term_en}»
              </span>{" "}
              <span className="proposed-tag">traducción propuesta, por revisar</span>
            </li>
          ))}
        </ul>
      )}
      {block.notices.map((n) => (
        <p key={n} className="notice">
          {n}
        </p>
      ))}
      {block.dropped.some((w) => !addedWords.has(w.toLowerCase())) && (
        <div className="actions add-words">
          {block.dropped
            .filter((w) => !addedWords.has(w.toLowerCase()))
            .map((w) => (
              <button key={w} type="button" className="secondary" aria-expanded={adding === w} onClick={() => setAdding(adding === w ? null : w)}>
                Agregar «{w}» al glosario
              </button>
            ))}
        </div>
      )}
      {adding && (
        <AddToGlossary
          key={adding}
          api={api}
          word={adding}
          onCancel={() => setAdding(null)}
          onAdded={(entry) => {
            setAdding(null);
            setAdded((list) => [...list, entry]);
          }}
        />
      )}
      {added.length > 0 && (
        <div className="added-words" role="status">
          {added.map((e) => (
            <p key={e.id}>
              Se agregó «{e.term_es}» → «{e.term_en}» al glosario.
            </p>
          ))}
          <button ref={againRef} type="button" className="primary" onClick={onSearchAgain}>
            Buscar de nuevo
          </button>{" "}
          <span className="muted">para usar el glosario con lo que agregaste.</span>
        </div>
      )}
      <form className="english-edit" onSubmit={submit} noValidate>
        <label htmlFor="sources-en">Versión en inglés</label>
        <div className="search-row">
          <input id="sources-en" type="search" value={value} onChange={(e) => onChange(e.target.value)} autoComplete="off" aria-describedby="sources-en-help" />
          <button type="submit" className="secondary">
            Buscar con esta versión
          </button>
        </div>
        <p id="sources-en-help" className="help">
          Corrígela si no es lo que buscas: se busca tal como la escribes. «Buscar en internet» vuelve a usar el glosario.
        </p>
      </form>
    </section>
  );
}

function AddToGlossary({
  api,
  word,
  onCancel,
  onAdded,
}: {
  api: Api;
  word: string;
  onCancel: () => void;
  onAdded: (entry: GlossaryEntry) => void;
}) {
  const [es, setEs] = useState(word);
  const [en, setEn] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const enRef = useRef<HTMLInputElement>(null);
  useEffect(() => enRef.current?.focus(), []);
  const title = `Agregar «${word}» al glosario`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    if (!es.trim()) {
      setError("Escribe el término en español.");
      return;
    }
    if (!en.trim()) {
      setError("Escribe la traducción al inglés.");
      return;
    }
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      const entry = await api.post<GlossaryEntry>("/glossary", { term_es: es.trim(), term_en: en.trim(), note: note.trim() || null });
      onAdded(entry);
    } catch (e) {
      setError(errorText(e));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <form className="panel vocab-form" aria-label={title} onSubmit={submit} noValidate>
      <div className="field-row">
        <label>
          En español
          <input value={es} onChange={(e) => setEs(e.target.value)} />
        </label>
        <label>
          En inglés
          <input ref={enRef} value={en} onChange={(e) => setEn(e.target.value)} />
        </label>
      </div>
      <label>
        Nota (opcional)
        <input value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <p className="help">Queda confirmado a tu nombre; puedes cambiarlo o borrarlo en la pestaña «Vocabulario».</p>
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" aria-disabled={saving || undefined}>
          Guardar en el glosario
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

/** Resumen de las opciones, para verlas con el recuadro cerrado. `webGroups` es nulo sin búsqueda web. */
export function sourcesOptionsText(sources: number, webGroups: number | null, english: boolean): string {
  return [
    plural(sources, "fuente", "fuentes"),
    webGroups === null ? null : `web: ${plural(webGroups, "grupo", "grupos")}`,
    english ? "también en inglés" : "solo en español",
  ]
    .filter(Boolean)
    .join(" · ");
}
