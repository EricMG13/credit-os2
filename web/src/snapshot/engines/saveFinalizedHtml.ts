// Save HTML: the pristine document, as it was before React drew into it, with the analyst's state
// written into its own JSON script. The run's data script is never touched.
import type { AnalystState } from "../types";

const ANALYST_SCHEMA_VERSION = "credit-snapshot-analyst/1";

const SCRIPT_UNSAFE = /[<>&\u2028\u2029]/g;

// JSON that cannot end, or open a comment in, the <script> element that holds it.
export function safeJsonForScriptTag(value: unknown): string {
  const json = JSON.stringify(value) as string | undefined;
  if (json === undefined) throw new TypeError("The value has no JSON form");
  return json.replace(
    SCRIPT_UNSAFE,
    (char) => `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`,
  );
}

export function sanitizeSlug(value: string): string {
  const slug = value
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean)
    .join("-");
  return slug || "issuer";
}

function required(doc: Document, id: string): HTMLElement {
  const element = doc.getElementById(id);
  if (element === null) throw new Error(`The document has no #${id} element`);
  return element;
}

export function buildFinalizedHtml(pristineDocHtml: string, analystState: AnalystState): string {
  const doc = new DOMParser().parseFromString(pristineDocHtml, "text/html");
  required(doc, "credit-snapshot-analyst").textContent = safeJsonForScriptTag({
    ...analystState,
    schema: ANALYST_SCHEMA_VERSION,
    initialMode: "reader",
  });
  required(doc, "root").textContent = "";
  return `<!doctype html>\n${doc.documentElement.outerHTML}`;
}

function fileName(issuerSlug: string, asOf: string): string {
  const named = /[a-z0-9]/i.test(issuerSlug) && /^\d{4}-\d{2}-\d{2}$/.test(asOf);
  return named
    ? `credit-snapshot-${sanitizeSlug(issuerSlug)}-${asOf}.html`
    : "credit-snapshot.html";
}

export function downloadFinalizedHtml(
  pristineDocHtml: string,
  analystState: AnalystState,
  issuerSlug: string,
  asOf: string,
): string {
  const html = buildFinalizedHtml(pristineDocHtml, analystState);
  const name = fileName(issuerSlug, asOf);
  const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return name;
}
