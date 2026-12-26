import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, createApi, NETWORK_MESSAGE, WAKE_NOTICE_MS } from "./api";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function setup(responses: Array<Response | Error>, token: string | null = "tok") {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const next = responses.shift();
    if (!next) throw new Error("sin más respuestas");
    if (next instanceof Error) throw next;
    return next;
  });
  const onUnauthorized = vi.fn();
  const onWaking = vi.fn();
  const api = createApi({
    fetch: fetchMock as unknown as typeof fetch,
    getToken: () => token,
    onUnauthorized,
    onWaking,
  });
  return { api, calls, fetchMock, onUnauthorized, onWaking };
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (err) {
    return err as ApiError;
  }
  throw new Error("se esperaba un error");
}

describe("cliente de la API", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("envía el token y devuelve el JSON", async () => {
    const { api, calls } = setup([json(200, { ok: 1 })]);
    await expect(api.get("/documents")).resolves.toEqual({ ok: 1 });
    const headers = new Headers(calls[0].init.headers);
    expect(headers.get("Authorization")).toBe("Bearer tok");
    expect(calls[0].init.method).toBe("GET");
  });

  it("sin token no envía Authorization", async () => {
    const { api, calls } = setup([json(200, {})], null);
    await api.get("/health");
    expect(new Headers(calls[0].init.headers).has("Authorization")).toBe(false);
  });

  it("envía el cuerpo como JSON", async () => {
    const { api, calls } = setup([json(201, { id: 1 })]);
    await api.post("/evidences", { a: "é" });
    expect(calls[0].init.body).toBe('{"a":"é"}');
    expect(new Headers(calls[0].init.headers).get("Content-Type")).toBe("application/json");
  });

  it("204 devuelve null", async () => {
    const { api } = setup([new Response(null, { status: 204 })]);
    await expect(api.post("/auth/logout")).resolves.toBeNull();
  });

  it("un error de la API lleva su mensaje en español", async () => {
    const { api } = setup([json(400, { error: "El extracto no está en el fragmento." })]);
    const err = await failure(api.post("/evidences", {}));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(400);
    expect(err.message).toBe("El extracto no está en el fragmento.");
  });

  it("un error sin JSON da un mensaje genérico en español", async () => {
    const { api } = setup([new Response("<html>", { status: 500 })]);
    const err = await failure(api.get("/documents"));
    expect(err.message).toMatch(/servidor/);
  });

  it("un 401 con sesión avisa que la sesión venció", async () => {
    const { api, onUnauthorized } = setup([json(401, { error: "La sesión venció o no es válida." })]);
    await expect(api.get("/documents")).rejects.toMatchObject({ status: 401 });
    expect(onUnauthorized).toHaveBeenCalledWith("La sesión venció o no es válida.");
  });

  it("un 401 sin sesión (contraseña incorrecta) no se toma como sesión vencida", async () => {
    const { api, onUnauthorized } = setup([json(401, { error: "Usuario o contraseña incorrectos." })], null);
    await expect(api.post("/auth/login", {})).rejects.toMatchObject({ status: 401 });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("si la respuesta tarda, avisa que el servidor está despertando, y lo quita al terminar", async () => {
    let resolve!: (r: Response) => void;
    const slow = new Promise<Response>((r) => (resolve = r));
    const onWaking = vi.fn();
    const api = createApi({
      fetch: (() => slow) as unknown as typeof fetch,
      getToken: () => null,
      onUnauthorized: () => {},
      onWaking,
    });
    const pending = api.get("/health");
    await vi.advanceTimersByTimeAsync(WAKE_NOTICE_MS - 1);
    expect(onWaking).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(onWaking).toHaveBeenLastCalledWith(true);
    resolve(json(200, {}));
    await pending;
    expect(onWaking).toHaveBeenLastCalledWith(false);
  });

  it("una respuesta rápida no muestra el aviso", async () => {
    const { api, onWaking } = setup([json(200, {})]);
    await api.get("/health");
    await vi.advanceTimersByTimeAsync(WAKE_NOTICE_MS * 2);
    expect(onWaking).not.toHaveBeenCalledWith(true);
  });

  it("GET reintenta mientras el servidor despierta (red caída, 502, 504)", async () => {
    const { api, fetchMock, onWaking } = setup([
      new TypeError("Failed to fetch"),
      new Response("", { status: 502 }),
      new Response("", { status: 504 }),
      json(200, { ok: true }),
    ]);
    const pending = api.get("/documents");
    await vi.runAllTimersAsync();
    await expect(pending).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(4);
    expect(onWaking).toHaveBeenCalledWith(true);
  });

  it("un 503 de la propia API (con su mensaje) no se reintenta", async () => {
    const { api, fetchMock } = setup([json(503, { error: "El almacenamiento no está configurado." })]);
    await expect(api.get("/documents/DOC-001/pdf")).rejects.toMatchObject({ status: 503 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("POST no se reintenta: podría guardarse dos veces", async () => {
    const { api, fetchMock } = setup([new TypeError("Failed to fetch")]);
    const err = await failure(api.post("/evidences", {}));
    expect(err.message).toBe(NETWORK_MESSAGE);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("deja de reintentar a los 90 s y lo dice en español", async () => {
    const responses = Array.from({ length: 100 }, () => new TypeError("Failed to fetch"));
    const { api } = setup(responses);
    const pending = failure(api.get("/documents"));
    await vi.advanceTimersByTimeAsync(95_000);
    const err = await pending;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toBe(NETWORK_MESSAGE);
  });
});
