import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createApi, type Api } from "./api";
import { Library } from "./Library";
import { Login } from "./Login";
import { errorText } from "./parts";
import { Search } from "./Search";
import { Verify } from "./Verify";
import { clearSession, loadSession, saveSession, userName, type Session, type User } from "./session";
import type { DocumentsResponse, DocumentSummary } from "./types";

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
                className={s.id === section ? "tab active" : "tab"}
                aria-current={s.id === section ? "page" : undefined}
                onClick={() => setSection(s.id)}
              >
                {s.label}
              </button>
            ))}
          </nav>
          <main className="content">
            {/* Las pantallas quedan montadas y se ocultan: al volver a Buscar siguen los resultados. */}
            <div hidden={section !== "biblioteca"}>
              <h1>Mi biblioteca</h1>
              <Library api={api} documents={documents} documentsError={documentsError} />
            </div>
            <div hidden={section !== "buscar"}>
              <Search api={api} documents={documents} />
            </div>
            <div hidden={section !== "verificar"}>
              <Verify api={api} documents={documents} />
            </div>
            {section === "evidencias" && (
              <>
                <h1>{SECTIONS.find((s) => s.id === section)!.label}</h1>
                <p className="muted">Esta sección está en construcción.</p>
              </>
            )}
          </main>
        </div>
      )}
    </>
  );
}
