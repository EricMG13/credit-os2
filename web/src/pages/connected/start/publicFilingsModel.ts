import type { PublicAsk, PublicDocuments, PublicFiling, PublicFilings } from "../api";

/** Which of the registrant's filings the list shows. */
export type FilingFilter = "suggested" | "all" | "debt";

/** A filing's key in the selection. */
export const filingKey = (accession: string) => `f:${accession}`;
/** One document's key in the selection and in the outcomes. */
export const documentKey = (accession: string, document: string) => `d:${accession}/${document}`;

type DocumentsState =
  | { state: "loading" }
  | { state: "loaded"; listing: PublicDocuments }
  | { state: "failed"; problem: string };

/** A file the draft holds because it was fetched from the SEC: its stored name and filing date. */
export type Held = { name: string; filed: string };

/** The fetched files the draft holds that were filed after the as-of date, in the given order. */
export function filedAfter(held: readonly Held[], asOf: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(asOf) ? held.filter((file) => file.filed > asOf) : [];
}

/** The words after an Add: how many documents were added and how many were not. */
export function addedWords(added: number, missed: number) {
  const noun = (count: number) => (count === 1 ? "document" : "documents");
  if (missed === 0) return `${String(added)} ${noun(added)} added.`;
  if (added === 0) return `No document was added; ${String(missed)} could not be fetched.`;
  return `${String(added)} ${noun(added)} added; ${String(missed)} could not be fetched.`;
}

/** A filing row's words: its form, its filing date and the period it covers. */
export function filingWords(row: Pick<PublicFiling, "form" | "filed" | "period">) {
  const period = row.period && row.period !== row.filed ? ` · period to ${row.period}` : "";
  return `${row.form} · filed ${row.filed}${period}`;
}

/** The rows the chosen filter shows; a selected row stays in view whatever the filter. */
export function shownRows(
  listing: PublicFilings,
  filter: FilingFilter,
  selected: ReadonlySet<string>,
) {
  if (filter === "all") return listing.rows;
  return listing.rows.filter(
    (row) =>
      selected.has(filingKey(row.accession)) ||
      (filter === "suggested" ? row.preselected : row.agreements),
  );
}

/**
 * What the selection asks the service to fetch, in list order: a selected filing's own document,
 * or for an earnings 8-K its release (EX-99.1) from its listed documents; then every document
 * selected on its own. `waiting` names the earnings filings whose documents are not listed yet,
 * `without` those whose listed documents hold no release.
 */
export function asksFor(
  listing: PublicFilings,
  selected: ReadonlySet<string>,
  documents: Readonly<Record<string, DocumentsState>>,
) {
  const asks: PublicAsk[] = [];
  const waiting: string[] = [];
  const without: string[] = [];
  const seen = new Set<string>();
  const ask = (accession: string, document: string) => {
    const key = documentKey(accession, document);
    if (seen.has(key)) return;
    seen.add(key);
    asks.push({ cik: listing.cik, accession, document, as_of: listing.as_of });
  };
  for (const row of listing.rows) {
    const held = documents[row.accession];
    const listed = held?.state === "loaded" ? held.listing.documents : undefined;
    if (selected.has(filingKey(row.accession))) {
      if (!row.release) {
        if (row.document) ask(row.accession, row.document);
      } else if (listed) {
        const releases = listed.filter((item) => item.release);
        if (releases.length === 0) without.push(row.accession);
        for (const doc of releases) ask(row.accession, doc.document);
      } else {
        waiting.push(row.accession);
      }
    }
    for (const doc of listed ?? []) {
      if (selected.has(documentKey(row.accession, doc.document))) ask(row.accession, doc.document);
    }
  }
  return { asks, waiting, without };
}

/**
 * The selection without what was added: each document added, and each filing whose own document,
 * or for an earnings 8-K one of its releases, was added.
 */
export function withoutAdded(
  selected: ReadonlySet<string>,
  listing: PublicFilings,
  documents: Readonly<Record<string, DocumentsState>>,
  added: ReadonlySet<string>,
) {
  const next = new Set([...selected].filter((key) => !added.has(key)));
  for (const row of listing.rows) {
    const held = documents[row.accession];
    const releases =
      row.release && held?.state === "loaded"
        ? held.listing.documents.filter((doc) => doc.release).map((doc) => doc.document)
        : [];
    const own = row.release ? releases : [row.document];
    if (own.some((document) => added.has(documentKey(row.accession, document))))
      next.delete(filingKey(row.accession));
  }
  return next;
}

/** The selection a listing starts with: its preselected filings. */
export function startingSelection(listing: PublicFilings) {
  return new Set(
    listing.rows.filter((row) => row.preselected).map((row) => filingKey(row.accession)),
  );
}
