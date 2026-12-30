// Cliente de la API (mismo origen: la API sirve esta interfaz).
//
// - Envía el token de la sesión en `Authorization: Bearer …`.
// - Un 401 con sesión significa que la sesión venció: se avisa (`onUnauthorized`) para volver al
//   inicio de sesión. Un 401 sin sesión (contraseña incorrecta) es un error normal.
// - Render apaga el servidor tras 15 min sin uso y tarda ~1 min en despertar. Si una respuesta
//   tarda más de `WAKE_NOTICE_MS`, se avisa (`onWaking`). Las lecturas (GET) se reintentan si la
//   red falla o la pasarela responde 502/504, hasta `WAKE_DEADLINE_MS`; las escrituras no, para
//   no guardar dos veces.

export const WAKE_NOTICE_MS = 3_000;
export const WAKE_DEADLINE_MS = 90_000;
export const RETRY_DELAY_MS = 3_000;
export const NETWORK_MESSAGE =
  "No se pudo conectar con el servidor. Revisa tu conexión a internet e inténtalo de nuevo.";

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, message: string, body: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

/** Un archivo que devolvió la API (p. ej. el .xlsx para la matriz). */
export interface Download {
  blob: Blob;
  filename: string;
}

/** Nombre de `Content-Disposition: attachment; filename="…"`, o el de reserva. */
export function attachmentName(header: string | null, fallback: string): string {
  const match = header?.match(/filename="([^"]+)"/);
  return match ? match[1] : fallback;
}

export interface ApiDeps {
  fetch: typeof fetch;
  getToken: () => string | null;
  onUnauthorized: (message: string) => void;
  onWaking: (waking: boolean) => void;
}

type Method = "GET" | "POST" | "PATCH" | "DELETE";

const RETRY_STATUS = new Set([502, 504]);

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function readBody(response: Response): Promise<unknown> {
  if (response.status === 204) return null;
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "error" in body && typeof body.error === "string") {
    return body.error;
  }
  return `El servidor respondió con un error (${status}). Inténtalo de nuevo en un momento.`;
}

export function createApi(deps: ApiDeps) {
  async function request<T>(method: Method, path: string, body?: unknown, binary = false): Promise<T> {
    const token = deps.getToken();
    const headers = new Headers({ Accept: binary ? "*/*" : "application/json" });
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const init: RequestInit = { method, headers, cache: "no-store", credentials: "omit" };
    if (body !== undefined) {
      headers.set("Content-Type", "application/json");
      init.body = JSON.stringify(body);
    }

    const started = Date.now();
    let waking = false;
    const timer = setTimeout(() => {
      waking = true;
      deps.onWaking(true);
    }, WAKE_NOTICE_MS);

    try {
      for (;;) {
        let response: Response | null = null;
        try {
          response = await deps.fetch(path, init);
        } catch {
          response = null; // la red falló (o el servidor aún no responde)
        }
        const canRetry = method === "GET" && Date.now() - started + RETRY_DELAY_MS <= WAKE_DEADLINE_MS;
        if ((response === null || RETRY_STATUS.has(response.status)) && canRetry) {
          await sleep(RETRY_DELAY_MS);
          continue;
        }
        if (response === null) throw new ApiError(0, NETWORK_MESSAGE);
        if (response.ok && binary) {
          const download: Download = {
            blob: await response.blob(),
            filename: attachmentName(response.headers.get("Content-Disposition"), "archivo"),
          };
          return download as T;
        }
        const data = await readBody(response);
        if (response.ok) return data as T;
        const message = errorMessage(response.status, data);
        if (response.status === 401 && token) deps.onUnauthorized(message);
        throw new ApiError(response.status, message, data);
      }
    } finally {
      clearTimeout(timer);
      if (waking) deps.onWaking(false);
    }
  }

  return {
    get: <T = unknown>(path: string) => request<T>("GET", path),
    post: <T = unknown>(path: string, body?: unknown) => request<T>("POST", path, body),
    patch: <T = unknown>(path: string, body?: unknown) => request<T>("PATCH", path, body),
    del: <T = unknown>(path: string) => request<T>("DELETE", path),
    /** POST que devuelve un archivo (sin reintentos, como toda escritura). */
    download: (path: string, body?: unknown) => request<Download>("POST", path, body, true),
  };
}

export type Api = ReturnType<typeof createApi>;
