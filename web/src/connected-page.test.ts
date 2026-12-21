import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

const page = readFileSync(resolve(process.cwd(), "connected.html"), "utf8");

it("names the symbol as the tab icon, so the browser does not ask for /favicon.ico", () => {
  expect(page).toContain('<link rel="icon" type="image/svg+xml" href="/symbol.svg" />');
});

it("preloads Geist Regular and SemiBold woff2 fonts with crossorigin", () => {
  const linkTags = page.match(/<link\b[^>]*>/g) ?? [];
  for (const href of ["/fonts/Geist-Regular.woff2", "/fonts/Geist-SemiBold.woff2"]) {
    const tag = linkTags.find((entry) => entry.includes(`href="${href}"`));
    expect(tag).toBeDefined();
    expect(tag).toMatch(/\brel="preload"/);
    expect(tag).toMatch(/\bas="font"/);
    expect(tag).toMatch(/\btype="font\/woff2"/);
    expect(tag).toMatch(/\bcrossorigin\b/);
  }
});
