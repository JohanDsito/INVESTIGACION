// Sesión del navegador: el token y el usuario, en sessionStorage.
//
// sessionStorage sobrevive a recargar la página, pero se borra al cerrar la pestaña, y no se
// envía solo con cada petición (no es una cookie). El token nunca va en la URL.

export const SESSION_KEY = "investigacion.sesion";

export interface User {
  username: string;
  display_name: string | null;
}

export interface Session {
  token: string;
  user: User;
}

export function loadSession(storage: Storage): Session | null {
  const raw = storage.getItem(SESSION_KEY);
  if (raw === null) return null;
  try {
    const data = JSON.parse(raw);
    if (data && typeof data.token === "string" && data.token && data.user && typeof data.user.username === "string") {
      return { token: data.token, user: { username: data.user.username, display_name: data.user.display_name ?? null } };
    }
  } catch {
    // dañada: se descarta
  }
  storage.removeItem(SESSION_KEY);
  return null;
}

export function saveSession(storage: Storage, session: Session): void {
  storage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function clearSession(storage: Storage): void {
  storage.removeItem(SESSION_KEY);
}

export function userName(user: User): string {
  return user.display_name || user.username;
}
