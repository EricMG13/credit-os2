import { useCallback, useEffect, useRef, useState } from "react";
import {
  getPublicDocuments,
  getPublicFilings,
  getPublicStatus,
  searchPublicFilers,
  type PublicAsk,
  type PublicDocuments,
  type PublicFiling,
  type PublicFilings,
  type PublicMatch,
  type PublicStatus,
} from "../api";
import { asSentence, errorText } from "../useResource";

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

/** What became of one requested document: its stored name, or why it was not fetched. */
export type Outcome = { name: string } | { problem: string };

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

export type PublicFilingsView = {
  /** Whether the analyst opened the panel; nothing is asked of the service before. */
  open: boolean;
  /** The fetched files the draft holds now; an outcome naming another file is not drawn. */
  held: readonly Held[];
  openPanel: () => void;
  status?: PublicStatus;
  asOf: string;
  query: string;
  changeQuery: (text: string) => void;
  matches?: readonly PublicMatch[];
  registrant?: PublicMatch;
  listing?: PublicFilings;
  filter: FilingFilter;
  changeFilter: (filter: FilingFilter) => void;
  selected: ReadonlySet<string>;
  toggle: (key: string, on: boolean) => void;
  documents: Readonly<Record<string, DocumentsState>>;
  /** The filings whose documents the analyst asked to see. */
  expanded: ReadonlySet<string>;
  toggleDocuments: (accession: string) => void;
  /** What is being asked of the service, in words; "" when nothing. */
  working: string;
  /** Why the last action failed, as a sentence; "" when it did not. */
  problem: string;
  progress?: { done: number; total: number };
  outcomes: Readonly<Record<string, Outcome>>;
  /** What the last Add did, in words; "" before any. */
  result: string;
  search: () => void;
  choose: (match: PublicMatch) => void;
  changeRegistrant: () => void;
  reset: () => void;
  add: () => void;
  /** Another action of the form is running: nothing here may start. */
  busy: boolean;
};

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

const failed = (what: string, failure: unknown) =>
  `${what} ${asSentence(errorText(failure))}`.trim();

function dropLoading(previous: Record<string, DocumentsState>): Record<string, DocumentsState> {
  const entries = Object.entries(previous);
  if (entries.every(([, value]) => value.state !== "loading")) return previous;
  return Object.fromEntries(entries.filter(([, value]) => value.state !== "loading"));
}

/**
 * The Documents step's SEC filings: find the registrant, list its filings up to the as-of date,
 * choose filings or single documents, and fetch them into the draft. `fetchAll` is the form's
 * own: it opens the draft, fetches each document in turn, reports each outcome and reads the
 * documents again. Nothing is asked of the service until the analyst opens the panel.
 */
export function usePublicFilings({
  asOf,
  busy,
  held = [],
  fetchAll,
}: {
  asOf: string;
  busy: boolean;
  /** The fetched files the draft holds (the form's own record). */
  held?: readonly Held[];
  /** Fetches the documents into the draft; false when it did not run (another action held the
   * form). */
  fetchAll: (
    asks: readonly PublicAsk[],
    report: (ask: PublicAsk, outcome: Outcome) => void,
  ) => Promise<boolean>;
}): PublicFilingsView {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<PublicStatus>();
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<PublicMatch[]>();
  const [registrant, setRegistrant] = useState<PublicMatch>();
  const [chooseEpoch, setChooseEpoch] = useState(0);
  const [listing, setListing] = useState<PublicFilings>();
  const [filter, setFilter] = useState<FilingFilter>("suggested");
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [documents, setDocuments] = useState<Record<string, DocumentsState>>({});
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [working, setWorking] = useState("");
  const [problem, setProblem] = useState("");
  const [progress, setProgress] = useState<{ done: number; total: number }>();
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({});
  const [result, setResult] = useState("");
  const listed = useRef("");
  const selectionGeneration = useRef(0);
  const mountedRef = useRef(true);
  const searchControllerRef = useRef<AbortController | null>(null);
  const filingsControllerRef = useRef<AbortController | null>(null);
  const docControllersRef = useRef<Map<string, AbortController> | null>(null);

  const abortDocControllers = useCallback(() => {
    const docs = docControllersRef.current;
    if (!docs || docs.size === 0) return;
    const pendingDocs = [...docs.values()];
    docs.clear();
    for (const controller of pendingDocs) {
      controller.abort();
    }
  }, []);

  const abortPending = useCallback(
    (options?: { resetListed?: boolean }) => {
      selectionGeneration.current += 1;
      if (options?.resetListed) listed.current = "";
      const pendingSearch = searchControllerRef.current;
      searchControllerRef.current = null;
      const pendingFilings = filingsControllerRef.current;
      filingsControllerRef.current = null;
      abortDocControllers();
      pendingSearch?.abort();
      pendingFilings?.abort();
    },
    [abortDocControllers],
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortPending();
    };
  }, [abortPending]);

  useEffect(() => {
    if (!open || status) return;
    const controller = new AbortController();
    getPublicStatus(controller.signal).then(setStatus, (failure: unknown) => {
      if (!controller.signal.aborted)
        setStatus({
          available: false,
          message: failed("Whether filings can be fetched is not known.", failure),
        });
    });
    return () => {
      controller.abort();
    };
  }, [open, status]);

  const registrantCik = registrant?.cik;

  // A registrant's filings are listed for the as-of date shown; a new date lists them again.
  useEffect(() => {
    if (!registrantCik || !/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return;
    const wanted = `${registrantCik}/${asOf}/${String(chooseEpoch)}`;
    if (listed.current === wanted) return;
    abortPending();
    setDocuments(dropLoading);
    setProgress(undefined);
    listed.current = wanted;
    let current = true;
    const controller = new AbortController();
    filingsControllerRef.current = controller;
    setWorking("Listing the filings…");
    setProblem("");
    getPublicFilings(registrantCik, asOf, controller.signal).then(
      (got) => {
        if (filingsControllerRef.current === controller) filingsControllerRef.current = null;
        if (!current || controller.signal.aborted || !mountedRef.current) return;
        selectionGeneration.current += 1;
        abortDocControllers();
        setListing(got);
        setResult("");
        setSelected(startingSelection(got));
        setDocuments({});
        setExpanded(new Set());
        setOutcomes({});
        setWorking("");
      },
      (failure: unknown) => {
        if (filingsControllerRef.current === controller) filingsControllerRef.current = null;
        if (!current || controller.signal.aborted || !mountedRef.current) return;
        selectionGeneration.current += 1;
        abortDocControllers();
        listed.current = "";
        setListing(undefined);
        setSelected(new Set());
        setDocuments({});
        setExpanded(new Set());
        setOutcomes({});
        setWorking("");
        setProblem(failed("The filings could not be listed.", failure));
      },
    );
    return () => {
      current = false;
      // Drop every in-flight request (filings, search, documents) and clear transient state so
      // changing as-of (including valid -> invalid -> same valid) never leaves entries wedged.
      abortPending({ resetListed: true });
      setDocuments(dropLoading);
      setWorking("");
      setProgress(undefined);
    };
  }, [registrantCik, asOf, chooseEpoch, abortPending, abortDocControllers]);

  function search() {
    const text = query.trim();
    if (!text || working) return;
    const prior = searchControllerRef.current;
    const controller = new AbortController();
    searchControllerRef.current = controller;
    prior?.abort();
    const generation = selectionGeneration.current;
    setWorking("Searching…");
    setProblem("");
    searchPublicFilers(text, controller.signal).then(
      (got) => {
        if (searchControllerRef.current === controller) searchControllerRef.current = null;
        if (
          controller.signal.aborted ||
          generation !== selectionGeneration.current ||
          !mountedRef.current
        )
          return;
        setMatches(got.matches);
        setWorking("");
        if (got.matches.length === 0) setProblem(`No issuer matched “${text}”.`);
      },
      (failure: unknown) => {
        if (searchControllerRef.current === controller) searchControllerRef.current = null;
        if (
          controller.signal.aborted ||
          generation !== selectionGeneration.current ||
          !mountedRef.current
        )
          return;
        setWorking("");
        setProblem(failed("The search failed.", failure));
      },
    );
  }

  function choose(match: PublicMatch) {
    abortPending({ resetListed: true });
    setWorking("");
    setProgress(undefined);
    setRegistrant(match);
    setChooseEpoch((epoch) => epoch + 1);
    setMatches(undefined);
    setListing(undefined);
    setSelected(new Set());
    setDocuments({});
    setExpanded(new Set());
    setOutcomes({});
    setResult("");
    setProblem("");
    setFilter("suggested");
  }

  function changeRegistrant() {
    abortPending({ resetListed: true });
    setWorking("");
    setProgress(undefined);
    setRegistrant(undefined);
    setListing(undefined);
    setSelected(new Set());
    setDocuments({});
    setExpanded(new Set());
    setOutcomes({});
    setResult("");
    setProblem("");
  }

  async function loadDocuments(accession: string) {
    if (!listing) return undefined;
    const generation = selectionGeneration.current;
    const controllers = (docControllersRef.current ??= new Map<string, AbortController>());
    const prior = controllers.get(accession);
    const controller = new AbortController();
    controllers.set(accession, controller);
    prior?.abort();
    setDocuments((previous) => ({ ...previous, [accession]: { state: "loading" } }));
    try {
      const got = await getPublicDocuments(
        listing.cik,
        accession,
        listing.as_of,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        generation !== selectionGeneration.current ||
        !mountedRef.current
      )
        return undefined;
      setDocuments((previous) => ({ ...previous, [accession]: { state: "loaded", listing: got } }));
      return got;
    } catch (failure) {
      if (
        controller.signal.aborted ||
        generation !== selectionGeneration.current ||
        !mountedRef.current
      )
        return undefined;
      const said = failed("The documents could not be listed.", failure);
      setDocuments((previous) => ({
        ...previous,
        [accession]: { state: "failed", problem: said },
      }));
      return undefined;
    } finally {
      if (controllers.get(accession) === controller) controllers.delete(accession);
    }
  }

  function toggleDocuments(accession: string) {
    const opening = !expanded.has(accession);
    setExpanded((previous) => {
      const next = new Set(previous);
      if (opening) next.add(accession);
      else next.delete(accession);
      return next;
    });
    const loaded = documents[accession];
    if (!opening || loaded?.state === "loading" || loaded?.state === "loaded") return;
    void loadDocuments(accession);
  }

  async function addSelected() {
    if (!listing) return;
    const generation = selectionGeneration.current;
    const stale = () => generation !== selectionGeneration.current || !mountedRef.current;
    setProblem("");
    setResult("");
    setWorking("Listing the earnings releases…");
    let loaded = documents;
    for (const accession of asksFor(listing, selected, loaded).waiting) {
      if (stale()) return;
      const got = await loadDocuments(accession);
      if (stale()) return;
      if (got) loaded = { ...loaded, [accession]: { state: "loaded", listing: got } };
    }
    if (stale()) return;
    const { asks, waiting, without } = asksFor(listing, selected, loaded);
    const missing = [
      waiting.length
        ? `The documents of ${String(waiting.length)} earnings filing${waiting.length === 1 ? "" : "s"} could not be listed, so ${waiting.length === 1 ? "its release was" : "their releases were"} not added.`
        : "",
      without.length
        ? `${String(without.length)} earnings filing${without.length === 1 ? " lists" : "s list"} no EX-99.1 release; show ${without.length === 1 ? "its" : "their"} documents to choose one.`
        : "",
    ].filter(Boolean);
    if (missing.length) setProblem(missing.join(" "));
    if (!asks.length) {
      setWorking("");
      if (!missing.length) setProblem("Choose at least one filing or document first.");
      return;
    }
    let done = 0;
    let ran = false;
    const added = new Set<string>();
    setProgress({ done, total: asks.length });
    setWorking("Fetching from the SEC…");
    try {
      ran = await fetchAll(asks, (ask, outcome) => {
        if (stale()) return;
        done += 1;
        if ("name" in outcome) added.add(documentKey(ask.accession, ask.document));
        setProgress({ done, total: asks.length });
        setOutcomes((previous) => ({
          ...previous,
          [documentKey(ask.accession, ask.document)]: outcome,
        }));
      });
    } finally {
      if (!stale()) {
        setWorking("");
        setProgress(undefined);
        // What was added is no longer chosen, so a second Add fetches only what is left.
        setSelected((previous) => withoutAdded(previous, listing, loaded, added));
      }
    }
    if (stale()) return;
    // The form runs one action at a time: one already running took the draft, and nothing ran.
    if (!ran) setProblem("Nothing was added: another action was running. Add again.");
    else if (done > 0) setResult(addedWords(added.size, done - added.size));
  }

  return {
    open,
    held,
    openPanel: () => {
      setOpen(true);
    },
    status,
    asOf,
    query,
    changeQuery: setQuery,
    matches,
    registrant,
    listing,
    filter,
    changeFilter: setFilter,
    selected,
    toggle: (key, on) => {
      setSelected((previous) => {
        const next = new Set(previous);
        if (on) next.add(key);
        else next.delete(key);
        return next;
      });
    },
    documents,
    expanded,
    toggleDocuments,
    working,
    problem,
    progress,
    outcomes,
    result,
    search,
    choose,
    changeRegistrant,
    reset: () => {
      changeRegistrant();
      setQuery("");
      setMatches(undefined);
    },
    add: () => {
      if (busy || working) return;
      void addSelected();
    },
    busy,
  };
}
