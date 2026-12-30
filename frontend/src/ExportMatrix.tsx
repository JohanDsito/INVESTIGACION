// Exportar a mi matriz (Paso 5, CLAUDE.md §23): un .xlsx aparte con las filas para pegar en las
// hojas 01 y 09 de la matriz. Descargar no marca nada: solo «Ya las pegué en mi matriz» marca como
// exportado lo que iba en el archivo (y no cambió desde entonces).
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Api, Download } from "./api";
import { bogotaTime } from "./evidenceLogic";
import { plural } from "./logic";
import { errorText } from "./parts";
import type { Evidence, ExportAckResult, ExportConfirmResult, ExportSnapshot, ExportSummary } from "./types";

export type SaveFile = (file: Download) => void;

/** Descarga en el navegador el archivo que devolvió la API. */
export function saveDownload({ blob, filename }: Download): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

interface Props {
  api: Api;
  onBack: () => void;
  saveFile?: SaveFile;
}

const SNIPPET = 140;

function snippet(text: string): string {
  return text.length > SNIPPET ? `${text.slice(0, SNIPPET).trimEnd()}…` : text;
}

function snapshotSize(s: ExportSnapshot): number {
  return s.evidences.length + s.documents.length;
}

function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="warnings">
      {items.map((w) => (
        <li key={w} className="note">
          {w}
        </li>
      ))}
    </ul>
  );
}

function Group({ title, help, children }: { title: string; help: string; children: ReactNode }) {
  return (
    <section className="export-group">
      <h3>{title}</h3>
      <p className="muted">{help}</p>
      <ul className="export-list">{children}</ul>
    </section>
  );
}

function EvidenceItem({ e, changed }: { e: Evidence; changed?: boolean }) {
  return (
    <li>
      <span className="export-line">
        <strong>{e.evid_id}</strong> · {e.doc_id} · {e.page_locator ?? "sin página"}
        {changed && e.exported_at && <> · exportada el {bogotaTime(e.exported_at)}</>}
      </span>
      <span className="muted">{snippet(e.quote)}</span>
    </li>
  );
}

/** Pasos cortos; los completos van en la pestaña «Cómo pegar» del archivo. */
function HowTo() {
  return (
    <details className="export-howto">
      <summary>Cómo pegar en tu matriz</summary>
      <ol>
        <li>Haz antes una copia de seguridad de tu matriz.</li>
        <li>
          Pega <strong>primero la hoja 01</strong>: copia las filas de «Para la hoja 01» y, en la primera fila vacía de tu
          hoja 01, usa Pegado especial (Ctrl+Alt+V) → «Valores» con «Saltar blancos».
        </li>
        <li>
          En esas filas nuevas de la hoja 01, arrastra la fórmula de «Avance (%)» (columna AP) desde la fila de arriba.
        </li>
        <li>
          Evidencias nuevas: igual, en la primera fila vacía de la hoja 09. La columna C («Documento») va vacía a
          propósito: la llena la fórmula de tu matriz.
        </li>
        <li>
          Evidencias que cambiaron: busca su EVID_ID en la hoja 09 con Ctrl+B y pega encima de esa fila. «Saltar blancos»
          no borra un campo que vaciaste: bórralo a mano.
        </li>
        <li>Al terminar, vuelve aquí y pulsa «Ya las pegué en mi matriz».</li>
      </ol>
    </details>
  );
}

export function ExportMatrix({ api, onBack, saveFile = saveDownload }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const confirmNo = useRef<HTMLButtonElement>(null);
  const resultRef = useRef<HTMLDivElement>(null);
  const [version, setVersion] = useState(0);
  const [summary, setSummary] = useState<ExportSummary | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Lo que iba en el archivo descargado: es lo único que «Ya las pegué» puede marcar.
  const [downloaded, setDownloaded] = useState<{ filename: string; snapshot: ExportSnapshot } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState<{ text: string; warnings: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  useEffect(() => {
    let active = true;
    setLoadError(null);
    api
      .get<ExportSummary>("/export/matrix")
      .then((s) => active && setSummary(s))
      .catch((e) => active && setLoadError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, version]);

  useEffect(() => {
    if (asking) confirmNo.current?.focus();
  }, [asking]);

  useEffect(() => {
    if (result) resultRef.current?.focus();
  }, [result]);

  async function run(action: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setActionError(null);
    try {
      await action();
    } catch (e) {
      setActionError(errorText(e));
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function reload() {
    setDownloaded(null);
    setAsking(false);
    setVersion((v) => v + 1);
  }

  function download() {
    if (!summary) return;
    const snapshot = summary.snapshot;
    void run(async () => {
      setResult(null);
      const file = await api.download("/export/matrix/file", snapshot);
      saveFile(file);
      setDownloaded({ filename: file.filename, snapshot });
    });
  }

  function confirm() {
    if (!downloaded) return;
    void run(async () => {
      const r = await api.post<ExportConfirmResult>("/export/matrix/confirm", downloaded.snapshot);
      const parts = [];
      if (r.documents.length) parts.push(plural(r.documents.length, "ficha", "fichas"));
      if (r.evidences.length) parts.push(plural(r.evidences.length, "evidencia", "evidencias"));
      const one = r.documents.length + r.evidences.length === 1;
      const text = parts.length
        ? `Listo: ${parts.join(" y ")} ${one ? "quedó marcada como exportada" : "quedaron marcadas como exportadas"}.`
        : "No se marcó nada.";
      setResult({ text, warnings: r.warnings });
      reload();
    });
  }

  function acknowledge() {
    if (!summary) return;
    const items = summary.discarded.map((d) => ({ evid_id: d.evid_id, discarded_at: d.discarded_at }));
    void run(async () => {
      const r = await api.post<ExportAckResult>("/export/matrix/discards/ack", { items });
      setResult({
        text: r.acknowledged.length
          ? `Anotado: actualizaste en tu matriz ${plural(r.acknowledged.length, "evidencia descartada", "evidencias descartadas")}.`
          : "No se anotó nada.",
        warnings: r.warnings,
      });
      setVersion((v) => v + 1);
    });
  }

  const pendingFile = summary ? snapshotSize(summary.snapshot) : 0;
  const nothing = summary !== null && pendingFile === 0 && summary.discarded.length === 0;

  return (
    <section className="export-matrix" aria-labelledby="export-title">
      <button type="button" className="secondary" onClick={onBack}>
        Volver a mis evidencias
      </button>
      <h2 id="export-title" ref={heading} tabIndex={-1}>
        Exportar a mi matriz
      </h2>
      <p className="muted">
        Genera un archivo de Excel aparte con las filas para pegar en tu matriz. Tu matriz no cambia hasta que pegas las
        filas, y aquí nada queda marcado como exportado hasta que pulses «Ya las pegué en mi matriz».
      </p>

      {result && (
        <div className="done" role="status" tabIndex={-1} ref={resultRef}>
          <p>{result.text}</p>
          <Warnings items={result.warnings} />
        </div>
      )}

      {loadError ? (
        <p className="alert" role="alert">
          {loadError}
        </p>
      ) : summary === null ? (
        <p className="muted">Revisando qué falta pasar a tu matriz…</p>
      ) : (
        <>
          <Warnings items={summary.warnings} />
          {nothing && <p className="muted">No hay nada pendiente: tu matriz está al día con el sistema.</p>}

          {summary.documents.length > 0 && (
            <Group
              title={`Fichas nuevas para la hoja 01 (${summary.documents.length})`}
              help="Documentos que el sistema numeró y que todavía no están en tu hoja 01. Pégalas primero."
            >
              {summary.documents.map((d) => (
                <li key={d.doc_id}>
                  <span className="export-line">
                    <strong>{d.doc_id}</strong> · {d.title?.trim() || <em>sin título ({d.source_file})</em>}
                  </span>
                  {(d.authors || d.year_period) && (
                    <span className="muted">{[d.authors, d.year_period].filter(Boolean).join(" · ")}</span>
                  )}
                </li>
              ))}
            </Group>
          )}

          {summary.new.length > 0 && (
            <Group
              title={`Evidencias nuevas para la hoja 09 (${summary.new.length})`}
              help="Van al final de tu hoja 09."
            >
              {summary.new.map((e) => (
                <EvidenceItem key={e.evid_id} e={e} />
              ))}
            </Group>
          )}

          {summary.changed.length > 0 && (
            <Group
              title={`Evidencias que cambiaron después de exportarse (${summary.changed.length})`}
              help="Ya están en tu matriz: búscalas en la hoja 09 con Ctrl+B y pega encima de su fila."
            >
              {summary.changed.map((e) => (
                <EvidenceItem key={e.evid_id} e={e} changed />
              ))}
            </Group>
          )}

          {summary.discarded.length > 0 && (
            <section className="export-group">
              <h3>{`Descartadas después de exportarse (${summary.discarded.length})`}</h3>
              <p className="muted">
                Están en tu matriz pero las descartaste aquí. Búscalas en la hoja 09 con Ctrl+B y decide qué hacer con su
                fila (anotarlo en «Observaciones» o borrarla). El aviso sigue hasta que pulses «Ya actualicé mi matriz».
              </p>
              <ul className="export-list">
                {summary.discarded.map((d) => (
                  <li key={d.evid_id}>
                    <span className="export-line">
                      <strong>{d.evid_id}</strong> · {d.doc_id} · descartada el {bogotaTime(d.discarded_at)}
                    </span>
                    {d.discard_reason && <span className="muted">Motivo: {d.discard_reason}</span>}
                  </li>
                ))}
              </ul>
              <div className="actions">
                <button type="button" className="secondary" onClick={acknowledge} aria-disabled={busy || undefined}>
                  Ya actualicé mi matriz
                </button>
              </div>
            </section>
          )}

          {pendingFile > 0 && (
            <div className="panel export-steps">
              <HowTo />
              <div className="export-step">
                <p className="step-label">1. Descarga el archivo y pega sus filas en tu matriz.</p>
                <button type="button" onClick={download} aria-disabled={busy || undefined}>
                  Descargar el archivo para Excel
                </button>
                {downloaded && (
                  <p className="note" role="status">
                    Se descargó «{downloaded.filename}». Ábrelo y sigue su pestaña «Cómo pegar».
                  </p>
                )}
              </div>
              <div className="export-step">
                <p className="step-label">2. Cuando las hayas pegado, márcalas como exportadas.</p>
                {!downloaded ? (
                  <p className="muted">Primero descarga el archivo.</p>
                ) : asking ? (
                  <div className="confirm-export">
                    <p>
                      ¿Ya pegaste en tu matriz las {plural(snapshotSize(downloaded.snapshot), "fila", "filas")} del archivo?
                      Quedarán marcadas como exportadas.
                    </p>
                    <div className="actions">
                      <button type="button" onClick={confirm} aria-disabled={busy || undefined}>
                        Sí, ya las pegué
                      </button>
                      <button ref={confirmNo} type="button" className="secondary" onClick={() => setAsking(false)}>
                        Todavía no
                      </button>
                    </div>
                  </div>
                ) : (
                  <button type="button" onClick={() => setAsking(true)}>
                    Ya las pegué en mi matriz
                  </button>
                )}
              </div>
            </div>
          )}

          {actionError && (
            <div className="alert" role="alert">
              <p>{actionError}</p>
              <button type="button" className="secondary" onClick={reload}>
                Actualizar la lista
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
