// How a scroll the page starts moves: at once under reduced motion, else smoothly.
export const scrollBehavior = (): ScrollBehavior =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
