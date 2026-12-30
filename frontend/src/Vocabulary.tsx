// Pestaña «Vocabulario» (CLAUDE.md §19): glosario español–inglés (arma la versión en inglés de «Buscar fuentes»)
// y sinónimos históricos (amplían la búsqueda en la biblioteca). Lo que agrega o edita el investigador queda
// confirmado a su nombre; borrar no elimina: queda marcado, en el registro de acciones, y se puede recuperar.
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import type { Api } from "./api";
import { bogotaTime } from "./evidenceLogic";
import { plural } from "./logic";
import { errorText, SectionHead } from "./parts";
import type { GlossaryEntry, GlossaryResponse, SynonymGroup, SynonymsResponse, SynonymTerm, VocabularyStatus } from "./types";
import { changedFields, entryMatches, pairText, parseTerms } from "./vocabularyLogic";

/** `reloadKey` cambia cada vez que se abre la pestaña: las listas se piden de nuevo (sin cerrar los formularios). */
const VOCAB_TABS = [
  { id: "glossary", label: "Glosario español–inglés" },
  { id: "synonyms", label: "Sinónimos históricos" },
] as const;
type VocabTab = (typeof VOCAB_TABS)[number]["id"];

/** Las dos partes van en pestañas; las dos quedan montadas, así que cambiar de pestaña no pierde lo escrito. */
export function Vocabulary({ api, reloadKey = 0 }: { api: Api; reloadKey?: number }) {
  const [tab, setTab] = useState<VocabTab>("glossary");
  const tabRefs = useRef<Partial<Record<VocabTab, HTMLButtonElement | null>>>({});

  // Patrón de pestañas: las flechas (y Inicio, Fin) cambian de pestaña y llevan el foco.
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = VOCAB_TABS.findIndex((t) => t.id === tab);
    const last = VOCAB_TABS.length - 1;
    const next =
      event.key === "ArrowRight" ? (index === last ? 0 : index + 1)
      : event.key === "ArrowLeft" ? (index === 0 ? last : index - 1)
      : event.key === "Home" ? 0
      : event.key === "End" ? last
      : null;
    if (next === null) return;
    event.preventDefault();
    const id = VOCAB_TABS[next].id;
    setTab(id);
    tabRefs.current[id]?.focus();
  }

  return (
    <div className="vocabulary">
      <SectionHead title="Vocabulario">El glosario español–inglés y los sinónimos que usan las búsquedas.</SectionHead>
      <div className="subtabs" role="tablist" aria-label="Partes del vocabulario" onKeyDown={onKeyDown}>
        {VOCAB_TABS.map((t) => (
          <button
            key={t.id}
            ref={(el) => {
              tabRefs.current[t.id] = el;
            }}
            type="button"
            role="tab"
            id={`vocab-tab-${t.id}`}
            aria-controls={`vocab-panel-${t.id}`}
            aria-selected={tab === t.id}
            tabIndex={tab === t.id ? 0 : -1}
            className={tab === t.id ? "subtab active" : "subtab"}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="vocab-panel-glossary" aria-labelledby="vocab-tab-glossary" hidden={tab !== "glossary"}>
        <Glossary api={api} reloadKey={reloadKey} />
      </div>
      <div role="tabpanel" id="vocab-panel-synonyms" aria-labelledby="vocab-tab-synonyms" hidden={tab !== "synonyms"}>
        <Synonyms api={api} reloadKey={reloadKey} />
      </div>
    </div>
  );
}

// --- Piezas compartidas -------------------------------------------------------------------------------

/** Estado con texto y forma de borde (no solo color): propuesto discontinuo, confirmado continuo, borrado punteado. */
function StatusTag({ status, by, at, deletedBy, deletedAt }: { status: VocabularyStatus; by?: string | null; at?: string | null; deletedBy: string | null; deletedAt: string | null }) {
  if (deletedAt) {
    return <span className="vocab-status deleted">{["borrado", deletedBy ? `por ${deletedBy}` : null].filter(Boolean).join(" ")} · {bogotaTime(deletedAt)}</span>;
  }
  if (status === "proposed") return <span className="vocab-status proposed">propuesto, por revisar</span>;
  const who = by ? ` por ${by}` : "";
  return <span className="vocab-status confirmed">confirmado{who}{at ? ` · ${bogotaTime(at)}` : ""}</span>;
}

interface FieldSpec {
  name: string;
  label: string;
  multiline?: boolean;
}

interface VocabFormProps {
  title: string;
  fields: FieldSpec[];
  initial?: Record<string, string | null>;
  submitLabel: string;
  help?: ReactNode;
  onSubmit: (values: Record<string, string>) => Promise<void>;
  onCancel: () => void;
}

/** Formulario corto: el foco va al primer campo; el error de la API se dice en el propio formulario. */
function VocabForm({ title, fields, initial = {}, submitLabel, help, onSubmit, onCancel }: VocabFormProps) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.name, initial[f.name] ?? ""])),
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);
  useEffect(() => formRef.current?.querySelector<HTMLElement>("input, textarea")?.focus(), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      await onSubmit(values);
    } catch (e) {
      setError(e instanceof FormProblem ? e.message : errorText(e));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <form ref={formRef} className="vocab-form" aria-label={title} onSubmit={submit} noValidate>
      <div className="field-row">
        {fields.map((f) => (
          <label key={f.name} className={f.multiline ? "wide" : undefined}>
            {f.label}
            {f.multiline ? (
              <textarea rows={4} value={values[f.name]} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
            ) : (
              <input value={values[f.name]} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />
            )}
          </label>
        ))}
      </div>
      {help && <p className="help">{help}</p>}
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" aria-disabled={saving || undefined}>
          {submitLabel}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

/** Un problema del dato, antes de llamar a la API. */
class FormProblem extends Error {}

/** Pregunta antes de borrar; el foco va a «Cancelar», la opción segura. */
function ConfirmDelete({ question, onYes, onCancel }: { question: string; onYes: () => Promise<void>; onCancel: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cancelRef = useRef<HTMLButtonElement>(null);
  useEffect(() => cancelRef.current?.focus(), []);

  async function yes() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await onYes();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  return (
    <div className="confirm-delete">
      <p>{question}</p>
      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="button" className="danger" onClick={yes} aria-disabled={busy || undefined}>
          Sí, borrar
        </button>
        <button ref={cancelRef} type="button" className="secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

/** Acción de un botón (confirmar, recuperar): su error se dice junto al botón. */
function useAction() {
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  async function run(action: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true;
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
    } finally {
      busy.current = false;
    }
  }
  const errorNode = error ? (
    <p className="alert" role="alert">
      {error}
    </p>
  ) : null;
  return { run, errorNode };
}

/** Mensaje de lo hecho; recibe el foco para que no se pierda cuando desaparece el botón pulsado. */
function useMessage() {
  const [message, setMessage] = useState<string | null>(null);
  const ref = useRef<HTMLParagraphElement>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (tick > 0) ref.current?.focus();
  }, [tick]);
  const say = (text: string) => {
    setMessage(text);
    setTick((n) => n + 1);
  };
  const node = (
    <p className="vocab-message" role="status" ref={ref} tabIndex={-1}>
      {message}
    </p>
  );
  return { say, node };
}

type Mode = "view" | "edit" | "delete" | "add";

// --- Glosario -----------------------------------------------------------------------------------------

function Glossary({ api, reloadKey }: { api: Api; reloadKey: number }) {
  const [entries, setEntries] = useState<GlossaryEntry[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showDeleted, setShowDeleted] = useState(false);
  const [filter, setFilter] = useState("");
  const [onlyProposed, setOnlyProposed] = useState(false);
  const [adding, setAdding] = useState(false);
  const { say, node: messageNode } = useMessage();

  useEffect(() => {
    let active = true;
    setLoadError(null);
    api
      .get<GlossaryResponse>(showDeleted ? "/glossary?deleted=true" : "/glossary")
      .then((r) => active && setEntries(r.entries))
      .catch((e) => active && setLoadError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, showDeleted, reloadKey]);

  /** Pone en la lista la entrada que devolvió la API (o la quita si quedó borrada y no se ven los borrados). */
  function place(e: GlossaryEntry) {
    setEntries((list) => {
      const rest = list ?? [];
      if (e.deleted_at && !showDeleted) return rest.filter((x) => x.id !== e.id);
      return rest.some((x) => x.id === e.id) ? rest.map((x) => (x.id === e.id ? e : x)) : [...rest, e];
    });
  }

  async function add(values: Record<string, string>) {
    const es = values.term_es.trim();
    const en = values.term_en.trim();
    if (!es || !en) throw new FormProblem("Escribe el término en español y su traducción al inglés.");
    const e = await api.post<GlossaryEntry>("/glossary", { term_es: es, term_en: en, note: values.note.trim() || null });
    place(e);
    setAdding(false);
    say(`Se agregó ${pairText(e)}.`);
  }

  const active = (entries ?? []).filter((e) => !e.deleted_at);
  const proposed = active.filter((e) => e.status === "proposed").length;
  const deleted = (entries ?? []).length - active.length;
  const shown = (entries ?? []).filter((e) => entryMatches(e, filter) && (!onlyProposed || (e.status === "proposed" && !e.deleted_at)));

  return (
    <section className="panel vocab-section" aria-labelledby="glossary-title">
      <h2 id="glossary-title" className="sr-only">
        Glosario español–inglés
      </h2>
      <p className="help">
        Con el glosario se arma la versión en inglés de «Buscar fuentes». Los pares propuestos (el vocabulario inicial) también
        traducen, marcados «traducción propuesta, por revisar», hasta que los confirmes. Lo que agregas o cambias queda
        confirmado a tu nombre. Borrar no elimina: el par queda en el registro y se puede recuperar.
      </p>
      {loadError && (
        <p className="alert" role="alert">
          {loadError}
        </p>
      )}
      {entries !== null && (
        <p className="summary">
          {plural(active.length, "par", "pares")} ·{" "}
          {proposed === 0 ? "ninguno por revisar" : plural(proposed, "propuesto, por revisar", "propuestos, por revisar")}
          {showDeleted && deleted > 0 ? ` · ${plural(deleted, "borrado", "borrados")}` : ""}
        </p>
      )}
      <div className="vocab-tools">
        <label className="vocab-filter">
          Filtrar el glosario
          <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} autoComplete="off" />
        </label>
        <label className="check">
          <input type="checkbox" checked={onlyProposed} onChange={() => setOnlyProposed(!onlyProposed)} />
          <span>Solo los propuestos, por revisar</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={showDeleted} onChange={() => setShowDeleted(!showDeleted)} />
          <span>Mostrar los borrados</span>
        </label>
        {!adding && (
          <button type="button" className="secondary" onClick={() => setAdding(true)}>
            Agregar un par
          </button>
        )}
      </div>
      {adding && (
        <VocabForm
          title="Agregar un par"
          fields={[
            { name: "term_es", label: "En español" },
            { name: "term_en", label: "En inglés" },
            { name: "note", label: "Nota (opcional)" },
          ]}
          submitLabel="Guardar"
          help="Si el par estaba borrado, se recupera."
          onSubmit={add}
          onCancel={() => setAdding(false)}
        />
      )}
      {messageNode}
      {entries === null && !loadError && <p className="muted">Cargando el glosario…</p>}
      {entries !== null && entries.length === 0 && <p className="empty">El glosario está vacío: agrega un par.</p>}
      {entries !== null && shown.length < entries.length && entries.length > 0 && (
        <p className="muted">
          Se muestran {shown.length} de {plural(entries.length, "par", "pares")}.
        </p>
      )}
      {shown.length > 0 && (
        <ul className="vocab-list">
          {shown.map((e) => (
            <GlossaryRow key={e.id} api={api} entry={e} onPlaced={place} say={say} />
          ))}
        </ul>
      )}
    </section>
  );
}

function GlossaryRow({ api, entry: e, onPlaced, say }: { api: Api; entry: GlossaryEntry; onPlaced: (e: GlossaryEntry) => void; say: (t: string) => void }) {
  const [mode, setMode] = useState<Mode>("view");
  const { run, errorNode } = useAction();
  const pair = pairText(e);

  async function edit(values: Record<string, string>) {
    const changes = changedFields({ term_es: e.term_es, term_en: e.term_en, note: e.note }, values);
    if ("term_es" in changes && !changes.term_es) throw new FormProblem("El término en español no puede quedar vacío.");
    if ("term_en" in changes && !changes.term_en) throw new FormProblem("El término en inglés no puede quedar vacío.");
    if (Object.keys(changes).length === 0) throw new FormProblem("No hay cambios que guardar.");
    const next = await api.patch<GlossaryEntry>(`/glossary/${e.id}`, changes);
    setMode("view");
    onPlaced(next);
    say(`Guardado: ${pairText(next)}.`);
  }

  return (
    <li className={e.deleted_at ? "vocab-item is-deleted" : "vocab-item"} aria-label={pair}>
      <div className="vocab-line">
        <span className="vocab-pair">{pair}</span>
        <StatusTag status={e.status} by={e.confirmed_by} at={e.confirmed_at} deletedBy={e.deleted_by} deletedAt={e.deleted_at} />
        {e.origin === "seed" && <span className="muted">vocabulario inicial</span>}
      </div>
      {e.note && <p className="vocab-note">{e.note}</p>}
      {mode === "view" && (
        <div className="actions">
          {e.deleted_at ? (
            <button
              type="button"
              className="secondary"
              onClick={() =>
                run(async () => {
                  const next = await api.post<GlossaryEntry>("/glossary", { term_es: e.term_es, term_en: e.term_en, note: e.note });
                  onPlaced(next);
                  say(`Recuperado: ${pairText(next)}.`);
                })
              }
            >
              Recuperar
            </button>
          ) : (
            <>
              {e.status === "proposed" && (
                <button
                  type="button"
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      const next = await api.post<GlossaryEntry>(`/glossary/${e.id}/confirm`);
                      onPlaced(next);
                      say(`Confirmado: ${pairText(next)}.`);
                    })
                  }
                >
                  Confirmar
                </button>
              )}
              <button type="button" className="secondary" onClick={() => setMode("edit")}>
                Editar
              </button>
              <button type="button" className="secondary" onClick={() => setMode("delete")}>
                Borrar
              </button>
            </>
          )}
        </div>
      )}
      {errorNode}
      {mode === "edit" && (
        <VocabForm
          title={`Editar ${pair}`}
          fields={[
            { name: "term_es", label: "En español" },
            { name: "term_en", label: "En inglés" },
            { name: "note", label: "Nota (opcional)" },
          ]}
          initial={{ term_es: e.term_es, term_en: e.term_en, note: e.note }}
          submitLabel="Guardar cambios"
          help={e.status === "proposed" ? "Al guardar queda confirmado a tu nombre." : undefined}
          onSubmit={edit}
          onCancel={() => setMode("view")}
        />
      )}
      {mode === "delete" && (
        <ConfirmDelete
          question={`¿Borrar ${pair}? Deja de usarse en la búsqueda en inglés; queda en el registro y puedes recuperarlo.`}
          onYes={async () => {
            const next = await api.del<GlossaryEntry>(`/glossary/${e.id}`);
            onPlaced(next);
            say(`Borrado: ${pair}.`);
          }}
          onCancel={() => setMode("view")}
        />
      )}
    </li>
  );
}

// --- Sinónimos históricos -----------------------------------------------------------------------------

function Synonyms({ api, reloadKey }: { api: Api; reloadKey: number }) {
  const [groups, setGroups] = useState<SynonymGroup[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showDeleted, setShowDeleted] = useState(false);
  const [adding, setAdding] = useState(false);
  const [reload, setReload] = useState(0);
  const { say, node: messageNode } = useMessage();

  useEffect(() => {
    let active = true;
    setLoadError(null);
    api
      .get<SynonymsResponse>(showDeleted ? "/synonyms?deleted=true" : "/synonyms")
      .then((r) => active && setGroups(r.groups))
      .catch((e) => active && setLoadError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, showDeleted, reload, reloadKey]);

  /** Tras cada cambio se vuelve a pedir la lista: un grupo y sus términos cambian juntos. */
  function done(text: string) {
    say(text);
    setReload((n) => n + 1);
  }

  async function add(values: Record<string, string>) {
    const label = values.label.trim();
    if (!label) throw new FormProblem("Escribe el nombre del grupo.");
    const terms = parseTerms(values.terms).map((term) => ({ term }));
    const g = await api.post<SynonymGroup>("/synonyms", { label, note: values.note.trim() || null, terms });
    setAdding(false);
    done(`Se agregó el grupo «${g.label}».`);
  }

  const active = (groups ?? []).filter((g) => !g.deleted_at);

  return (
    <section className="panel vocab-section" aria-labelledby="synonyms-title">
      <h2 id="synonyms-title" className="sr-only">
        Sinónimos históricos
      </h2>
      <p className="help">
        Los sinónimos amplían la búsqueda en tu biblioteca («Buscar»): al buscar un término de un grupo también se buscan los
        demás, con menos peso que lo que escribiste. Se pueden desactivar en cada búsqueda. No se usan en el verificador de
        citas ni en «Buscar fuentes». Borrar no elimina: queda en el registro y se puede recuperar.
      </p>
      {loadError && (
        <p className="alert" role="alert">
          {loadError}
        </p>
      )}
      {groups !== null && <p className="summary">{plural(active.length, "grupo", "grupos")}</p>}
      <div className="vocab-tools">
        <label className="check">
          <input type="checkbox" checked={showDeleted} onChange={() => setShowDeleted(!showDeleted)} />
          <span>Mostrar los borrados</span>
        </label>
        {!adding && (
          <button type="button" className="secondary" onClick={() => setAdding(true)}>
            Agregar un grupo
          </button>
        )}
      </div>
      {adding && (
        <VocabForm
          title="Agregar un grupo"
          fields={[
            { name: "label", label: "Nombre del grupo" },
            { name: "note", label: "Nota (opcional)" },
            { name: "terms", label: "Términos (uno por línea)", multiline: true },
          ]}
          submitLabel="Guardar"
          help="Si había un grupo borrado con ese nombre, se recupera."
          onSubmit={add}
          onCancel={() => setAdding(false)}
        />
      )}
      {messageNode}
      {groups === null && !loadError && <p className="muted">Cargando los sinónimos…</p>}
      {groups !== null && groups.length === 0 && (
        <p className="empty">Todavía no hay grupos de sinónimos: agrega uno con sus términos (p. ej., los nombres que tuvo la calidad en cada época).</p>
      )}
      {groups !== null && groups.length > 0 && (
        <ul className="vocab-list">
          {groups.map((g) => (
            <SynonymGroupItem key={g.id} api={api} group={g} done={done} />
          ))}
        </ul>
      )}
    </section>
  );
}

function SynonymGroupItem({ api, group: g, done }: { api: Api; group: SynonymGroup; done: (t: string) => void }) {
  const [mode, setMode] = useState<Mode>("view");
  const { run, errorNode } = useAction();
  const activeTerms = g.terms.filter((t) => !t.deleted_at).length;

  async function edit(values: Record<string, string>) {
    const changes = changedFields({ label: g.label, note: g.note }, values);
    if ("label" in changes && !changes.label) throw new FormProblem("El nombre del grupo no puede quedar vacío.");
    if (Object.keys(changes).length === 0) throw new FormProblem("No hay cambios que guardar.");
    const next = await api.patch<SynonymGroup>(`/synonyms/${g.id}`, changes);
    setMode("view");
    done(`Guardado: grupo «${next.label}».`);
  }

  async function addTerm(values: Record<string, string>) {
    const term = values.term.trim();
    if (!term) throw new FormProblem("Escribe el término.");
    const t = await api.post<SynonymTerm>(`/synonyms/${g.id}/terms`, { term, period: values.period.trim() || null, note: values.note.trim() || null });
    setMode("view");
    done(`Se agregó «${t.term}» a «${g.label}».`);
  }

  return (
    <li className={g.deleted_at ? "vocab-group is-deleted" : "vocab-group"} aria-label={`Grupo «${g.label}»`}>
      <div className="vocab-line">
        <h3>{g.label}</h3>
        {g.deleted_at && <StatusTag status="confirmed" deletedBy={g.deleted_by} deletedAt={g.deleted_at} />}
      </div>
      {g.note && <p className="vocab-note">{g.note}</p>}
      {mode === "view" && (
        <div className="actions">
          {g.deleted_at ? (
            <button
              type="button"
              className="secondary"
              onClick={() =>
                run(async () => {
                  const next = await api.post<SynonymGroup>("/synonyms", { label: g.label, note: g.note, terms: [] });
                  done(`Recuperado: grupo «${next.label}».`);
                })
              }
            >
              Recuperar el grupo
            </button>
          ) : (
            <>
              <button type="button" className="secondary" onClick={() => setMode("add")}>
                Agregar término
              </button>
              <button type="button" className="secondary" onClick={() => setMode("edit")}>
                Editar grupo
              </button>
              <button type="button" className="secondary" onClick={() => setMode("delete")}>
                Borrar grupo
              </button>
            </>
          )}
        </div>
      )}
      {errorNode}
      {mode === "edit" && (
        <VocabForm
          title={`Editar el grupo «${g.label}»`}
          fields={[
            { name: "label", label: "Nombre del grupo" },
            { name: "note", label: "Nota (opcional)" },
          ]}
          initial={{ label: g.label, note: g.note }}
          submitLabel="Guardar cambios"
          onSubmit={edit}
          onCancel={() => setMode("view")}
        />
      )}
      {mode === "add" && (
        <VocabForm
          title={`Agregar término a «${g.label}»`}
          fields={[
            { name: "term", label: "Término" },
            { name: "period", label: "Época (opcional)" },
            { name: "note", label: "Nota (opcional)" },
          ]}
          submitLabel="Guardar"
          help="Si el término estaba borrado en este grupo, se recupera."
          onSubmit={addTerm}
          onCancel={() => setMode("view")}
        />
      )}
      {mode === "delete" && (
        <ConfirmDelete
          question={`¿Borrar el grupo «${g.label}» y sus ${plural(activeTerms, "término", "términos")}? La búsqueda en tu biblioteca deja de usarlos; queda en el registro y puedes recuperarlo.`}
          onYes={async () => {
            const next = await api.del<SynonymGroup>(`/synonyms/${g.id}`);
            done(`Borrado: grupo «${next.label}».`);
          }}
          onCancel={() => setMode("view")}
        />
      )}
      {g.terms.length > 0 ? (
        <ul className="vocab-terms">
          {g.terms.map((t) => (
            <SynonymTermItem key={t.id} api={api} term={t} groupDeleted={g.deleted_at !== null} done={done} />
          ))}
        </ul>
      ) : (
        <p className="muted">Sin términos.</p>
      )}
    </li>
  );
}

function SynonymTermItem({ api, term: t, groupDeleted, done }: { api: Api; term: SynonymTerm; groupDeleted: boolean; done: (text: string) => void }) {
  const [mode, setMode] = useState<Mode>("view");
  const { run, errorNode } = useAction();
  const name = `«${t.term}»`;

  async function edit(values: Record<string, string>) {
    const changes = changedFields({ term: t.term, period: t.period, note: t.note }, values);
    if ("term" in changes && !changes.term) throw new FormProblem("El término no puede quedar vacío.");
    if (Object.keys(changes).length === 0) throw new FormProblem("No hay cambios que guardar.");
    const next = await api.patch<SynonymTerm>(`/synonyms/terms/${t.id}`, changes);
    setMode("view");
    done(`Guardado: «${next.term}».`);
  }

  return (
    <li className={t.deleted_at ? "vocab-term is-deleted" : "vocab-term"} aria-label={name}>
      <div className="vocab-line">
        <span className="vocab-pair">{name}</span>
        {t.period && <span className="muted">época: {t.period}</span>}
        <StatusTag status={t.status} deletedBy={t.deleted_by} deletedAt={t.deleted_at} />
      </div>
      {t.note && <p className="vocab-note">{t.note}</p>}
      {mode === "view" && !groupDeleted && (
        <div className="actions">
          {t.deleted_at ? (
            <button
              type="button"
              className="secondary"
              onClick={() =>
                run(async () => {
                  const next = await api.post<SynonymTerm>(`/synonyms/${t.group_id}/terms`, { term: t.term, period: t.period, note: t.note });
                  done(`Recuperado: «${next.term}».`);
                })
              }
            >
              Recuperar
            </button>
          ) : (
            <>
              {t.status === "proposed" && (
                <button
                  type="button"
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      const next = await api.post<SynonymTerm>(`/synonyms/terms/${t.id}/confirm`);
                      done(`Confirmado: «${next.term}».`);
                    })
                  }
                >
                  Confirmar
                </button>
              )}
              <button type="button" className="secondary" onClick={() => setMode("edit")}>
                Editar
              </button>
              <button type="button" className="secondary" onClick={() => setMode("delete")}>
                Borrar
              </button>
            </>
          )}
        </div>
      )}
      {errorNode}
      {mode === "edit" && (
        <VocabForm
          title={`Editar ${name}`}
          fields={[
            { name: "term", label: "Término" },
            { name: "period", label: "Época (opcional)" },
            { name: "note", label: "Nota (opcional)" },
          ]}
          initial={{ term: t.term, period: t.period, note: t.note }}
          submitLabel="Guardar cambios"
          onSubmit={edit}
          onCancel={() => setMode("view")}
        />
      )}
      {mode === "delete" && (
        <ConfirmDelete
          question={`¿Borrar ${name}? La búsqueda en tu biblioteca deja de usarlo; queda en el registro y puedes recuperarlo.`}
          onYes={async () => {
            await api.del(`/synonyms/terms/${t.id}`);
            done(`Borrado: ${name}.`);
          }}
          onCancel={() => setMode("view")}
        />
      )}
    </li>
  );
}
