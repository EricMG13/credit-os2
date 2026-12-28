import { expect, it } from "vitest";
// Probe S21-1-5: `richParts` unescapes a Markdown table pipe ("\|" -> "|") in plain parts but not
// inside a bold or code part, so a reader sees a stray backslash there; `plainText` (the same
// text without marks) does unescape it. Answer key: a cell written `**Debt \| EBITDA** held` reads
// "Debt | EBITDA held" (the Markdown table escape is not part of the module's words).
import { createElement } from "react";
import { render } from "@testing-library/react";
import { plainText, richParts } from "./richText";

it("draws a bold part's escaped pipe as the plain text does", () => {
  const cell = "**Debt \\| EBITDA** held";
  const { container } = render(createElement("p", null, richParts(cell)));
  expect(plainText(cell)).toBe("Debt | EBITDA held");
  expect(container.textContent).toBe("Debt | EBITDA held");
});

it("parses bold with an interior single asterisk and strips stray or unclosed ** markers", () => {
  const interior = "**Adjusted EBITDA* margin** held";
  const { container: c1 } = render(createElement("p", null, richParts(interior)));
  expect(c1.querySelector("strong")?.textContent).toBe("Adjusted EBITDA* margin");
  expect(plainText(interior)).toBe("Adjusted EBITDA* margin held");
  expect(c1.textContent).not.toContain("**");

  const stray = "**Confidence is Medium and **strongly supported";
  const { container: c2 } = render(createElement("p", null, richParts(stray)));
  expect(c2.textContent).toBe("Confidence is Medium and strongly supported");
  expect(plainText(stray)).toBe("Confidence is Medium and strongly supported");
  expect(c2.textContent).not.toContain("**");

  for (const unclosed of ["**Confidence is Medium", "Revenue grew **strongly", "****"]) {
    const { container: c3 } = render(createElement("p", null, richParts(unclosed)));
    expect(c3.textContent).not.toContain("**");
    expect(plainText(unclosed)).not.toContain("**");
    expect(c3.querySelector("strong")).toBeNull();
  }
});
