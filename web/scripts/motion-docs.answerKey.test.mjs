import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const design = readFileSync(new URL("../../DESIGN.md", import.meta.url), "utf8");
const system = readFileSync(new URL("../../docs/design/design-system.md", import.meta.url), "utf8");

const amendments = [
  [
    "the D703 bar spring, D706 loading loop and full Motion rules",
    system,
    "Three rules (ruling 6, amended 2026-12-11): only live run state loops; anything else is a one-off\ntransition of at most 200 ms; numerals never animate. All of it is off under\n`prefers-reduced-motion`. Every animation is CSS in the stylesheet; none needs script or a library.",
    "Four rules (ruling 6, amended 2026-12-11 and 2026-12-12: D598, D639, D643): only live run state and an in-flight data load (the Coverage updating bar, D706) loop; a layout or exit animation (a marker sliding to a new selection, an element leaving, rows changing order) may use a spring bounded at 0.5 s (D819), with its slight overshoot, settled within 500 ms; anything else is a one-off transition of at most 200 ms on `cubic-bezier(.2,0,0,1)`, a staggered group included, start of the first to end of the last; numerals never animate. A numeral is a digit's own text: it never rolls, counts, scales or changes colour. A container holding figures (a row, tile or card) may move or fade as a whole. A value drawn as a shape (a bar's length) may change on a spring bounded at 0.5 s (D703, D819), settled within 500 ms. A scroll-linked indicator moves only as the reader scrolls. All of it is off under `prefers-reduced-motion`: the stylesheet turns CSS animation and transition off, and the Motion provider (`web/src/motion/`) skips every script animation, fades included; a scroll-linked indicator is then not drawn or is static. In print every animated element is at rest and change marks are not drawn. Animation is CSS in the stylesheet, or script through `motion` and `@animate-ui/react` ([ruling](../rulings/2026-12-12-motion-dependencies.md)); no other animation library, and nothing that adds a style element to the page (`AnimatePresence mode=\"popLayout\"`, view transitions, Animate UI Cursor).",
  ],
  [
    "the moving highlight exception",
    system,
    `Hover
and focus change state at once, except the shell rail, whose width eases over 200ms
(owner, 2026-12-12, D618).`,
    `Hover
and focus change state at once, with two exceptions: the shell rail, whose width eases over 200ms
(owner, 2026-12-12, D618), and a moving highlight, where one highlight may slide to the hovered or
focused item within 200ms (screener and summary rows, command palette, shell rail items; owner,
2026-12-12, "strong fits").`,
  ],
  [
    "the React Aria and Animate UI ruling",
    system,
    "- **One primitive library:** React Aria. No Radix, no Base UI.",
    "- **One primitive library:** React Aria. No Radix, no Base UI. Animate UI is imported only as its React Aria variants and its library-free effects.",
  ],
  [
    "the spring and envelope ruling",
    system,
    "- **Motion:** one-off transitions up to 200 ms, loops for live run state only, all off under\n  reduced motion.",
    "- **Motion:** loops for live run state only; a spring bounded at 0.5 s (D819) for layout and exit; one-off transitions up to 200 ms for the rest; all off under reduced motion (§Motion).",
  ],
  [
    "the React Bits line permits Motion",
    system,
    "- **React Bits.** Nothing is taken from it (ruling 4). Every animation here is CSS.",
    "- **React Bits.** Nothing is taken from it (ruling 4). Every animation here is CSS or Motion (§Motion).",
  ],
  [
    "the figure and tile draw-in and view cross-fade",
    design,
    `- **Motion:** one draw-in when a figure first appears, none under reduced motion, beside the
  live-run motion below.`,
    `- **Motion:** one draw-in when a figure or tile first appears and a cross-fade when one view gives
  way to another, none under reduced motion, beside the live-run motion below.`,
  ],
  [
    "the shell motion rule",
    design,
    `- **Motion** (owner, 2026-11-25; amended 2026-12-11, "motion permitted"): loops are for live run
  state only: a slow dash along the path into a running module (and along delivered edges on a
  finished report), and a pulse on the Running mark. One-off transitions of at most 200 ms may
  explain other state changes (design-system.md §Motion). Under reduced motion nothing moves: the
  path is a solid accent line, the running node keeps a doubled accent outline, and the page states
  when the service last answered.`,
    `- **Motion** (owner, 2026-11-25; amended 2026-12-11, "motion permitted", and 2026-12-12, D639 and D643; amended 2026-12-13, D819): loops are for live run
  state only: a slow dash along the path into a running module (and along delivered edges on a
  finished report), and a pulse on the Running mark. Script motion is allowed through Motion and
  Animate UI: layout and exit animations may use a spring bounded at 0.5 s (D819), settled within 500 ms;
  every other state change is a one-off transition of at most 200 ms (design-system.md §Motion).
  Numerals never animate; a container holding them may move or fade as a whole. Under reduced
  motion nothing moves or fades: the
  path is a solid accent line, the running node keeps a doubled accent outline, and the page states
  when the service last answered.`,
  ],
];

for (const [name, document, before, after] of amendments) {
  test(`section 6 records ${name}`, () => {
    assert.deepEqual(
      { approved: document.includes(`${after}\n`), retired: !document.includes(`${before}\n`) },
      { approved: true, retired: true },
    );
  });
}

test("the pinned Motion table cells survive the rule amendments", () => {
  for (const location of ["Expanding section", "Shell rail", "Traced paragraph, row or figure"]) {
    assert.ok(system.includes(`| One-off | ${location} |`), location);
  }
  assert.match(
    system,
    /^\| One-off \| Drawer, tabs, accordion \|[^\n]+\| Up to 200ms, `cubic-bezier\(\.2,0,0,1\)` \|$/m,
  );
});

test("the Motion table records the Wave 1 selection marker and Signal feed skeleton", () => {
  const rows = system.split("\n");
  assert.ok(
    rows.includes(
      "| One-off | Drawer, tabs, accordion | Opens, switches or expands | Up to 200ms, `cubic-bezier(.2,0,0,1)` |",
    ),
    "S1 drawer, tabs and accordion wording",
  );
  assert.ok(
    rows.includes(
      "| Layout | Selection marker: report tabs, underline tabs, segmented controls | One marker slides from the previous selection to the new one | Spring bounded at 0.5 s (D819), settled within 500ms |",
    ),
    "S1 selection marker row",
  );
  assert.ok(
    rows.includes(
      "| One-off | Loading skeleton: Signal feed | Cross-fades to the content in the same space | Up to 200ms, `cubic-bezier(.2,0,0,1)` |",
    ),
    "S16a Signal feed skeleton row",
  );
});
