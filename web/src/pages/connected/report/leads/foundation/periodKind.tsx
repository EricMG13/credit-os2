import { useSyncExternalStore, type ReactNode } from "react";
import type { PeriodKind } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";
import { parsePeriod } from "@/utils/periodOrder";
import type { OutputEntry, Table } from "../../../publishedReport";
import { PeriodControl } from "../../PeriodControl";
import { columnOf, tableUnder } from "../kit/tables";
import type { LeadProps, ModuleSlotContent } from "../types";
import { statedPeriods } from "./foundationData";

// G-28 on Financial foundation: the selected period kind is one choice for the page, held here
// per handoff entry (the cards are separate slots with no common parent to hold it). A card that
// follows the chip reads a view of its handoff with the periods of other kinds left out, so its
// own readers compare the periods that remain. Nothing is computed: periods are only left out.

const chosen = new WeakMap<OutputEntry, PeriodKind>();
const listeners = new Set<() => void>();
/** Counts the choices made, so a page reading `filteredOut` for many cards re-reads after each. */
let version = 0;
const held = new WeakMap<OutputEntry, readonly PeriodKind[]>();
const views = new WeakMap<OutputEntry, Map<PeriodKind, OutputEntry>>();

/** The period labels a page states: what its chips offer. A page holds one reader. */
export type PeriodLabels = (entry: OutputEntry) => readonly string[];

const KIND_ORDER: readonly PeriodKind[] = ["FY", "LTM", "Quarter"];
const WRITTEN_KIND: Record<PeriodKind, string> = { FY: "FY", LTM: "LTM", Quarter: "Q" };

/**
 * Period kind of a single label (`FY`, `LTM`, `Quarter`), routing interim sub-annual periods
 * (`9M`, `H1`, `YTD`, `Sep 2025`, `half`/`month` spans) into `Quarter` while leaving `PF`,
 * `forecast`, ISO dates, and non-period words (`Metric`, `Line`, `Period`) unclassified (`undefined`).
 */
export function labelPeriodKind(label: string): PeriodKind | undefined {
  const head = (label.split(" / ")[0] ?? label).trim();
  if (!head) return undefined;
  const known = periodKinds([{ label: head }])[0];
  if (known) return known;
  const parsed = parsePeriod(head);
  if (
    parsed !== null &&
    parsed.periodClass !== "pf" &&
    parsed.periodClass !== "ltm" &&
    parsed.periodClass !== "forecast" &&
    (parsed.periodClass === "ytd" || parsed.span === "half" || parsed.span === "month")
  ) {
    return "Quarter";
  }
  return undefined;
}

/** Financial foundation states its periods in its figure tables (plus typed Coverage data). */
export const foundationLabels: PeriodLabels = (entry) => {
  const base = statedPeriods(entry).labels;
  const cover = tableUnder(entry, "Coverage data");
  if (!cover) return base;
  const col = columnOf(cover, "Period");
  if (col < 0) return base;
  const extra: string[] = [];
  for (const row of cover.rows) {
    const raw = (row.cells[col] ?? "").trim();
    const head = (raw.split(" / ")[0] ?? raw).trim();
    if (raw && !base.includes(raw) && !extra.includes(raw) && parsePeriod(head) !== null) {
      extra.push(raw);
    }
  }
  return extra.length ? [...base, ...extra] : base;
};

/**
 * A page that follows the chip: the period labels its tables state, and the cards that can draw
 * figures. The chips offer a kind only when at least one of `cards` draws a figure under it, so a
 * chosen kind always leaves a card (the one hosting the chips) on the page.
 */
export type Page = {
  labels: PeriodLabels;
  cards: readonly Read[];
  /** Optional richness tuple; higher tuple selects default kind first before `KIND_ORDER` ties. */
  score?: (lead: LeadProps, kind: PeriodKind) => readonly number[];
};

/** The kinds the handoff's tables state, FY then LTM then Quarter. */
export function heldKinds(
  entry: OutputEntry,
  labels: PeriodLabels = foundationLabels,
): readonly PeriodKind[] {
  const known = held.get(entry);
  if (known) return known;
  const present = new Set(
    labels(entry)
      .map(labelPeriodKind)
      .filter((k): k is PeriodKind => k !== undefined),
  );
  const kinds = KIND_ORDER.filter((k) => present.has(k));
  held.set(entry, kinds);
  return kinds;
}

const offered = new WeakMap<OutputEntry, readonly PeriodKind[]>();

/** The held kinds under which at least one of the page's cards draws a figure. */
function offeredKinds(lead: LeadProps, page: Page): readonly PeriodKind[] {
  const known = offered.get(lead.entry);
  if (known) return known;
  const kinds = heldKinds(lead.entry, page.labels).filter((kind) => {
    const view = { ...lead, entry: entryOfKind(lead.entry, kind, page.labels) };
    return page.cards.some((read) => read(view, kind) !== null);
  });
  offered.set(lead.entry, kinds);
  return kinds;
}

function compareScores(a: readonly number[], b: readonly number[]) {
  const len = Math.max(a.length, b.length);
  for (let i = 0; i < len; i++) {
    const diff = (a[i] ?? 0) - (b[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

/** The chosen kind when the page offers it, else the richest offered kind (or first); null with none. */
function selectedKind(lead: LeadProps, page: Page): PeriodKind | null {
  const kinds = offeredKinds(lead, page);
  const pick = chosen.get(lead.entry);
  if (pick !== undefined && kinds.includes(pick)) return pick;
  if (!page.score || kinds.length <= 1) return kinds[0] ?? null;
  let best = kinds[0] ?? null;
  let bestScore: readonly number[] | null = null;
  for (const kind of kinds) {
    const view = { ...lead, entry: entryOfKind(lead.entry, kind, page.labels) };
    const score = page.score(view, kind);
    if (!bestScore || compareScores(score, bestScore) > 0) {
      best = kind;
      bestScore = score;
    }
  }
  return best;
}

function chooseKind(entry: OutputEntry, kind: PeriodKind) {
  chosen.set(entry, kind);
  version += 1;
  listeners.forEach((listener) => {
    listener();
  });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function useSelectedKind(lead: LeadProps, page: Page): PeriodKind | null {
  return useSyncExternalStore(
    subscribe,
    () => selectedKind(lead, page),
    () => selectedKind(lead, page),
  );
}

const kindOfLabel = (label: string): PeriodKind | undefined => labelPeriodKind(label);

/** `Period`, `Fiscal period`, and a pair table's `Current period` (its pair is of that period's kind). */
const PERIOD_COLUMN = /^(?:fiscal |current )?period$/iu;

/** A table without the rows and columns whose period is of another kind; a label no kind reads stays. */
function ofKind(table: Table, kind: PeriodKind): Table {
  const keep = table.headers.map((header) => {
    const own = kindOfLabel(header);
    return own === undefined || own === kind;
  });
  const column = table.headers.findIndex((header) => PERIOD_COLUMN.test(header));
  const rows = table.rows
    .filter((row) => {
      const own = column < 0 ? undefined : kindOfLabel(row.cells[column] ?? "");
      return own === undefined || own === kind;
    })
    .map((row) => ({ ...row, cells: row.cells.filter((_, at) => keep[at] !== false) }));
  return { ...table, headers: table.headers.filter((_, at) => keep[at]), rows };
}

/** The handoff as one kind sees it. A handoff holding one kind is returned as it is. */
export function entryOfKind(
  entry: OutputEntry,
  kind: PeriodKind,
  labels: PeriodLabels = foundationLabels,
): OutputEntry {
  const hasOtherKind = labels(entry).some((label) => {
    const own = kindOfLabel(label);
    return own !== undefined && own !== kind;
  });
  if (!hasOtherKind) return entry;
  const cache = views.get(entry) ?? new Map<PeriodKind, OutputEntry>();
  views.set(entry, cache);
  const known = cache.get(kind);
  if (known) return known;
  const view: OutputEntry = {
    ...entry,
    sections: entry.sections.map((section) => ({
      ...section,
      blocks: section.blocks.map((block) => (block.type === "table" ? ofKind(block, kind) : block)),
    })),
  };
  cache.set(kind, view);
  return view;
}

/** What a following card draws above its figures: the whole handoff's lead and the kind now selected. */
type Head = (lead: LeadProps, kind: PeriodKind | null) => ReactNode;

/** A slot reader; `kind` is the period kind its handoff view holds (null when the handoff states none). */
export type Read = (lead: LeadProps, kind: PeriodKind | null) => ModuleSlotContent | null;

/** What a following slot's content was read from, to tell whether the chip now leaves it empty. */
const followed = new WeakMap<
  ModuleSlotContent,
  { lead: LeadProps; read: Read; page: Page; empty: Map<PeriodKind, boolean> }
>();

function Followed({
  lead,
  read,
  head,
  page,
}: {
  lead: LeadProps;
  read: Read;
  head?: Head;
  page: Page;
}) {
  const kind = useSelectedKind(lead, page);
  const shown =
    kind === null ? lead : { ...lead, entry: entryOfKind(lead.entry, kind, page.labels) };
  return (
    <>
      {head?.(lead, kind)}
      {read(shown, kind)?.content ?? null}
    </>
  );
}

/** Re-renders its caller after each chip choice, so `filteredOut` is read again. */
export function useKindChange(): number {
  return useSyncExternalStore(
    subscribe,
    () => version,
    () => version,
  );
}

/**
 * Whether the chip leaves this slot with no figures: then the card is not drawn at all (§1.9.6).
 * A filter result, not a handoff gap: the source icon does not count it.
 */
export function filteredOut(filled: ModuleSlotContent | null): boolean {
  const slot = filled ? followed.get(filled) : undefined;
  if (!slot) return false;
  const kind = selectedKind(slot.lead, slot.page);
  if (kind === null) return false;
  const known = slot.empty.get(kind);
  if (known !== undefined) return known;
  const none =
    slot.read(
      { ...slot.lead, entry: entryOfKind(slot.lead.entry, kind, slot.page.labels) },
      kind,
    ) === null;
  slot.empty.set(kind, none);
  return none;
}

/**
 * A slot reader whose card follows the page's chip (G-28); drawn when any kind it holds has
 * figures. `head` is drawn above the figures from the whole handoff, so it does not change with
 * the chip (the page's period control sits there).
 */
export function followingKind(read: Read, head: Head | undefined, page: Page) {
  return (lead: LeadProps): ModuleSlotContent | null => {
    const kinds = heldKinds(lead.entry, page.labels);
    const first =
      kinds.length === 0
        ? read(lead, null)
        : kinds
            .map((kind) =>
              read({ ...lead, entry: entryOfKind(lead.entry, kind, page.labels) }, kind),
            )
            .find((filled) => filled !== null);
    if (!first) return null;
    const filled = {
      ...first,
      content: <Followed lead={lead} read={read} head={head} page={page} />,
    };
    followed.set(filled, { lead, read, page, empty: new Map() });
    return filled;
  };
}

/**
 * The head of the first card of `carriers`, in page order, that has figures under the selected
 * kind: the chips sit in one card, and when the chip leaves that card empty (so it is not drawn)
 * they are in the next, so the reader can always choose another kind.
 */
export function firstShown(self: Read, page: Page): Head {
  const before = page.cards.slice(0, page.cards.indexOf(self));
  return (lead, kind) => {
    const view =
      kind === null ? lead : { ...lead, entry: entryOfKind(lead.entry, kind, page.labels) };
    return before.some((read) => read(view, kind) !== null) ? null : (
      <PagePeriods lead={lead} page={page} />
    );
  };
}

/** The page's one period control: the kinds a card draws, the selection every following card reads. */
export function PagePeriods({ lead, page }: { lead: LeadProps; page: Page }) {
  const kind = useSelectedKind(lead, page);
  const kinds = offeredKinds(lead, page);
  return (
    <PeriodControl
      periods={page.labels(lead.entry).flatMap((label) => {
        const own = kindOfLabel(label);
        return own !== undefined && kinds.includes(own) ? [{ label, kind: WRITTEN_KIND[own] }] : [];
      })}
      value={kind}
      onChange={(next) => {
        chooseKind(lead.entry, next);
      }}
    />
  );
}
