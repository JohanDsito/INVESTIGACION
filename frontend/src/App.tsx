import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createApi, type Api } from "./api";
import { Login } from "./Login";
import { clearSession, loadSession, saveSession, userName, type Session, type User } from "./session";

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
            <h1>{SECTIONS.find((s) => s.id === section)!.label}</h1>
            <p className="muted">Esta sección está en construcción.</p>
          </main>
        </div>
      )}
    </>
  );
}
