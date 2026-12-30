// Pantalla estrecha (celular): debe coincidir con el `@media (max-width: 760px)` de styles.css.
export const NARROW_QUERY = "(max-width: 760px)";

/** ¿La pantalla es estrecha? Sin `matchMedia` (pruebas) se toma como ancha. */
export function isNarrow(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(NARROW_QUERY).matches;
}
