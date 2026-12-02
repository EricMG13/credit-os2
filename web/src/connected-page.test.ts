import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

const page = readFileSync(resolve(process.cwd(), "connected.html"), "utf8");

it("names the symbol as the tab icon, so the browser does not ask for /favicon.ico", () => {
  expect(page).toContain('<link rel="icon" type="image/svg+xml" href="/symbol.svg" />');
});
