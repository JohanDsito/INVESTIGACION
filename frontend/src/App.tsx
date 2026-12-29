import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createApi, type Api } from "./api";
import { Library } from "./Library";
import { Login } from "./Login";
import { Evidences } from "./Evidences";
import { errorText } from "./parts";
import { SaveEvidence } from "./SaveEvidence";
import { Search } from "./Search";
import { Sources } from "./Sources";
import { Verify } from "./Verify";
import { Vocabulary } from "./Vocabulary";
import { clearSession, loadSession, saveSession, userName, type Session, type User } from "./session";
import type { DocumentsResponse, DocumentSummary, EvidenceSource, Lists } from "./types";

interface Props {
  fetchImpl?: typeof fetch;
  storage?: Storage;
}

interface LoginResponse {
  token: string;
  user: User;
}

const SECTIONS = [
  { id: "biblioteca", label: "Mi biblioteca" },
  { id: "buscar", label: "Buscar" },
  { id: "verificar", label: "Verificar cita" },
  { id: "evidencias", label: "Mis evidencias" },
  { id: "fuentes", label: "Buscar fuentes" },
  { id: "vocabulario", label: "Vocabulario" },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

export function App({ fetchImpl, storage = window.sessionStorage }: Props) {
  const [session, setSession] = useState<Session | null>(() => loadSession(storage));
  const [checking, setChecking] = useState(() => session !== null);
  const [notice, setNotice] = useState<string | null>(null);
  const [waking, setWaking] = useState(false);
  const [section, setSection] = useState<SectionId>("biblioteca");
  const [documents, setDocuments] = useState<DocumentSummary[] | null>(null);
  const [documentsError, setDocumentsError] = useState<string | null>(null);
  const tokenRef = useRef<string | null>(session?.token ?? null);
  // Guardar evidencia: pantalla aparte que tapa las secciones; al volver, todo sigue como estaba.
  const [saving, setSaving] = useState<EvidenceSource | null>(null);
  const opener = useRef<HTMLElement | null>(null); // el botón que abrió «Guardar evidencia»
  const [visited, setVisited] = useState<Set<SectionId>>(() => new Set(["biblioteca"]));
  const [focusEvidence, setFocusEvidence] = useState<string | null>(null);
  const [evidencesKey, setEvidencesKey] = useState(0);
  // «Vocabulario» se pide de nuevo cada vez que se abre: desde «Buscar fuentes» también se agregan pares.
  const [vocabularyKey, setVocabularyKey] = useState(0);
  // Listas de la matriz (hoja 12, códigos, estatutos): se piden la primera vez que hacen falta.
  const [needLists, setNeedLists] = useState(false);
  const [lists, setLists] = useState<Lists | null>(null);
  const [listsError, setListsError] = useState<string | null>(null);

  const endSession = useCallback(
    (message: string | null) => {
      clearSession(storage);
      tokenRef.current = null;
      setSession(null);
      setChecking(false);
      setNotice(message);
    },
    [storage],
  );

  const api: Api = useMemo(
    () =>
      createApi({
        fetch: fetchImpl ?? window.fetch.bind(window),
        getToken: () => tokenRef.current,
        onUnauthorized: (message) => endSession(message),
        onWaking: setWaking,
      }),
    [fetchImpl, endSession],
  );

  // Una sesión guardada se comprueba al abrir: puede haber vencido.
  useEffect(() => {
    if (!checking) return;
    let active = true;
    api
      .get<{ user: User }>("/auth/me")
      .then((me) => {
        if (!active || !tokenRef.current) return;
        const next = { token: tokenRef.current, user: me.user };
        saveSession(storage, next);
        setSession(next);
      })
      .catch(() => {
        // 401: endSession ya volvió al inicio de sesión. Otro error: se sigue con la sesión
        // guardada; la siguiente llamada dirá si hay un problema.
      })
      .finally(() => active && setChecking(false));
    return () => {
      active = false;
    };
  }, [api, checking, storage]);

  // La lista de documentos se pide una vez al entrar; la usan la biblioteca y el filtro del buscador.
  const ready = session !== null && !checking;
  useEffect(() => {
    if (!ready) {
      setDocuments(null);
      setDocumentsError(null);
      return;
    }
    let active = true;
    api
      .get<DocumentsResponse>("/documents")
      .then((r) => active && setDocuments(r.documents))
      .catch((e) => active && setDocumentsError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, ready]);

  useEffect(() => {
    if (!ready) {
      setLists(null);
      setListsError(null);
      setNeedLists(false);
      setSaving(null);
      return;
    }
    if (!needLists) return;
    let active = true;
    setListsError(null);
    api
      .get<Lists>("/lists")
      .then((r) => active && setLists(r))
      .catch((e) => active && setListsError(errorText(e)));
    return () => {
      active = false;
    };
  }, [api, ready, needLists]);

  function show(id: SectionId) {
    setSaving(null);
    setSection(id);
    setVisited((v) => (v.has(id) ? v : new Set(v).add(id)));
    if (id === "evidencias") setNeedLists(true);
    if (id === "vocabulario") setVocabularyKey((k) => k + 1);
  }

  function startSaving(source: EvidenceSource) {
    setNeedLists(true);
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSaving(source);
  }

  function backFromSaving() {
    setSaving(null);
    // Tras mostrar de nuevo los resultados, el foco vuelve al botón que abrió la pantalla.
    const target = opener.current;
    requestAnimationFrame(() => target?.focus());
  }

  function openEvidence(evidId: string) {
    setFocusEvidence(evidId);
    setEvidencesKey((k) => k + 1);
    show("evidencias");
  }

  async function login(username: string, password: string) {
    const result = await api.post<LoginResponse>("/auth/login", { username, password });
    const next = { token: result.token, user: result.user };
    saveSession(storage, next);
    tokenRef.current = next.token;
    setNotice(null);
    setSession(next);
  }

  async function logout() {
    try {
      await api.post("/auth/logout");
    } catch {
      // aunque falle la red, la sesión se borra en este navegador
    }
    endSession(null);
  }

  return (
    <>
      {waking && (
        <div className="waking" role="status">
          Despertando el servidor… La primera vez del día puede tardar hasta un minuto.
        </div>
      )}
      {session === null ? (
        <Login onLogin={login} notice={notice} />
      ) : checking ? (
        <main className="center">
          <p className="muted">Comprobando la sesión…</p>
        </main>
      ) : (
        <div className="shell">
          <header className="topbar">
            <span className="brand">Sistema de apoyo a la investigación</span>
            <span className="user">
              <span>{userName(session.user)}</span>
              <button type="button" className="secondary" onClick={logout}>
                Cerrar sesión
              </button>
            </span>
          </header>
          <nav className="tabs" aria-label="Secciones">
            {SECTIONS.map((s) => (
              <button
                key={s.id}
                type="button"
                className={s.id === section && !saving ? "tab active" : "tab"}
                aria-current={s.id === section && !saving ? "page" : undefined}
                onClick={() => show(s.id)}
              >
                {s.label}
              </button>
            ))}
          </nav>
          <main className="content">
            {/* Las pantallas quedan montadas y se ocultan: al volver a Buscar siguen los resultados. */}
            {saving && (
              <SaveEvidence
                api={api}
                lists={lists}
                listsError={listsError}
                documents={documents}
                source={saving}
                onBack={backFromSaving}
                onOpenEvidence={openEvidence}
              />
            )}
            <div hidden={saving !== null || section !== "biblioteca"}>
              <h1>Mi biblioteca</h1>
              <Library
                api={api}
                documents={documents}
                documentsError={documentsError}
                onDocumentChanged={(changed) =>
                  setDocuments((docs) => docs?.map((d) => (d.doc_id === changed.doc_id ? { ...d, ...changed } : d)) ?? docs)
                }
              />
            </div>
            <div hidden={saving !== null || section !== "buscar"}>
              <Search api={api} documents={documents} onSaveEvidence={startSaving} />
            </div>
            <div hidden={saving !== null || section !== "verificar"}>
              <Verify api={api} documents={documents} onSaveEvidence={startSaving} />
            </div>
            {visited.has("fuentes") && (
              <div hidden={saving !== null || section !== "fuentes"}>
                <Sources api={api} />
              </div>
            )}
            {visited.has("vocabulario") && (
              <div hidden={saving !== null || section !== "vocabulario"}>
                <Vocabulary api={api} reloadKey={vocabularyKey} />
              </div>
            )}
            {visited.has("evidencias") && (
              <div hidden={saving !== null || section !== "evidencias"}>
                <Evidences api={api} lists={lists} documents={documents} focus={focusEvidence} reloadKey={evidencesKey} />
              </div>
            )}
          </main>
        </div>
      )}
    </>
  );
}
