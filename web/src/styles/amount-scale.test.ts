import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const css = readFileSync(path.join(import.meta.dirname, "theme.css"), "utf8");

function luminance(hex: string) {
  const c = hex
    .match(/../g)
    ?.map((v) => parseInt(v, 16) / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  if (!c) throw new Error("NoRGB");
  return (c[0] ?? 0) * 0.2126 + (c[1] ?? 0) * 0.7152 + (c[2] ?? 0) * 0.0722;
}

function ratio(a: number, b: number) {
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

function block(start: string, end: string | null) {
  const from = css.indexOf(start);
  if (from < 0) throw new Error(`Missing block ${start}`);
  const to = end === null ? css.length : css.indexOf(end, from + start.length);
  return css.slice(from, to < 0 ? css.length : to);
}

function hexOf(text: string, token: string) {
  const hex = new RegExp(`${token}: #([0-9a-f]{6})`).exec(text)?.[1];
  if (!hex) throw new Error(`Missing ${token}`);
  return hex;
}

const themes = {
  light: block("@theme {", ':root[data-theme="dark"] {'),
  dark: block(':root[data-theme="dark"] {', ':root[data-theme="dim"] {'),
  dim: block(':root[data-theme="dim"] {', null),
};

function steps(text: string) {
  return [1, 2, 3, 4, 5].map((n) => luminance(hexOf(text, `--color-scale-amount-${String(n)}`)));
}

it.each([
  ["light", -1],
  ["dark", 1],
  ["dim", 1],
] as const)("keeps the %s amount scale strictly monotonic", (name, direction) => {
  const l = steps(themes[name]);
  for (let i = 1; i < l.length; i++)
    expect(((l[i] ?? 0) - (l[i - 1] ?? 0)) * direction).toBeGreaterThan(0);
});

it("spaces the Dim amount steps by at least 1.10:1 and step 1 from the card by 1.3:1", () => {
  const l = steps(themes.dim);
  for (let i = 1; i < l.length; i++)
    expect(ratio(l[i] ?? 0, l[i - 1] ?? 0)).toBeGreaterThanOrEqual(1.1);
  const card = luminance(hexOf(themes.dim, "--color-surface-card"));
  expect(ratio(l[0] ?? 0, card)).toBeGreaterThanOrEqual(1.3);
});
