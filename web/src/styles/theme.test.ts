import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const here = import.meta.dirname;
const webRoot = path.resolve(here, "..", "..");
const docs = path.resolve(webRoot, "..", "docs", "design");
// A checkout on Windows may carry CRLF line endings; the parsers below expect LF.
const lf = (text: string): string => text.replace(/\r\n/g, "\n");
const designSystem = lf(readFileSync(path.join(docs, "design-system.md"), "utf8"));
const design = lf(readFileSync(path.resolve(webRoot, "..", "DESIGN.md"), "utf8"));
const themePath = path.join(here, "theme.css");
const theme = existsSync(themePath) ? lf(readFileSync(themePath, "utf8")) : "";

// 8-, 6-, 4- and 3-digit hex colours; the longest alternatives come first.
const HEX = /#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{3})\b/g;

function sectionOf(text: string, title: string, level: "##" | "###"): string {
  const start = text.indexOf(`\n${level} ${title}\n`);
  if (start < 0) throw new Error(`no section ${title}`);
  const rest = text.slice(start + 1);
  const next = rest.slice(level.length + 1).search(/\n##+ /);
  return next < 0 ? rest : rest.slice(0, next + level.length + 1);
}

function section(title: string, level: "##" | "###"): string {
  return sectionOf(designSystem, title, level);
}

function declared(name: string): string | undefined {
  const m = new RegExp(`--${name}:\\s*([^;]+);`).exec(theme);
  return m?.[1]?.trim();
}

function need(value: string | undefined, what: string): string {
  if (value === undefined) throw new Error(`missing ${what}`);
  return value;
}

function plain(css: string | undefined): string {
  return need(css, "value")
    .replace(/\s/g, "")
    .replace(/(?<!\d)0\./g, ".");
}

// A letter-spacing as value and unit; a bare 0 equals 0em.
function tracking(value: string | undefined, unit?: string): string {
  const m = /^(-?[\d.]+)(em|px)?$/.exec(need(value, "tracking"));
  const number = Number.parseFloat(need(m?.[1], "tracking number"));
  return number === 0 ? "0" : `${String(number)}${m?.[2] ?? unit ?? ""}`;
}

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)],
  );
}

describe("theme.css", () => {
  it("reads sections the same from text with CRLF line endings", () => {
    const crlf = designSystem.replace(/\n/g, "\r\n");
    for (const [title, level] of [
      ["Surface", "###"],
      ["Status", "###"],
      ["Gap states", "###"],
      ["Space, radius, elevation, borders", "##"],
      ["Signal scales", "##"],
    ] as const) {
      expect(sectionOf(lf(crlf), title, level), title).toBe(section(title, level));
    }
  });

  it("exists", () => {
    expect(existsSync(themePath), "theme.css not found").toBe(true);
  });

  it("defines every colour-role token with the design system's hex", () => {
    const pairs: [string, string][] = [];
    for (const title of ["Surface", "Text", "Action, hover and focus", "Border"]) {
      for (const m of section(title, "###").matchAll(
        /\|\s*`([a-z-]+)`\s*\|\s*`(#[0-9A-Fa-f]{6})`/g,
      )) {
        pairs.push([need(m[1], "token"), need(m[2], "hex")]);
      }
    }
    expect(pairs.length).toBeGreaterThan(20);
    for (const [name, hex] of pairs) {
      expect(declared(`color-${name}`)?.toUpperCase(), name).toBe(hex.toUpperCase());
    }
  });

  it("defines the four status tokens per status, parsed by column", () => {
    const rows = section("Status", "###")
      .split("\n")
      .filter((l) => /^\|\s*(Success|Warning|Error|Info)\s*\|/.test(l));
    expect(rows).toHaveLength(4);
    for (const row of rows) {
      const cells = row.split("|").map((c) => c.trim());
      const status = need(cells[1], "status").toLowerCase();
      ["text", "fill", "edge", "mark"].forEach((part, i) => {
        const hex = need(/#[0-9A-Fa-f]{6}/.exec(cells[3 + i] ?? "")?.[0], `${status} ${part}`);
        expect(declared(`color-${status}-${part}`)?.toUpperCase(), `${status}-${part}`).toBe(
          hex.toUpperCase(),
        );
      });
    }
  });

  it("draws a destructive button's focus outline in the one focus colour", () => {
    const hex = need(
      /\|\s*`focus`\s*\|\s*`(#[0-9A-Fa-f]{6})`/.exec(
        section("Action, hover and focus", "###"),
      )?.[1],
      "focus hex",
    );
    let value = need(declared("outline-color-error"), "--outline-color-error");
    for (let hops = 0; hops < 8; hops++) {
      const next = /^var\(--([a-z0-9_-]+)\)$/.exec(value)?.[1];
      if (next === undefined) break;
      value = need(declared(next), `--${next}`);
    }
    expect(value.toUpperCase()).toBe(hex.toUpperCase());
  });

  it("defines the gap text colour from the Gap states table", () => {
    const hex = need(
      /violet text `(#[0-9A-Fa-f]{6})`/.exec(section("Gap states", "###"))?.[1],
      "gap text hex",
    );
    expect(declared("color-gap-text")?.toUpperCase()).toBe(hex.toUpperCase());
  });

  it("defines the seven chart palette colours from the Chart palette table", () => {
    const rows = section("Chart palette", "##")
      .split("\n")
      .filter((l) => /^\|\s*(\d|Other)\s*\|/.test(l));
    expect(rows).toHaveLength(7);
    for (const row of rows) {
      const cells = row.split("|").map((c) => c.trim());
      const slot = need(cells[1], "slot").toLowerCase();
      const hex = need(/#[0-9A-Fa-f]{6}/.exec(cells[3] ?? "")?.[0], `chart ${slot}`);
      expect(declared(`color-chart-${slot}`)?.toUpperCase(), `chart-${slot}`).toBe(
        hex.toUpperCase(),
      );
    }
  });

  it("defines the three waterfall tokens from the Waterfall table, each resolving to its hex", () => {
    const rows = section("Chart palette", "##")
      .split("\n")
      .filter((l) => /^\|\s*`waterfall-/.test(l));
    expect(rows.map((r) => /`(waterfall-[a-z]+)`/.exec(r)?.[1])).toEqual([
      "waterfall-total",
      "waterfall-up",
      "waterfall-down",
    ]);
    for (const row of rows) {
      const cells = row.split("|").map((c) => c.trim());
      const name = need(/`(waterfall-[a-z]+)`/.exec(cells[1] ?? "")?.[1], "waterfall token");
      const hex = need(/#[0-9A-Fa-f]{6}/.exec(cells[3] ?? "")?.[0], `${name} hex`);
      let value = need(declared(`color-${name}`), `--color-${name}`);
      for (let hops = 0; hops < 8; hops++) {
        const next = /^var\(--([a-z0-9_-]+)\)$/.exec(value)?.[1];
        if (next === undefined) break;
        value = need(declared(next), `--${next}`);
      }
      expect(value.toUpperCase(), name).toBe(hex.toUpperCase());
    }
  });

  it("defines the radius, shadow and type tokens from the design system", () => {
    const space = section("Space, radius, elevation, borders", "##");
    const radii = [...space.matchAll(/\|\s*`radius-(xs|sm|md|lg|full)`\s*\|\s*([0-9]+px)/g)];
    expect(radii).toHaveLength(5);
    for (const m of radii) {
      const size = need(m[1], "radius");
      expect(declared(`radius-ds-${size}`), size).toBe(m[2]);
    }
    const shadows = [...space.matchAll(/\|\s*`shadow-([12])`\s*\|\s*`([^`]+)`/g)];
    expect(shadows).toHaveLength(2);
    for (const m of shadows) {
      const n = need(m[1], "shadow");
      expect(plain(declared(`shadow-${n}`)), `shadow-${n}`).toBe(plain(m[2]));
    }
    const type = section("Type", "##");
    const rows = [
      ...type.matchAll(
        /\|\s*`(\w+)`\s*\|\s*(\d+) \/ (\d+)\s*\|\s*(\d+)\s*\|[^|]*\|\s*(-?[\d.]+)(em)?\s*\|/g,
      ),
    ];
    expect(rows).toHaveLength(11);
    for (const row of rows) {
      const name = need(row[1], "name");
      const size = need(row[2], "size");
      const line = need(row[3], "line");
      const weight = need(row[4], "weight");
      const track = tracking(row[5], row[6]);
      expect(declared(`text-${name}`), name).toBe(`${size}px`);
      expect(declared(`text-${name}--line-height`), name).toBe(`${line}px`);
      expect(declared(`text-${name}--font-weight`), name).toBe(weight);
      expect(tracking(declared(`text-${name}--letter-spacing`)), name).toBe(track);
    }
  });

  it("names the three font families from the Type table", () => {
    expect(declared("font-display")).toContain('"Geist"');
    expect(declared("font-body")).toContain('"Geist"');
    expect(declared("font-mono")).toContain('"Geist Mono"');
  });

  it("uses only hexes that appear in DESIGN.md or the token register", () => {
    const allowed = new Set(
      (`${design}\n${designSystem}`.match(HEX) ?? []).map((h) => h.toUpperCase()),
    );
    const used = (theme.match(HEX) ?? []).map((h) => h.toUpperCase());
    expect(used.length).toBeGreaterThan(0);
    expect(used.filter((h) => !allowed.has(h))).toEqual([]);
  });

  it("names a file that exists for every @font-face url", () => {
    const urls = [...theme.matchAll(/@font-face\s*{[^}]*?url\(\s*["']?([^"')]+)["']?\s*\)/g)].map(
      (m) => need(m[1], "url"),
    );
    expect(urls).toHaveLength(5);
    for (const url of urls) {
      expect(existsSync(path.join(webRoot, "public", url.replace(/^\.?\//, ""))), url).toBe(true);
    }
  });

  it("is the only file under web/src with a hex colour", () => {
    const offenders = walk(path.resolve(webRoot, "src"))
      .filter((f) => path.relative(here, f) !== "theme.css")
      .filter((f) => new RegExp(HEX.source).test(readFileSync(f, "utf8")))
      .map((f) => path.relative(webRoot, f));
    expect(offenders).toEqual([]);
  });

  it("is the only non-test file under web/src with raw rgb/rgba/hsl/hsla/oklch colour functions", () => {
    const RAW_COLOR_FN = /\b(?:rgb|rgba|hsl|hsla|oklch)\s*\(/i;
    const offenders = walk(path.resolve(webRoot, "src"))
      .filter((f) => path.relative(here, f) !== "theme.css")
      .filter((f) => !/\.(?:test|spec|fixture)\.[jt]sx?$/.test(f))
      .filter((f) => RAW_COLOR_FN.test(readFileSync(f, "utf8")))
      .map((f) => path.relative(webRoot, f));
    expect(offenders).toEqual([]);
  });
});

describe("signal scales", () => {
  const ROWS = 36;
  const TEXT_ROWS = 20;
  const ROW_RE = /^\|[^|]*\|[^|]*\|\s*`([a-z0-9-]+)`\s*\|\s*`(#[0-9A-Fa-f]{6})`/;
  const tableLines = section("Signal scales", "##")
    .split("\n")
    .filter((line) => line.startsWith("|"));
  const rows = tableLines
    .map((line) => ({
      line,
      m: ROW_RE.exec(line),
    }))
    .filter((r) => r.m !== null)
    .map((r) => ({
      token: need(r.m?.[1], "token"),
      hex: need(r.m?.[2], "hex"),
      cells: r.line.split("|").map((c) => c.trim()),
    }));

  it("has no malformed row in the register table", () => {
    const isHeader = (line: string): boolean => {
      const cells = line.split("|").map((c) => c.trim());
      return cells[1] === "Scale" && cells[2] === "Step" && cells[3] === "Token";
    };
    const isSeparator = (line: string): boolean =>
      line
        .split("|")
        .slice(1, -1)
        .every((c) => /^[-: ]+$/.test(c));
    const malformed = tableLines
      .filter((line) => !isHeader(line) && !isSeparator(line))
      .filter((line) => !ROW_RE.test(line));
    expect(malformed, `malformed signal-scale row: ${malformed[0] ?? ""}`).toEqual([]);
  });

  function tokenHex(title: string, token: string): string {
    const m = new RegExp(`\\|\\s*\`${token}\`\\s*\\|\\s*\`(#[0-9A-Fa-f]{6})\``).exec(
      section(title, "###"),
    );
    return need(m?.[1], `${token} hex`);
  }

  // WCAG 2.x contrast ratio of two six-digit hex colours.
  function ratio(a: string, b: string): number {
    const light = (hex: string): number => {
      const [r = 0, g = 0, bl = 0] = [1, 3, 5].map((i) => {
        const v = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
        return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
    };
    const [hi = 0, lo = 0] = [light(a), light(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  }

  it("declares every register row in theme.css with the register's hex", () => {
    expect(rows).toHaveLength(ROWS);
    for (const { token, hex } of rows) {
      expect(declared(`color-${token}`)?.toUpperCase(), token).toBe(hex.toUpperCase());
    }
  });

  it("keeps the documented contrast equal to the computed ratio, with distinct tokens", () => {
    const ink = tokenHex("Text", "text-primary");
    expect(new Set(rows.map((r) => r.token)).size).toBe(ROWS);
    for (const { token, hex, cells } of rows) {
      expect(cells[5], token).toBe(ratio(ink, hex).toFixed(2));
    }
  });

  it("keeps text-primary at 4.5:1 or more on every scale step that carries text", () => {
    const ink = tokenHex("Text", "text-primary");
    const carrying = rows.filter(
      (r) =>
        /^scale-(position|better|worse|neutral|diverging|amount)-/.test(r.token) &&
        r.token !== "scale-amount-edge",
    );
    expect(carrying).toHaveLength(TEXT_ROWS);
    for (const { token, hex } of carrying) {
      expect(ratio(ink, hex), token).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("keeps the better and worse marks at 4.5:1 or more on the card and subtle grounds", () => {
    for (const mark of ["better-mark", "worse-mark"]) {
      const hex = need(rows.find((r) => r.token === mark)?.hex, mark);
      for (const ground of ["surface-card", "surface-subtle"]) {
        expect(
          ratio(hex, tokenHex("Surface", ground)),
          `${mark} on ${ground}`,
        ).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it("keeps coloured glyphs and ink text legible on the ruled direction tints", () => {
    for (const direction of ["better", "worse"]) {
      const token = (name: string) => need(rows.find((row) => row.token === name)?.hex, name);
      const ground = token(`scale-${direction}-2`);
      expect(ratio(token(`${direction}-mark`), ground)).toBeGreaterThanOrEqual(3);
      for (const ink of ["text-primary", "text-secondary"]) {
        expect(ratio(tokenHex("Text", ink), ground)).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});

describe("browser surfaces", () => {
  it("draws selected text from tokens: an accent tint ground and primary ink", () => {
    const rule = /::selection\s*\{([^}]*)\}/.exec(theme)?.[1] ?? "";
    expect(rule).toMatch(/background-color:\s*var\(--color-action-subtle(?:-hover)?\)/);
    expect(rule).toMatch(/(?<![\w-])color:\s*var\(--color-text-primary\)/);
    expect(rule).not.toMatch(HEX);
  });
});
