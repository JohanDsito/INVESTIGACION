// Ayudas para las pruebas de las pantallas: un fetch falso por método y ruta (sin la consulta).
import { vi } from "vitest";
import { createApi, type Api } from "./api";

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export type Handler = (url: URL, init: RequestInit) => Response | Promise<Response>;

export interface Call {
  method: string;
  url: URL;
}

export function fakeApi(routes: Record<string, Handler>): { api: Api; calls: Call[] } {
  const calls: Call[] = [];
  const fetchImpl = vi.fn(async (path: string, init: RequestInit) => {
    const url = new URL(path, "http://localhost");
    const method = init.method ?? "GET";
    calls.push({ method, url });
    const handler = routes[`${method} ${url.pathname}`];
    if (!handler) return json(404, { error: "No existe esa dirección." });
    return handler(url, init);
  });
  const api = createApi({
    fetch: fetchImpl as unknown as typeof fetch,
    getToken: () => "t1",
    onUnauthorized: () => {},
    onWaking: () => {},
  });
  return { api, calls };
}
