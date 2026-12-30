import { afterEach, describe, expect, it, vi } from "vitest";
import type { AnalystState } from "../types";
import {
  analystSignature,
  buildFinalizedHtml,
  downloadFinalizedHtml,
  isIsoDate,
  publishedAnalystBaseline,
  safeJsonForScriptTag,
  sanitizeSlug,
} from "./saveFinalizedHtml";

const ATTACK = "</script><script>alert(1)</script><!-- a & b \u2028 \u2029";
const DATA = String.raw`{"schema":"credit-snapshot-html/1","meta":{"issuer":"A \u003c/script\u003e \u0026 B"}}`;
const PRISTINE =
  '<!doctype html>\n<html lang="en"><head><title>t</title></head><body>' +
  '<div id="root"></div>' +
  `<script id="credit-snapshot-data" type="application/json">${DATA}</script>` +
  '<script id="credit-snapshot-analyst" type="application/json">{}</script>' +
  "</body></html>";

const CASE = { deltas: {}, cashSweep: false };
const state: AnalystState = {
  schema: "credit-snapshot-analyst/1",
  initialMode: "edit",
  thesis: ATTACK,
  analystName: "",
  reviewDate: "",
  portfolios: { clo: { view: "MW", confirmed: true } },
  inputs: {},
  evMultiple: 10.5,
  equityValue: null,
  assumptions: { base: CASE, downside: { deltas: { ebitdaMarginPp: [-2] }, cashSweep: false } },
  manualOverrides: {},
};

function scriptText(html: string, id: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const text = doc.getElementById(id)?.textContent;
  if (text === undefined) throw new Error(`no ${id}`);
  return text;
}

describe("safeJsonForScriptTag", () => {
  it("writes no character that can end or reopen the script, and parses back", () => {
    const json = safeJsonForScriptTag({ text: ATTACK });
    expect(json).not.toMatch(/[<>&\u2028\u2029]/);
    expect(json).toContain(String.raw`\u003c/script\u003e`);
    expect(json).toContain(String.raw`\u2028`);
    expect(JSON.parse(json)).toEqual({ text: ATTACK });
  });

  it.each([Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY])(
    "refuses %s rather than writing null",
    (value) => {
      expect(() => safeJsonForScriptTag({ equityValue: value })).toThrow(RangeError);
    },
  );

  it("refuses a value that has no JSON form", () => {
    expect(() => safeJsonForScriptTag(undefined)).toThrow(TypeError);
  });
});

describe("sanitizeSlug", () => {
  it.each([
    ["Northbridge Energy", "northbridge-energy"],
    ["../..\\A  B!", "a-b"],
    ["é中", "issuer"],
    ["", "issuer"],
  ])("%s", (value, expected) => {
    expect(sanitizeSlug(value)).toBe(expected);
  });

  it("caps a slug at 80 characters with no trailing hyphen", () => {
    expect(sanitizeSlug("a".repeat(100))).toBe("a".repeat(80));
    expect(sanitizeSlug(`${"a".repeat(79)} bcd`)).toBe("a".repeat(79));
  });
});

describe("isIsoDate", () => {
  it.each([
    ["2026-10-15", true],
    ["2024-02-29", true],
    ["2026-02-29", false],
    ["2026-13-01", false],
    ["15/10/2026", false],
    ["2026-10-15 ", false],
    ["", false],
  ])("%j -> %s", (value, expected) => {
    expect(isIsoDate(value)).toBe(expected);
  });
});

describe("buildFinalizedHtml", () => {
  it("saves the analyst state, in reader mode, with an empty root", () => {
    const html = buildFinalizedHtml(PRISTINE, state);
    expect(html.startsWith("<!doctype html>\n<html")).toBe(true);
    expect(html).not.toContain("<script>alert(1)");
    const doc = new DOMParser().parseFromString(html, "text/html");
    expect(doc.querySelectorAll("script")).toHaveLength(2);
    expect(doc.getElementById("root")?.childNodes).toHaveLength(0);
    expect(JSON.parse(scriptText(html, "credit-snapshot-analyst"))).toEqual({
      ...state,
      initialMode: "reader",
    });
  });

  it("empties a root that holds a rendered page", () => {
    const mounted = PRISTINE.replace('<div id="root">', '<div id="root"><h1>drawn</h1>');
    expect(buildFinalizedHtml(mounted, state)).toContain('<div id="root"></div>');
  });

  it("keeps the run data byte-identical over three save and reopen rounds", () => {
    let html = PRISTINE;
    const saved: string[] = [];
    for (let round = 0; round < 3; round++) {
      const reopened =
        round === 0
          ? state
          : (JSON.parse(scriptText(html, "credit-snapshot-analyst")) as AnalystState);
      html = buildFinalizedHtml(html, reopened);
      saved.push(html);
      expect(scriptText(html, "credit-snapshot-data")).toBe(DATA);
      expect(html).toContain(`type="application/json">${DATA}</script>`);
    }
    expect(saved[1]).toBe(saved[0]);
    expect(saved[2]).toBe(saved[0]);
  });

  it("strips the connected shell across three portable saves while retaining the edition", () => {
    const policy =
      "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
      "font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'";
    const published = { ...state, thesis: "Published thesis" };
    const analystTag = '<script id="credit-snapshot-analyst" type="application/json">';
    const edition =
      '<header class="snapshot-edition" nonce="sample-nonce">v2, Pat Analyst, 2026-12-01</header>';
    let html = PRISTINE.replace(
      "<head>",
      '<head><meta http-equiv="Content-Security-Policy" content="connect-src \'self\'">' +
        '<style nonce="sample-nonce">body { margin: 0 }</style>',
    )
      .replace("<body>", `<body>${edition}`)
      .replace(`${analystTag}{}`, `${analystTag}${safeJsonForScriptTag(published)}`)
      .replace(
        "</body>",
        '<script id="credit-snapshot-connected" type="application/json" nonce="sample-nonce">' +
          '{"csrfToken":"sample-csrf"}</script>' +
          '<script nonce="sample-nonce">void 0;</script></body>',
      );
    let edits = state;
    const saved: string[] = [];
    for (let round = 0; round < 3; round++) {
      html = buildFinalizedHtml(html, edits);
      saved.push(html);
      const doc = new DOMParser().parseFromString(html, "text/html");
      expect(doc.getElementById("credit-snapshot-connected")).toBeNull();
      expect(doc.querySelectorAll("[nonce]")).toHaveLength(0);
      expect(
        doc.querySelector('meta[http-equiv="Content-Security-Policy"]')?.getAttribute("content"),
      ).toBe(policy);
      expect(doc.querySelectorAll("script")).toHaveLength(3);
      expect(doc.querySelector(".snapshot-edition")?.textContent).toBe(
        "v2, Pat Analyst, 2026-12-01",
      );
      expect(html).not.toContain("sample-csrf");
      expect(html).not.toContain("Published thesis");
      expect(scriptText(html, "credit-snapshot-data")).toBe(DATA);
      edits = JSON.parse(scriptText(html, "credit-snapshot-analyst")) as AnalystState;
      expect(publishedAnalystBaseline(doc, edits, "")).toBe(analystSignature(published, ""));
      expect(publishedAnalystBaseline(doc, edits, "")).not.toBe(analystSignature(edits, ""));
    }
    expect(saved).toEqual([saved[0], saved[0], saved[0]]);
  });

  it.each(["credit-snapshot-data", "credit-snapshot-analyst", "root"])(
    "throws when #%s is missing",
    (id) => {
      const broken = PRISTINE.replace(`id="${id}"`, 'id="other"');
      expect(() => buildFinalizedHtml(broken, state)).toThrow(id);
    },
  );
});

describe("buildFinalizedHtml script checks", () => {
  const ANALYST = '<script id="credit-snapshot-analyst" type="application/json">{}</script>';

  it.each([
    ["a div", '<div id="credit-snapshot-analyst"></div>'],
    ["an untyped script", '<script id="credit-snapshot-analyst">{}</script>'],
  ])("refuses %s as the analyst script", (_, replacement) => {
    const broken = PRISTINE.replace(ANALYST, replacement);
    expect(() => buildFinalizedHtml(broken, state)).toThrow("credit-snapshot-analyst");
  });

  it("refuses run data that is not a JSON script", () => {
    const broken = PRISTINE.replace(
      'id="credit-snapshot-data" type="application/json"',
      'id="credit-snapshot-data" type="text/plain"',
    );
    expect(() => buildFinalizedHtml(broken, state)).toThrow("credit-snapshot-data");
  });
});

describe("downloadFinalizedHtml", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function capture() {
    const blobs: Blob[] = [];
    const clicked: { download: string; href: string }[] = [];
    const revoke = vi.fn();
    vi.stubGlobal(
      "URL",
      Object.assign(class extends URL {}, {
        createObjectURL: (blob: Blob) => {
          blobs.push(blob);
          return "blob:test";
        },
        revokeObjectURL: revoke,
      }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push({ download: this.download, href: this.href });
    });
    return { blobs, clicked, revoke };
  }

  it("downloads the saved document under the issuer and date", () => {
    const { blobs, clicked, revoke } = capture();
    const name = downloadFinalizedHtml(PRISTINE, state, "Northbridge Energy", "2026-10-15");
    expect(name).toBe("northbridge-energy-credit-snapshot-2026-10-15.html");
    expect(clicked).toEqual([{ download: name, href: "blob:test" }]);
    expect(blobs[0]?.type).toBe("text/html;charset=utf-8");
    expect(blobs[0]?.size).toBe(new Blob([buildFinalizedHtml(PRISTINE, state)]).size);
    expect(revoke).toHaveBeenCalledWith("blob:test");
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it("names the file <slug>-credit-snapshot-<as_of>.html per ICS-6", () => {
    capture();
    expect(downloadFinalizedHtml(PRISTINE, state, "acme-corp", "2026-11-30")).toBe(
      "acme-corp-credit-snapshot-2026-11-30.html",
    );
  });

  it.each([
    ["acme-corp", "2026-02-30"],
    ["---", "2026-11-30"],
  ])("falls back to the plain name for slug %j and impossible date or slug %j", (slug, asOf) => {
    capture();
    expect(downloadFinalizedHtml(PRISTINE, state, slug, asOf)).toBe("credit-snapshot.html");
  });

  it("removes the link and releases the URL when the click fails", () => {
    const { revoke } = capture();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => downloadFinalizedHtml(PRISTINE, state, "a", "2026-10-15")).toThrow("blocked");
    expect(revoke).toHaveBeenCalledWith("blob:test");
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it("releases the URL even if appending the anchor element throws", () => {
    const { revoke } = capture();
    vi.spyOn(document.body, "append").mockImplementation(() => {
      throw new Error("append blocked");
    });
    expect(() => downloadFinalizedHtml(PRISTINE, state, "a", "2026-10-15")).toThrow(
      "append blocked",
    );
    expect(revoke).toHaveBeenCalledWith("blob:test");
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it.each([
    ["northbridge", "15/10/2026"],
    ["northbridge", ""],
    ["中", "2026-10-15"],
  ])("falls back to the plain name for slug %j and date %j", (slug, asOf) => {
    capture();
    expect(downloadFinalizedHtml(PRISTINE, state, slug, asOf)).toBe("credit-snapshot.html");
  });
});
