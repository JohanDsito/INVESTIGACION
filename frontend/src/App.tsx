import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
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

/** Las pestañas van en dos grupos: lo que se hace con los documentos propios y lo que se busca fuera. */
const GROUPS: { label: string; ids: SectionId[] }[] = [
  { label: "En mi biblioteca", ids: ["biblioteca", "buscar", "verificar", "evidencias"] },
  { label: "En internet", ids: ["fuentes", "vocabulario"] },
];

function sectionLabel(id: SectionId): string {
  return SECTIONS.find((s) => s.id === id)!.label;
}

/** Icono del botón «Menú»: tres líneas. */
function MenuIcon() {
  return (
    <svg className="menu-icon" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" focusable="false">
      <path d="M2 4.5h14M2 9h14M2 13.5h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" fill="none" />
    </svg>
  );
}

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
  // Pantalla estrecha: las secciones van en un menú que se abre con «Menú».
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const menuPanel = useRef<HTMLElement>(null);
  // Cada sección recuerda dónde estaba la página: al volver a «Buscar», los resultados siguen donde se dejaron.
  const scrollBySection = useRef<Partial<Record<SectionId, number>>>({});
  const [lists, setLists] = useState<Lists | null>(null);
  const [listsError, setListsError] = useState<string | null>(null);

  const endSession = useCallback(
    (message: string | null) => {
      clearSession(storage);
      tokenRef.current = null;
      setSession(null);
      setChecking(false);
      setMenuOpen(false);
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
    if (id !== section) scrollBySection.current[section] = window.scrollY;
    setSaving(null);
    setSection(id);
    setVisited((v) => (v.has(id) ? v : new Set(v).add(id)));
    if (id === "evidencias") setNeedLists(true);
    if (id === "vocabulario") setVocabularyKey((k) => k + 1);
  }

  // Al cambiar de sección, la página vuelve a donde estaba esa sección (arriba la primera vez).
  useLayoutEffect(() => {
    const target = scrollBySection.current[section] ?? 0;
    if (window.scrollY !== target) window.scrollTo(0, target);
  }, [section]);

  // El menú se cierra con Escape (el foco vuelve a «Menú») y al tocar fuera de él.
  useEffect(() => {
    if (!menuOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setMenuOpen(false);
      menuButton.current?.focus();
    }
    function onPointer(event: PointerEvent) {
      const target = event.target as Node;
      if (menuPanel.current?.contains(target) || menuButton.current?.contains(target)) return;
      setMenuOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [menuOpen]);

  function showFromMenu(id: SectionId) {
    show(id);
    setMenuOpen(false);
    menuButton.current?.focus(); // el botón elegido desaparece con el menú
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
            {GROUPS.map((group, i) => (
              <div key={group.label} className="tab-group" role="group" aria-labelledby={`tab-group-${i}`}>
                <span className="tab-group-label" id={`tab-group-${i}`}>
                  {group.label}
                </span>
                {group.ids.map((id) => (
                  <button
                    key={id}
                    type="button"
                    className={id === section && !saving ? "tab active" : "tab"}
                    aria-current={id === section && !saving ? "page" : undefined}
                    onClick={() => show(id)}
                  >
                    {sectionLabel(id)}
                  </button>
                ))}
              </div>
            ))}
          </nav>
          <div className="mobile-bar">
            <span className="mobile-title" aria-hidden="true">
              {saving ? "Guardar evidencia" : sectionLabel(section)}
            </span>
            <button
              ref={menuButton}
              type="button"
              className="secondary menu-button"
              aria-expanded={menuOpen}
              aria-controls="menu-panel"
              onClick={() => setMenuOpen((open) => !open)}
            >
              <MenuIcon />
              Menú
            </button>
            {menuOpen && (
              <nav ref={menuPanel} id="menu-panel" className="menu-panel" aria-label="Menú de secciones">
                {GROUPS.map((group, i) => (
                  <div key={group.label} className="menu-group" role="group" aria-labelledby={`menu-group-${i}`}>
                    <span className="tab-group-label" id={`menu-group-${i}`}>
                      {group.label}
                    </span>
                    {group.ids.map((id) => (
                      <button
                        key={id}
                        type="button"
                        className={id === section && !saving ? "menu-item active" : "menu-item"}
                        aria-current={id === section && !saving ? "page" : undefined}
                        onClick={() => showFromMenu(id)}
                      >
                        {sectionLabel(id)}
                      </button>
                    ))}
                  </div>
                ))}
                <div className="menu-user">
                  <span>{userName(session.user)}</span>
                  <button type="button" className="secondary" onClick={logout}>
                    Cerrar sesión
                  </button>
                </div>
              </nav>
            )}
          </div>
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
