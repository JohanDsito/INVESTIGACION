import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { SESSION_KEY } from "./session";

const USER = { username: "investigador", display_name: "Investigador Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

type Handler = (init: RequestInit) => Response | Promise<Response>;

function fakeFetch(routes: Record<string, Handler>) {
  const calls: Array<{ key: string; init: RequestInit }> = [];
  const fn = vi.fn(async (path: string, init: RequestInit) => {
    const key = `${init.method} ${path}`;
    calls.push({ key, init });
    const handler = routes[key];
    if (!handler) return json(404, { error: "No existe esa dirección." });
    return handler(init);
  });
  return { fetch: fn as unknown as typeof fetch, calls };
}

function storageWith(token?: string): Storage {
  const s = window.sessionStorage;
  s.clear();
  if (token) s.setItem(SESSION_KEY, JSON.stringify({ token, user: USER }));
  return s;
}

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
  vi.useRealTimers();
});

describe("inicio de sesión", () => {
  it("sin sesión muestra solo el formulario", () => {
    const { fetch } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storageWith()} />);
    expect(screen.getByRole("heading", { name: /iniciar sesión/i })).toBeTruthy();
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(screen.getByLabelText("Contraseña")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("al entrar guarda la sesión y muestra la aplicación", async () => {
    const { fetch, calls } = fakeFetch({
      "POST /auth/login": () => json(200, { token: "t1", user: USER, expires_at: "2027-01-25T00:00:00+00:00" }),
    });
    const storage = storageWith();
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.type(screen.getByLabelText("Usuario"), "investigador");
    await userEvent.type(screen.getByLabelText("Contraseña"), "una clave larga");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    await screen.findByText("Investigador Pérez");
    expect(screen.getByRole("navigation")).toBeTruthy();
    expect(JSON.parse(calls[0].init.body as string)).toEqual({ username: "investigador", password: "una clave larga" });
    expect(JSON.parse(storage.getItem(SESSION_KEY)!).token).toBe("t1");
  });

  it("con una contraseña incorrecta muestra el error y no entra", async () => {
    const { fetch } = fakeFetch({ "POST /auth/login": () => json(401, { error: "Usuario o contraseña incorrectos." }) });
    const storage = storageWith();
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.type(screen.getByLabelText("Usuario"), "investigador");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mala");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Usuario o contraseña incorrectos.");
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("no envía el formulario vacío", async () => {
    const { fetch, calls } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storageWith()} />);
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(calls).toHaveLength(0);
    expect(screen.getByRole("alert").textContent).toMatch(/usuario y la contraseña/);
  });
});

describe("sesión guardada", () => {
  it("si sigue valida, entra directamente", async () => {
    const { fetch } = fakeFetch({ "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }) });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    await screen.findByText("Investigador Pérez");
    expect(screen.getByRole("navigation")).toBeTruthy();
  });

  it("si venció, vuelve al inicio de sesión con el aviso y la borra", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(401, { error: "La sesión venció o no es válida. Inicia sesión de nuevo." }),
    });
    const storage = storageWith("viejo");
    render(<App fetchImpl={fetch} storage={storage} />);
    expect((await screen.findByRole("alert")).textContent).toMatch(/venció/);
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("cerrar sesión avisa a la API y vuelve al inicio", async () => {
    const { fetch, calls } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "POST /auth/logout": () => new Response(null, { status: 204 }),
    });
    const storage = storageWith("t1");
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    await screen.findByLabelText("Usuario");
    expect(calls.map((c) => c.key)).toContain("POST /auth/logout");
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("si la red falla al cerrar sesión, igual sale y borra la sesión", async () => {
    const { fetch } = fakeFetch({
      "GET /auth/me": () => json(200, { user: USER, session: { kind: "web" } }),
      "POST /auth/logout": () => Promise.reject(new TypeError("Failed to fetch")),
    });
    const storage = storageWith("t1");
    render(<App fetchImpl={fetch} storage={storage} />);
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    await screen.findByLabelText("Usuario");
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });

  it("una sesión guardada dañada se descarta", () => {
    const storage = storageWith();
    storage.setItem(SESSION_KEY, "{no es json");
    const { fetch } = fakeFetch({});
    render(<App fetchImpl={fetch} storage={storage} />);
    expect(screen.getByLabelText("Usuario")).toBeTruthy();
    expect(storage.getItem(SESSION_KEY)).toBeNull();
  });
});

describe("servidor dormido", () => {
  it("si la respuesta tarda, avisa que está despertando, y el aviso se va al responder", async () => {
    vi.useFakeTimers();
    let answer!: (r: Response) => void;
    const { fetch } = fakeFetch({ "GET /auth/me": () => new Promise<Response>((r) => (answer = r)) });
    render(<App fetchImpl={fetch} storage={storageWith("t1")} />);
    expect(screen.queryByText(/Despertando el servidor/)).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(screen.getByRole("status").textContent).toMatch(/Despertando el servidor.*hasta un minuto/);
    await act(async () => {
      answer(json(200, { user: USER, session: { kind: "web" } }));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.queryByText(/Despertando el servidor/)).toBeNull();
    expect(screen.getByText("Investigador Pérez")).toBeTruthy();
  });
});
