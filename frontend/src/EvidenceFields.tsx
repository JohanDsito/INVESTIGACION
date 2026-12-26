// Campos de la hoja 09 que elige el investigador (al guardar y al editar) y los textos del
// código teórico elegido, solo para leer: el sistema no sugiere ni comprueba nada (P1/R1).
import { useId } from "react";
import { fieldLabel, statusLabel, subtypesOf } from "./evidenceLogic";
import { documentName } from "./logic";
import type { DocumentSummary, EvidenceFields as Values, FieldName, Lists, TheoryCode } from "./types";

interface Props {
  lists: Lists;
  values: Values;
  onChange: (name: FieldName, value: string) => void;
  mode: "save" | "edit";
  documents: DocumentSummary[] | null;
}

function Select({
  id, label, value, options, onChange, empty, help,
}: {
  id: string;
  label: string;
  value: string;
  options: { value: string; text: string }[];
  onChange: (v: string) => void;
  empty: string | null; // texto de la opción vacía; null = no se puede dejar vacío
  help?: React.ReactNode;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        {empty !== null && <option value="">{empty}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.text}
          </option>
        ))}
      </select>
      {help}
    </div>
  );
}

export function CodePanel({ code }: { code: TheoryCode }) {
  const rows: [string, string | null][] = [
    ["Definición operacional", code.operational_definition],
    ["Evidencia mínima", code.minimum_evidence],
    ["Codificar cuando…", code.code_when],
    ["No codificar cuando…", code.do_not_code_when],
    ["Error / prohibición", code.error_prohibition],
    ["Estatus permitidos", code.allowed_statuses],
  ];
  return (
    <aside className="panel code-panel" aria-label={`Textos del código ${code.code}`}>
      <p className="eyebrow">Libro de códigos (hoja 02)</p>
      <h2>{code.category ? `${code.code} · ${code.category}` : code.code}</h2>
      <dl className="fields">
        {rows
          .filter(([, text]) => text)
          .map(([label, text]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{text}</dd>
            </div>
          ))}
      </dl>
      <p className="help">Solo para leer: el sistema no sugiere ni comprueba el código. La decisión es tuya.</p>
    </aside>
  );
}

export function EvidenceFieldsForm({ lists, values, onChange, mode, documents }: Props) {
  const base = useId();
  const id = (name: FieldName) => `${base}-${name}`;
  const label = (name: FieldName) => fieldLabel(name, lists);
  const plain = (items: string[]) => items.map((v) => ({ value: v, text: v }));
  const subtypes = values.evidence_status ? subtypesOf(values.evidence_status, lists) : [];
  const code = lists.theory_codes.find((c) => c.code === values.theory_code) ?? null;
  const set = (name: FieldName) => (v: string) => onChange(name, v);
  const listId = `${base}-docs`;

  return (
    <div className="evidence-form">
      <div className="form-grid">
        <div className="field">
          <label htmlFor={id("registered_on")}>{label("registered_on")}</label>
          <input
            id={id("registered_on")}
            type="date"
            value={values.registered_on}
            required={mode === "edit"}
            onChange={(e) => onChange("registered_on", e.target.value)}
          />
          {mode === "save" && <p className="help">Opcional: si la dejas vacía, la de hoy en Colombia.</p>}
        </div>

        <Select
          id={id("evidence_status")}
          label={label("evidence_status")}
          value={values.evidence_status}
          options={lists.evidence_status.map((c) => ({ value: c, text: statusLabel(c, lists) }))}
          onChange={set("evidence_status")}
          empty="Sin elegir"
          help={
            subtypes.length > 0 && (
              <p className="help">
                Subtipos de {values.evidence_status} en el manual:{" "}
                {subtypes.map((s) => `${s.code} · ${s.label}`).join("; ")}. La matriz guarda solo{" "}
                {values.evidence_status}: anota el subtipo en Observaciones si lo necesitas.
              </p>
            )
          }
        />

        <Select
          id={id("primary_source_consulted")}
          label={label("primary_source_consulted")}
          value={values.primary_source_consulted}
          options={plain(lists.primary_source_consulted)}
          onChange={set("primary_source_consulted")}
          empty="Sin elegir"
        />

        <div className="field field-wide">
          <label htmlFor={id("claim")}>{label("claim")}</label>
          <textarea id={id("claim")} rows={3} value={values.claim} onChange={(e) => onChange("claim", e.target.value)} />
        </div>

        <Select
          id={id("theory_code")}
          label={label("theory_code")}
          value={values.theory_code}
          options={lists.theory_codes.map((c) => ({ value: c.code, text: c.category ? `${c.code} · ${c.category}` : c.code }))}
          onChange={set("theory_code")}
          empty="Sin código"
        />

        <Select
          id={id("hypothesis")}
          label={label("hypothesis")}
          value={values.hypothesis}
          options={lists.hypotheses.map((h) => ({ value: h.code, text: h.label ? `${h.code} · ${h.label}` : h.code }))}
          onChange={set("hypothesis")}
          empty="Sin hipótesis"
        />

        <div className="field">
          <label htmlFor={id("contrast_doc_id")}>{label("contrast_doc_id")}</label>
          <input
            id={id("contrast_doc_id")}
            type="text"
            value={values.contrast_doc_id}
            list={listId}
            autoComplete="off"
            spellCheck={false}
            placeholder="DOC-NNN"
            onChange={(e) => onChange("contrast_doc_id", e.target.value)}
          />
          <datalist id={listId}>
            {(documents ?? []).map((d) => (
              <option key={d.doc_id} value={d.doc_id}>
                {documentName(d)}
              </option>
            ))}
          </datalist>
          <p className="help">Puede ser un documento de la matriz que no está cargado aquí.</p>
        </div>

        <Select
          id={id("verification_status")}
          label={label("verification_status")}
          value={values.verification_status}
          options={plain(lists.verification_status)}
          onChange={set("verification_status")}
          empty={mode === "save" ? "Sin elegir (queda «Pendiente»)" : null}
        />

        <Select
          id={id("support_strength")}
          label={label("support_strength")}
          value={values.support_strength}
          options={plain(lists.support_strength)}
          onChange={set("support_strength")}
          empty="Sin elegir"
        />

        <Select
          id={id("epistemic_risk")}
          label={label("epistemic_risk")}
          value={values.epistemic_risk}
          options={plain(lists.epistemic_risks)}
          onChange={set("epistemic_risk")}
          empty="Sin elegir"
        />

        <div className="field field-wide">
          {mode === "save" ? (
            <>
              <span className="field-name">{label("locator")}</span>
              <p className="help">Vacío por ahora: se llena solo al guardar, con el archivo y la página del PDF. Después puedes editarlo.</p>
            </>
          ) : (
            <>
              <label htmlFor={id("locator")}>{label("locator")}</label>
              <input id={id("locator")} type="text" value={values.locator} onChange={(e) => onChange("locator", e.target.value)} />
            </>
          )}
        </div>

        <div className="field field-wide">
          <label htmlFor={id("notes")}>{label("notes")}</label>
          <textarea id={id("notes")} rows={3} value={values.notes} onChange={(e) => onChange("notes", e.target.value)} />
        </div>
      </div>
      {code && <CodePanel code={code} />}
    </div>
  );
}
