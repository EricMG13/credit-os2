// Save HTML: the pristine document, as it was before React drew into it, with the analyst's state
// written into its own JSON script. The run's data script is never touched.
import type { AnalystState } from "../types";

const ANALYST_SCHEMA_VERSION = "credit-snapshot-analyst/1";
export const CONNECTED_SNAPSHOT_ID = "credit-snapshot-connected";
const EDITION_BASELINE = "data-edition-baseline";
// Keep in step with STANDALONE_CSP in credit_snapshot_html.py.
const STANDALONE_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; " +
  "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'";

const SCRIPT_UNSAFE = /[<>&\u2028\u2029]/g;

// JSON that cannot end, or open a comment in, the <script> element that holds it.
export function safeJsonForScriptTag(value: unknown): string {
  // JSON would write NaN and the infinities as null, which reads back as a missing figure.
  const json = JSON.stringify(value, (_key, item: unknown) => {
    if (typeof item === "number" && !Number.isFinite(item)) {
      throw new RangeError(`${String(item)} has no JSON form`);
    }
    return item;
  }) as string | undefined;
  if (json === undefined) throw new TypeError("The value has no JSON form");
  return json.replace(
    SCRIPT_UNSAFE,
    (char) => `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`,
  );
}

const MAX_SLUG = 80;

export function sanitizeSlug(value: string): string {
  const slug = value
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .join("-")
    .slice(0, MAX_SLUG)
    .replace(/-$/, "");
  return slug || "issuer";
}

function required(doc: Document, id: string): HTMLElement {
  const element = doc.getElementById(id);
  if (element === null) throw new Error(`The document has no #${id} element`);
  return element;
}

function requiredJsonScript(doc: Document, id: string): HTMLScriptElement {
  const element = required(doc, id);
  if (
    element.tagName !== "SCRIPT" ||
    element.getAttribute("type")?.toLowerCase() !== "application/json"
  ) {
    throw new Error(`#${id} is not an application/json script`);
  }
  return element as HTMLScriptElement;
}

function analystFields(state: AnalystState | null, asOf: string) {
  const emptyCase = { deltas: {}, cashSweep: false };
  return {
    thesis: state?.thesis ?? "",
    analystName: state?.analystName ?? "",
    reviewDate: state?.reviewDate ?? asOf,
    portfolios: state?.portfolios ?? {},
    inputs: state?.inputs ?? {},
    evMultiple: state?.evMultiple ?? null,
    equityValue: state?.equityValue ?? null,
    assumptions: state?.assumptions ?? { base: emptyCase, downside: emptyCase },
    manualOverrides: state?.manualOverrides ?? {},
    checkpoints: state?.checkpoints,
  };
}

export function analystSignature(state: AnalystState | null, asOf: string): string {
  const json = JSON.stringify(
    { ...analystFields(state, asOf), checkpoints: state?.checkpoints ?? [] },
    (_key, value: unknown): unknown => {
      if (typeof value !== "object" || value === null || Array.isArray(value)) return value;
      const fields = value as Record<string, unknown>;
      const keys = Object.keys(fields).sort();
      return Object.fromEntries(keys.map((key) => [key, fields[key]]));
    },
  );
  // This checksum drives an informational label without retaining a second copy of the edits.
  let checksum = 0xcbf29ce484222325n;
  for (let i = 0; i < json.length; i += 1) {
    checksum = BigInt.asUintN(64, (checksum ^ BigInt(json.charCodeAt(i))) * 0x100000001b3n);
  }
  return checksum.toString(16).padStart(16, "0");
}

export function publishedAnalystBaseline(
  doc: Document,
  saved: AnalystState | null,
  asOf: string,
): string | null {
  if (doc.querySelector(".snapshot-edition") === null) return null;
  return (
    doc.getElementById("credit-snapshot-analyst")?.getAttribute(EDITION_BASELINE) ??
    analystSignature(saved, asOf)
  );
}

export function buildFinalizedHtml(
  pristineDocHtml: string,
  analystState: AnalystState,
  asOf = "",
): string {
  const doc = new DOMParser().parseFromString(pristineDocHtml, "text/html");
  requiredJsonScript(doc, "credit-snapshot-data");
  const analyst = requiredJsonScript(doc, "credit-snapshot-analyst");
  if (doc.querySelector(".snapshot-edition") !== null && !analyst.hasAttribute(EDITION_BASELINE)) {
    const published = JSON.parse(analyst.textContent) as AnalystState;
    analyst.setAttribute(EDITION_BASELINE, analystSignature(published, asOf));
  }
  analyst.textContent = safeJsonForScriptTag({
    ...analystFields(analystState, asOf),
    schema: ANALYST_SCHEMA_VERSION,
    initialMode: "reader",
  });
  for (const element of doc.querySelectorAll(`#${CONNECTED_SNAPSHOT_ID}`)) element.remove();
  for (const element of doc.querySelectorAll("[nonce]")) element.removeAttribute("nonce");
  const policies = doc.querySelectorAll('meta[http-equiv="content-security-policy" i]');
  if (policies.length === 0) {
    const policy = doc.createElement("meta");
    policy.httpEquiv = "Content-Security-Policy";
    policy.content = STANDALONE_CSP;
    doc.head.prepend(policy);
  } else {
    for (const policy of policies) policy.setAttribute("content", STANDALONE_CSP);
  }
  required(doc, "root").textContent = "";
  return `<!doctype html>\n${doc.documentElement.outerHTML}`;
}

export function isIsoDate(value: string): boolean {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (match === null) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  return (
    date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day
  );
}

function fileName(issuerSlug: string, asOf: string): string {
  const named = /[a-z0-9]/i.test(issuerSlug) && isIsoDate(asOf);
  return named
    ? `${sanitizeSlug(issuerSlug)}-credit-snapshot-${asOf}.html`
    : "credit-snapshot.html";
}

export function triggerDownload(
  content: string | readonly string[],
  mimeType: string,
  name: string,
): string {
  const parts = typeof content === "string" ? [content] : [...content];
  const url = URL.createObjectURL(new Blob(parts, { type: mimeType }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  try {
    document.body.append(link);
    link.click();
  } finally {
    link.remove();
    URL.revokeObjectURL(url);
  }
  return name;
}

export function downloadFinalizedHtml(
  pristineDocHtml: string,
  analystState: AnalystState,
  issuerSlug: string,
  asOf: string,
): string {
  const html = buildFinalizedHtml(pristineDocHtml, analystState, asOf);
  return triggerDownload(html, "text/html;charset=utf-8", fileName(issuerSlug, asOf));
}
