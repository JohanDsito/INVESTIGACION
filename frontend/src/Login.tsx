import { useState, type FormEvent } from "react";

interface Props {
  onLogin: (username: string, password: string) => Promise<void>;
  notice: string | null;
}

export function Login({ onLogin, notice }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Escribe el usuario y la contraseña.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onLogin(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo iniciar sesión.");
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  const message = error ?? notice;
  return (
    <main className="login">
      <form className="card login-card" onSubmit={submit} noValidate>
        <h1>Iniciar sesión</h1>
        <p className="muted">Sistema de apoyo a la investigación</p>
        {message && (
          <p className="alert" role="alert">
            {message}
          </p>
        )}
        <label htmlFor="login-user">Usuario</label>
        <input
          id="login-user"
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          disabled={busy}
        />
        <label htmlFor="login-password">Contraseña</label>
        <input
          id="login-password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          disabled={busy}
        />
        <button type="submit" disabled={busy}>
          {busy ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </main>
  );
}
