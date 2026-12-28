import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(path.join(import.meta.dirname, "clean-sheet.css"), "utf8");

function block(source: string, opening: string): string {
  const start = source.indexOf(opening);
  if (start === -1) return "";
  const body = start + opening.length;
  let depth = 1;
  for (let index = body; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") depth -= 1;
    if (depth === 0) return source.slice(body, index);
  }
  throw new Error(`Unclosed CSS block: ${opening}`);
}

it("transitions only the shadow of the pinned rail on desktop with motion enabled", () => {
  const desktopMotion = [...css.matchAll(/@media \(min-width: 1024px\) \{/g)]
    .map(({ index, 0: opening }) => block(css.slice(index), opening))
    .map((desktop) => block(desktop, "@media (prefers-reduced-motion: no-preference) {"))
    .find((motion) => block(motion, ".cs-rail-content {").includes("transition-property"));
  expect(desktopMotion).toBeDefined();
  const pinned = block(desktopMotion ?? "", '.cs-rail[data-pinned="true"] .cs-rail-content {');
  expect(pinned.trim()).toBe("transition-property: box-shadow;");
});
