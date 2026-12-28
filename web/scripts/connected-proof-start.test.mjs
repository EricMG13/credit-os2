import assert from "node:assert/strict";
import { test } from "node:test";
import { queryAllByRole } from "@testing-library/dom";
import { JSDOM } from "jsdom";
import { openContextSection } from "./connected-proof.mjs";

function makeContextDom(sections) {
  const markup = sections
    .map(
      ({ title, summary }) => `
        <div class="min-w-0">
          <h3 class="sr-only">${title}</h3>
          <button type="button" aria-expanded="false">
            <span>${title}</span> <span>${summary}</span>
          </button>
        </div>`,
    )
    .join("");
  const dom = new JSDOM(`<!doctype html><html><body><main>${markup}</main></body></html>`);
  const { document } = dom.window;
  for (const button of document.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      const expanded = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!expanded));
    });
  }
  const queries = [];
  const page = {
    getByRole(role, options = {}) {
      queries.push({ role, options });
      return {
        async click() {
          const matches = queryAllByRole(document.body, role, options);
          assert.equal(
            matches.length,
            1,
            `expected one ${role} for ${String(options.name)}, found ${String(matches.length)}`,
          );
          matches[0].click();
        },
      };
    },
  };
  return { dom, document, page, queries };
}

test("openContextSection clicks the disclosure button by anchored name prefix, not the sr-only heading", async (t) => {
  const { dom, document, page, queries } = makeContextDom([
    { title: "For the research", summary: "Not given" },
    { title: "For the researchers", summary: "Not given" },
  ]);
  t.after(() => dom.window.close());

  const [researchButton, researchersButton] = document.querySelectorAll("button");
  assert.equal(researchButton.getAttribute("aria-expanded"), "false");

  await openContextSection(page, "For the research");

  assert.equal(queries.length, 1);
  assert.equal(queries[0].role, "button");
  assert.ok(queries[0].options.name instanceof RegExp);
  assert.equal(queries[0].options.name.source, "^For the research(?:\\s|$)");
  assert.equal(queries[0].options.name.flags, "u");
  assert.equal(
    queries.some((entry) => entry.role === "heading"),
    false,
  );

  assert.equal(researchButton.getAttribute("aria-expanded"), "true");
  assert.equal(researchersButton.getAttribute("aria-expanded"), "false");
});

test("openContextSection escapes regex metacharacters in section titles", async (t) => {
  const { dom, document, page } = makeContextDom([
    { title: "Ratings (Moody's)", summary: "None" },
    { title: "Ratings XMoody'sY", summary: "None" },
  ]);
  t.after(() => dom.window.close());

  const [literalButton, wildcardButton] = document.querySelectorAll("button");
  await openContextSection(page, "Ratings (Moody's)");

  assert.equal(literalButton.getAttribute("aria-expanded"), "true");
  assert.equal(wildcardButton.getAttribute("aria-expanded"), "false");
});
