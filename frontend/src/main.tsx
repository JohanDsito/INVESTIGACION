import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
// Fuentes de la maqueta, alojadas en el propio servidor (la política de seguridad no deja cargarlas de
// otro sitio). Solo los pesos que se usan, en latín y latín extendido: el navegador descarga cada archivo
// solo si la página tiene letras de ese rango. Licencia OFL-1.1 (docs/licencias.md).
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-ext-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-ext-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-ext-600.css";
import "@fontsource/space-grotesk/latin-600.css";
import "@fontsource/space-grotesk/latin-ext-600.css";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
