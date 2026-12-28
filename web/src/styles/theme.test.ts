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

// The two files that may hold a hex colour: the Workspace's theme and the front page's own.
const HEX_FILES = ["src/styles/theme.css", "src/front/theme.css"];
const frontThemePath = path.join(webRoot, "src", "front", "theme.css");
const frontTheme = existsSync(frontThemePath) ? lf(readFileSync(frontThemePath, "utf8")) : "";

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

// A declared value with a whole-value var(--x) chain followed through the @theme block.
function resolvedDecl(name: string): string | undefined {
  let value = declared(name);
  for (let hops = 0; hops < 8 && value !== undefined; hops++) {
    const next = /^var\(--([a-z0-9_-]+)\)$/.exec(value)?.[1];
    if (next === undefined) break;
    value = declared(next);
  }
  return value;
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

// A sample colour for the checks below, built so that this file itself holds no hex literal.
const hex = (digits: string): string => `#${digits}`;

// What is wrong with the front page's colour file: it is one :root block of `--name: #hex;` lines
// and nothing else, and its names and hexes are DESIGN.md's front page table, both ways.
function frontThemeProblems(css: string, designText: string): string[] {
  const problems: string[] = [];
  const body = css.replace(/\/\*[\s\S]*?\*\//g, "").trim();
  const block = /^:root\s*\{([^{}]*)\}$/.exec(body);
  if (!block) return ["not exactly one :root block"];
  const file = new Map<string, string>();
  for (const line of need(block[1], "block")
    .split(";")
    .map((t) => t.trim())) {
    if (line === "") continue;
    const declaration = /^(--[a-z-]+):\s*(#[0-9A-Fa-f]{6})$/.exec(line);
    if (declaration)
      file.set(need(declaration[1], "name"), need(declaration[2], "hex").toLowerCase());
    else problems.push(`not a colour declaration: ${line}`);
  }
  const table = new Map<string, string>();
  for (const row of designText.matchAll(/^\s*\|\s*`(--[a-z-]+)`\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*\|/gm))
    table.set(need(row[1], "name"), need(row[2], "hex").toLowerCase());
  for (const [name, hex] of file) {
    const listed = table.get(name);
    if (listed === undefined) problems.push(`${name} is not in the DESIGN.md table`);
    else if (listed !== hex)
      problems.push(`${name} is ${hex} in the file and ${listed} in the table`);
  }
  for (const name of table.keys())
    if (!file.has(name)) problems.push(`${name} is in the DESIGN.md table but not in the file`);
  return problems;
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
      expect(resolvedDecl(`color-${name}`)?.toUpperCase(), name).toBe(hex.toUpperCase());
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
      /neutral text `(#[0-9A-Fa-f]{6})`/.exec(section("Gap states", "###"))?.[1],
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

  it("is, with the front page's own colour file, the only file under web/src with a hex colour", () => {
    const offenders = walk(path.resolve(webRoot, "src"))
      .filter((f) => !HEX_FILES.includes(path.relative(webRoot, f).replaceAll("\\", "/")))
      .filter((f) => new RegExp(HEX.source).test(readFileSync(f, "utf8")))
      .map((f) => path.relative(webRoot, f));
    expect(offenders).toEqual([]);
  });

  it("keeps the front page's colours in front/theme.css, the same as DESIGN.md's table", () => {
    expect(frontThemeProblems(frontTheme, design)).toEqual([]);
  });

  it("fails the front theme check on a token missing from the table, one missing from the file, and a declaration that is not a colour", () => {
    const navy = hex("040713");
    const ink = hex("f3f7ff");
    const table = `| \`--navy\` | \`${navy}\` | ground |\n`;
    const good = `:root {\n  --navy: ${navy};\n}\n`;
    expect(frontThemeProblems(good, table)).toEqual([]);
    expect(frontThemeProblems(`:root {\n  --navy: ${navy};\n  --ink: ${ink};\n}\n`, table)).toEqual(
      ["--ink is not in the DESIGN.md table"],
    );
    expect(frontThemeProblems(good, `${table}| \`--ink\` | \`${ink}\` | text |\n`)).toEqual([
      "--ink is in the DESIGN.md table but not in the file",
    ]);
    expect(
      frontThemeProblems(`:root {\n  --navy: ${navy};\n  color-scheme: dark;\n}\n`, table),
    ).toEqual(["not a colour declaration: color-scheme: dark"]);
    expect(frontThemeProblems(`${good}a { color: red; }\n`, table)).toEqual([
      "not exactly one :root block",
    ]);
    const other = hex("040714");
    expect(frontThemeProblems(`:root {\n  --navy: ${other};\n}\n`, table)).toEqual([
      `--navy is ${other} in the file and ${navy} in the table`,
    ]);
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
      // better-mark and worse-mark are aliases of the pastel inks: the alias's resolved value counts
      expect(resolvedDecl(`color-${token}`)?.toUpperCase(), token).toBe(hex.toUpperCase());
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

// The three themes (02-spec-amendments sections 1.8 and 1.9.1): Light is the @theme block, Dark and
// Dim are the `:root[data-theme]` blocks, and the register's "Theme values" table carries all three.
describe("themes", () => {
  const BLACK = `#${"0".repeat(6)}`;
  type Theme = "light" | "dark" | "dim";
  const THEMES: Theme[] = ["light", "dark", "dim"];
  const ROLES = [
    "green",
    "green-soft",
    "grey",
    "red-soft",
    "red",
    "amber",
    "blue",
    "violet",
    "teal",
  ];
  const ROW =
    /^\|\s*`([a-z0-9_-]+)`\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*\|\s*`(#[0-9A-Fa-f]{6})`\s*\|/;

  const table = new Map<string, Record<Theme, string>>();
  for (const line of section("Theme values", "##").split("\n")) {
    const m = ROW.exec(line);
    if (m === null) continue;
    const token = need(m[1], "token");
    expect(table.has(token), `${token} listed twice in Theme values`).toBe(false);
    table.set(token, {
      light: need(m[2], "light").toLowerCase(),
      dark: need(m[3], "dark").toLowerCase(),
      dim: need(m[4], "dim").toLowerCase(),
    });
  }

  function blockOf(name: "dark" | "dim"): Map<string, string> {
    const m = new RegExp(`:root\\[data-theme="${name}"\\]\\s*\\{([^}]*)\\}`).exec(theme);
    const body = need(m?.[1], `the ${name} block`);
    return new Map(
      [...body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((d) => [
        need(d[1], "name"),
        need(d[2], "value").trim(),
      ]),
    );
  }
  const blocks = { dark: blockOf("dark"), dim: blockOf("dim") };

  // A block's value with a whole-value var(--x) chain followed through that block, then @theme.
  function inBlock(name: "dark" | "dim", prop: string): string | undefined {
    let value = blocks[name].get(prop);
    for (let hops = 0; hops < 8 && value !== undefined; hops++) {
      const next = /^var\((--[a-z0-9_-]+)\)$/.exec(value)?.[1];
      if (next === undefined) break;
      value = blocks[name].get(next) ?? declared(next.slice(2));
    }
    return value;
  }

  const hexOf = (token: string, t: Theme): string =>
    need(table.get(token)?.[t], `${token} in the Theme values table`);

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

  function atLeast(t: Theme, fg: string, bg: string, floor = 4.5): void {
    const value = ratio(hexOf(fg, t), hexOf(bg, t));
    expect(value, `${fg} on ${bg} in ${t}: ${value.toFixed(2)}`).toBeGreaterThanOrEqual(floor);
  }

  it("lists every pastel role, the two new surface and text tokens and the signal scales", () => {
    for (const role of ROLES) {
      expect(table.has(`pastel-${role}-fill`), `pastel-${role}-fill`).toBe(true);
      expect(table.has(`pastel-${role}-ink`), `pastel-${role}-ink`).toBe(true);
    }
    for (const token of ["surface-raised", "text-small-strong", "surface-card", "text-primary"]) {
      expect(table.has(token), token).toBe(true);
    }
    expect([...table.keys()].filter((t) => t.startsWith("scale-"))).toHaveLength(20);
  });

  it("declares each Light value in @theme as the register says", () => {
    for (const [token, values] of table) {
      expect(resolvedDecl(`color-${token}`)?.toLowerCase(), `${token} in light`).toBe(values.light);
    }
  });

  it.each(["dark", "dim"] as const)(
    "declares each %s value in its block as the register says",
    (name) => {
      for (const [token, values] of table) {
        expect(inBlock(name, `--color-${token}`)?.toLowerCase(), `${token} in ${name}`).toBe(
          values[name],
        );
      }
    },
  );

  it("draws no card shadow in Dark and Dim and two layers in Light", () => {
    for (const name of ["dark", "dim"] as const) {
      for (const prop of [
        "--shadow-card",
        "--shadow-card-hover",
        "--depth-card",
        "--depth-card-hover",
      ]) {
        expect(blocks[name].get(prop), `${prop} in ${name}`).toBe("none");
      }
    }
    expect(declared("shadow-card")).toBe("var(--depth-card)");
    expect(declared("shadow-card-hover")).toBe("var(--depth-card-hover)");
    const layers = need(/:root\s*\{[^}]*--depth-card:\s*([^;]+);/.exec(theme)?.[1], "depth-card");
    expect(layers.split("),").length).toBeGreaterThanOrEqual(2);
  });

  it("keeps color-scheme with the theme and sets no colour by prefers-color-scheme", () => {
    expect(/:root\s*\{[^}]*color-scheme:\s*light;/.test(theme)).toBe(true);
    for (const name of ["dark", "dim"]) {
      expect(theme, `${name} block`).toMatch(
        new RegExp(`:root\\[data-theme="${name}"\\]\\s*\\{\\s*color-scheme:\\s*dark;`),
      );
    }
    expect(theme).not.toMatch(/@media[^{]*prefers-color-scheme/);
  });

  it("aliases the link, the focus ring and the tab underline to the pastel blue ink (O-25)", () => {
    expect(declared("color-text-link")).toBe("var(--color-pastel-blue-ink)");
    expect(declared("color-focus")).toBe("var(--color-pastel-blue-ink)");
    expect(declared("border-color-fg-brand-primary_alt")).toBe("var(--color-pastel-blue-ink)");
    for (const name of ["dark", "dim"] as const) {
      expect(blocks[name].get("--color-text-link"), `text-link in ${name}`).toBe(
        "var(--color-pastel-blue-ink)",
      );
      expect(blocks[name].get("--color-focus"), `focus in ${name}`).toBe(
        "var(--color-pastel-blue-ink)",
      );
    }
    const cleanSheet = lf(readFileSync(path.join(here, "clean-sheet.css"), "utf8"));
    expect(cleanSheet).toMatch(/--cs-accent:\s*var\(--color-pastel-blue-ink\)/);
    for (const n of [
      "text-color-brand-tertiary",
      "text-color-fg-brand-primary",
      "text-color-fg-brand-secondary_alt",
      "text-decoration-color-fg-brand-secondary_alt",
    ]) {
      expect(declared(n), n).toBe("var(--color-text-link)");
      expect(resolvedDecl(n)?.toUpperCase(), n).toBe(
        resolvedDecl("color-text-link")?.toUpperCase(),
      );
      for (const name of ["dark", "dim"] as const) {
        // No per-theme override: the name follows --color-text-link, which each theme sets.
        expect(blocks[name].has(`--${n}`), `${n} in ${name}`).toBe(false);
      }
    }
    // The saturated action blue stays on primary-action backgrounds only.
    expect(declared("color-bg-brand-solid")).toBe("var(--color-action)");
  });

  it("aliases the trace and direction names to the pastel inks", () => {
    expect(declared("color-trace-gap")).toBe("var(--color-pastel-red-ink)");
    expect(declared("color-trace-limitation")).toBe("var(--color-pastel-amber-ink)");
    expect(declared("color-trace-note")).toBe("var(--color-pastel-blue-ink)");
    expect(declared("color-better-mark")).toBe("var(--color-pastel-green-ink)");
    expect(declared("color-worse-mark")).toBe("var(--color-pastel-red-ink)");
  });

  describe.each(THEMES)("contrast in %s", (t) => {
    it("keeps each pastel ink at 4.5:1 on its fill and on the card, raised and subtle grounds", () => {
      for (const role of ROLES) {
        atLeast(t, `pastel-${role}-ink`, `pastel-${role}-fill`);
        for (const ground of ["surface-card", "surface-raised", "surface-subtle"]) {
          atLeast(t, `pastel-${role}-ink`, ground);
        }
      }
    });

    it("keeps each text token at 4.5:1 on card, raised, subtle and canvas", () => {
      for (const text of [
        "text-primary",
        "text-secondary",
        "text-tertiary",
        "text-small-strong",
        "text-link",
        "text-disabled",
      ]) {
        for (const ground of [
          "surface-card",
          "surface-raised",
          "surface-subtle",
          "surface-canvas",
        ]) {
          atLeast(t, text, ground);
        }
      }
    });

    it("keeps the label on action, each status text on its fill and the focus ring legible", () => {
      atLeast(t, "text-on-action", "action");
      atLeast(t, "text-on-action", "action-hover");
      atLeast(t, "text-on-action", "action-pressed");
      atLeast(t, "text-on-action", "bg-error-solid");
      for (const status of ["success", "warning", "error", "info"]) {
        atLeast(t, `${status}-text`, `${status}-fill`);
        atLeast(t, `${status}-text`, "surface-card");
      }
      atLeast(t, "focus", "surface-card", 3);
      atLeast(t, "gap-text", "surface-card");
      atLeast(t, "text-link", "action-subtle");
    });

    it("keeps every chart series at 3:1 on the card (WCAG 1.4.11)", () => {
      for (const slot of ["1", "2", "3", "4", "5", "6", "other"]) {
        atLeast(t, `chart-${slot}`, "surface-card", 3);
      }
    });

    it("keeps the focus ring at 3:1 on every ground", () => {
      for (const ground of [
        "surface-canvas",
        "surface-card",
        "surface-raised",
        "surface-subtle",
        "surface-selected",
        "action-subtle",
      ]) {
        atLeast(t, "focus", ground, 3);
      }
    });

    it("keeps the first three chart series 1.5:1 apart in luminance", () => {
      for (const [a, b] of [
        ["1", "2"],
        ["1", "3"],
        ["2", "3"],
      ] as const) {
        const value = ratio(hexOf(`chart-${a}`, t), hexOf(`chart-${b}`, t));
        expect(
          value,
          `chart-${a} vs chart-${b} in ${t}: ${value.toFixed(2)}`,
        ).toBeGreaterThanOrEqual(1.5);
      }
    });

    it("takes the focus ring and the link from the pastel blue ink", () => {
      expect(hexOf("focus", t)).toBe(hexOf("pastel-blue-ink", t));
      expect(hexOf("text-link", t)).toBe(hexOf("pastel-blue-ink", t));
    });

    it("keeps text-primary at 4.5:1 on every scale step that carries text", () => {
      for (const token of table.keys()) {
        if (token.startsWith("scale-")) atLeast(t, "text-primary", token);
      }
    });

    it("keeps the better and worse marks at 3:1 on their ruled tints", () => {
      atLeast(t, "pastel-green-ink", "scale-better-2", 3);
      atLeast(t, "pastel-red-ink", "scale-worse-2", 3);
    });
  });

  it("makes small text near-black in Light, equal to text-tertiary in each theme", () => {
    expect(
      ratio(hexOf("text-tertiary", "light"), hexOf("surface-card", "light")),
    ).toBeGreaterThanOrEqual(12);
    for (const t of THEMES) expect(hexOf("text-small-strong", t)).toBe(hexOf("text-tertiary", t));
    expect(hexOf("surface-raised", "light")).toBe(hexOf("surface-card", "light"));
    for (const t of ["dark", "dim"] as const) {
      // lighter = further from black
      expect(
        ratio(hexOf("surface-raised", t), BLACK),
        `surface-raised is lighter than surface-card in ${t}`,
      ).toBeGreaterThan(ratio(hexOf("surface-card", t), BLACK));
    }
  });

  // The printable report paper stays Light in every theme (reportExport.css pins six tokens itself;
  // theme.css re-declares the rest, so nothing else takes a Dark or Dim value on the paper).
  describe("the export paper", () => {
    const decls = (body: string): Map<string, string> =>
      new Map(
        [...body.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([\w-]+)\s*:\s*([^;]+);/g)].map((d) => [
          need(d[1], "name"),
          need(d[2], "value").trim(),
        ]),
      );
    const exportCss = lf(
      readFileSync(
        path.resolve(webRoot, "src", "pages", "connected", "export", "reportExport.css"),
        "utf8",
      ),
    );
    const pinned = new Set(
      [
        ...decls(
          need(/\.report-export-paper\s*\{([^}]*)\}/.exec(exportCss)?.[1], "paper rule"),
        ).keys(),
      ].filter((n) => n.startsWith("--")),
    );
    const paperBody = need(
      /:root\[data-theme="dark"\]\s+\.report-export-paper\s*,\s*:root\[data-theme="dim"\]\s+\.report-export-paper\s*\{([^}]*)\}/.exec(
        theme,
      )?.[1],
      "the paper block in theme.css",
    );
    const paper = decls(paperBody);
    // Every top-level `:root { … }` rule of a sheet, merged (a later rule wins, as in the cascade).
    const rootRules = (css: string, what: string): Map<string, string> => {
      const bodies = [...css.matchAll(/(?:^|\n):root\s*\{([^}]*)\}/g)].map((m) => need(m[1], what));
      expect(bodies.length, `${what}: at least one top-level :root rule`).toBeGreaterThan(0);
      return new Map(bodies.flatMap((b) => [...decls(b)]));
    };
    const rootBody = rootRules(theme, "theme.css :root rules");
    const settle = (start: string | undefined, look: (n: string) => string | undefined): string => {
      let value = start;
      for (let hops = 0; hops < 8 && value !== undefined; hops++) {
        const next = /^var\((--[a-z0-9_-]+)\)$/.exec(value)?.[1];
        if (next === undefined) break;
        value = look(next);
      }
      return need(value, "a resolved value");
    };

    // Properties declared on :root with a var() to a themed property are settled on <html>, so the
    // paper must re-declare them too: the dependants of the dark-block names and of the pinned ones.
    const sheetRoot = rootRules(
      lf(readFileSync(path.join(here, "clean-sheet.css"), "utf8")),
      "clean-sheet.css :root rules",
    );
    const atThemeBody = decls(need(/@theme \{([\s\S]*?)\n\}\n/.exec(theme)?.[1], "@theme body"));
    const lightSource = new Map<string, string>([...atThemeBody, ...rootBody, ...sheetRoot]);
    function dependants(seeds: Set<string>): Set<string> {
      const found = new Set(seeds);
      for (let grew = true; grew;) {
        grew = false;
        for (const [name, value] of lightSource) {
          if (found.has(name) || !name.startsWith("--")) continue;
          // var(--x) and var(--x, fallback) both depend on --x
          if ([...found].some((n) => new RegExp(`var\\(${n}[,)]`).test(value))) {
            found.add(name);
            grew = true;
          }
        }
      }
      return found;
    }

    it.each(["dark", "dim"] as const)(
      "re-declares what the %s block sets and what depends on it, as Light",
      (name) => {
        const seeds = new Set([...blocks[name].keys(), ...pinned]);
        const expected = [...dependants(seeds)].filter((n) => !pinned.has(n)).sort();
        const own = [...paper.keys()].filter((n) => n.startsWith("--")).sort();
        expect(
          own,
          `custom properties on the paper vs the ${name} block and its dependants`,
        ).toEqual(expected);
        expect(paper.get("color-scheme")).toBe("light");
        for (const prop of expected) {
          expect(
            settle(paper.get(prop), (n) => paper.get(n) ?? lightSource.get(n)),
            `${prop} on the paper`,
          ).toBe(settle(lightSource.get(prop), (n) => lightSource.get(n)));
        }
      },
    );
  });

  // Accent as text (--cs-accent): action stays the primary-action background under white text, so in
  // Dark and Dim the text role of the clean sheet's accent follows text-link.
  describe("the clean sheet's accent as text", () => {
    const sheet = lf(readFileSync(path.join(here, "clean-sheet.css"), "utf8"));
    const body = (css: string): Map<string, string> =>
      new Map(
        [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(
          (d) => [need(d[1], "name"), need(d[2], "value").trim()] as const,
        ),
      );
    // Declarations of every rule whose selector list holds the theme's attribute selector.
    const sheetTheme = (name: "dark" | "dim"): Map<string, string> =>
      new Map(
        [...sheet.matchAll(/((?::root\[data-theme="[a-z]+"\]\s*,?\s*)+)\{([^}]*)\}/g)]
          .filter((m) => need(m[1], "selectors").includes(`[data-theme="${name}"]`))
          .flatMap((m) => [...body(need(m[2], "rule"))]),
      );
    const sheetRootRules = body(need(/(?:^|\n):root\s*\{([^}]*)\}/.exec(sheet)?.[1], "sheet root"));
    const themeRoot = body(need(/\n:root \{([^}]*)\}/.exec(theme)?.[1], "theme root"));
    const atTheme = body(need(/@theme \{([\s\S]*?)\n\}\n/.exec(theme)?.[1], "@theme"));

    function hexIn(t: Theme, name: string): string {
      const scopes: Map<string, string>[] =
        t === "light"
          ? [sheetRootRules, themeRoot, atTheme]
          : [sheetTheme(t), blocks[t], sheetRootRules, themeRoot, atTheme];
      let value: string | undefined = `var(${name})`;
      for (let hops = 0; hops < 10; hops++) {
        const ref = /^var\((--[\w-]+)\)$/.exec(value);
        if (ref === null) break;
        value = scopes.map((m) => m.get(ref[1] ?? "")).find((v) => v !== undefined);
        if (value === undefined) throw new Error(`${name} does not resolve in ${t}`);
      }
      return need(/^#[0-9a-f]{6}$/i.exec(value)?.[0], `${name} in ${t} as a hex`).toLowerCase();
    }

    it.each(THEMES)("reads --cs-accent at 4.5:1 on the clean sheet grounds in %s", (t) => {
      for (const ground of [
        "--cs-accent-soft",
        "--cs-surface",
        "--cs-canvas",
        "--cs-surface-muted",
      ]) {
        const value = ratio(hexIn(t, "--cs-accent"), hexIn(t, ground));
        expect(
          value,
          `--cs-accent on ${ground} in ${t}: ${value.toFixed(2)}`,
        ).toBeGreaterThanOrEqual(4.5);
      }
    });

    // Brand text roles (Untitled-UI aliases): they pointed at action / action-hover, which draw below
    // 4.5:1 on the dark grounds, so in Dark and Dim they follow the link blue.
    const BRAND_TEXT = [
      "--text-color-fg-brand-primary",
      "--text-color-brand-tertiary",
      "--text-color-fg-brand-secondary_alt",
      "--text-color-brand-secondary_hover",
      "--text-color-fg-brand-secondary_hover",
      "--text-color-featured-icon-light-fg-brand",
    ];
    it.each(THEMES)("reads the brand badge text at 4.5:1 on its ground in %s", (t) => {
      for (const fg of ["--text-color-utility-brand-700", "--text-color-utility-brand-500"]) {
        const value = ratio(hexIn(t, fg), hexIn(t, "--background-color-utility-brand-50"));
        expect(
          value,
          `${fg} on utility-brand-50 in ${t}: ${value.toFixed(2)}`,
        ).toBeGreaterThanOrEqual(4.5);
      }
    });
    it.each(THEMES)("reads the brand text roles at 4.5:1 on the surfaces in %s", (t) => {
      for (const fg of BRAND_TEXT) {
        for (const ground of [
          "--color-surface-card",
          "--color-surface-raised",
          "--color-surface-subtle",
        ]) {
          const value = ratio(hexIn(t, fg), hexIn(t, ground));
          expect(value, `${fg} on ${ground} in ${t}: ${value.toFixed(2)}`).toBeGreaterThanOrEqual(
            4.5,
          );
        }
      }
    });
    it.each(THEMES)("reads the selected-tab underline and mark at 3:1 on the card in %s", (t) => {
      for (const mark of [
        "--border-color-fg-brand-primary_alt",
        "--text-decoration-color-fg-brand-secondary_alt",
      ]) {
        const value = ratio(hexIn(t, mark), hexIn(t, "--color-surface-card"));
        expect(value, `${mark} on card in ${t}: ${value.toFixed(2)}`).toBeGreaterThanOrEqual(3);
      }
    });

    it.each(THEMES)("keeps text-on-action at 4.5:1 on the action colour in %s", (t) => {
      const value = ratio(hexIn(t, "--color-text-on-action"), hexIn(t, "--color-action"));
      expect(value, `text-on-action on action in ${t}: ${value.toFixed(2)}`).toBeGreaterThanOrEqual(
        4.5,
      );
    });
  });
});
