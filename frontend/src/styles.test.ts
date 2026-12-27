// Reglas del movimiento (Paso 4): jsdom no aplica las consultas de medios, así que se comprueba la
// hoja de estilos misma. Con «reducir movimiento» nada se mueve, y ninguna animación ni transición
// cambia la opacidad: las marcas de confianza de la página nunca se atenúan, ni un instante.
import { describe, expect, it } from "vitest";
import css from "./styles.css?raw";

function blocks(source: string, header: RegExp): string[] {
  const found: string[] = [];
  for (const match of source.matchAll(header)) {
    let depth = 0;
    let i = source.indexOf("{", match.index!);
    const start = i;
    for (; i < source.length; i++) {
      if (source[i] === "{") depth++;
      else if (source[i] === "}" && --depth === 0) break;
    }
    found.push(source.slice(start, i + 1));
  }
  return found;
}

const plain = css.replace(/\/\*[\s\S]*?\*\//g, ""); // sin comentarios

describe("movimiento", () => {
  it("con «reducir movimiento» se apagan las animaciones y las transiciones", () => {
    const reduced = blocks(plain, /@media\s*\(prefers-reduced-motion:\s*reduce\)/g).join("\n");
    expect(reduced).toMatch(/animation:\s*none\s*!important/);
    expect(reduced).toMatch(/transition:\s*none\s*!important/);
  });

  it("ninguna animación cambia la opacidad", () => {
    const frames = blocks(plain, /@keyframes\s+[\w-]+/g);
    expect(frames.length).toBeGreaterThan(0);
    for (const f of frames) expect(f).not.toMatch(/opacity/);
  });

  it("ninguna transición anima la opacidad ni usa «all»", () => {
    const transitions = [...plain.matchAll(/transition(?:-property)?:\s*([^;]+);/g)].map((m) => m[1]);
    for (const t of transitions) {
      expect(t).not.toMatch(/opacity/);
      expect(t).not.toMatch(/\ball\b/);
    }
  });

  it("las marcas de página nunca llevan opacidad", () => {
    for (const rule of blocks(plain, /\.page-(?:sure|unsure|badge)[^{]*/g)) expect(rule).not.toMatch(/opacity/);
  });
});
