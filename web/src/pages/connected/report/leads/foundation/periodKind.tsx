import { useSyncExternalStore, type ReactNode } from "react";
import type { PeriodKind } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";
import type { OutputEntry, Table } from "../../../publishedReport";
import { PeriodControl } from "../../PeriodControl";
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

/** Financial foundation states its periods in its figure tables. */
const foundationLabels: PeriodLabels = (entry) => statedPeriods(entry).labels;

/** The kinds the handoff's tables state, FY then LTM then Quarter. */
export function heldKinds(
  entry: OutputEntry,
  labels: PeriodLabels = foundationLabels,
): readonly PeriodKind[] {
  const known = held.get(entry);
  if (known) return known;
  const kinds = periodKinds(labels(entry).map((label) => ({ label })));
  held.set(entry, kinds);
  return kinds;
}

/** The chosen kind when the handoff holds it, else the first it holds; null with no readable period. */
function selectedKind(entry: OutputEntry, labels: PeriodLabels): PeriodKind | null {
  const kinds = heldKinds(entry, labels);
  const pick = chosen.get(entry);
  return pick !== undefined && kinds.includes(pick) ? pick : (kinds[0] ?? null);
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

function useSelectedKind(entry: OutputEntry, labels: PeriodLabels): PeriodKind | null {
  return useSyncExternalStore(
    subscribe,
    () => selectedKind(entry, labels),
    () => selectedKind(entry, labels),
  );
}

const kindOfLabel = (label: string): PeriodKind | undefined =>
  periodKinds([{ label: label.split(" / ")[0] ?? label }])[0];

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
  if (heldKinds(entry, labels).length < 2) return entry;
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
  { lead: LeadProps; read: Read; labels: PeriodLabels; empty: Map<PeriodKind, boolean> }
>();

function Followed({
  lead,
  read,
  head,
  labels,
}: {
  lead: LeadProps;
  read: Read;
  head?: Head;
  labels: PeriodLabels;
}) {
  const kind = useSelectedKind(lead.entry, labels);
  const shown = kind === null ? lead : { ...lead, entry: entryOfKind(lead.entry, kind, labels) };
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
  const kind = selectedKind(slot.lead.entry, slot.labels);
  if (kind === null) return false;
  const known = slot.empty.get(kind);
  if (known !== undefined) return known;
  const none =
    slot.read({ ...slot.lead, entry: entryOfKind(slot.lead.entry, kind, slot.labels) }, kind) ===
    null;
  slot.empty.set(kind, none);
  return none;
}

/**
 * A slot reader whose card follows the page's chip (G-28); drawn when any kind it holds has
 * figures. `head` is drawn above the figures from the whole handoff, so it does not change with
 * the chip (the page's period control sits there).
 */
export function followingKind(read: Read, head?: Head, labels: PeriodLabels = foundationLabels) {
  return (lead: LeadProps): ModuleSlotContent | null => {
    const kinds = heldKinds(lead.entry, labels);
    const first =
      kinds.length === 0
        ? read(lead, null)
        : kinds
            .map((kind) => read({ ...lead, entry: entryOfKind(lead.entry, kind) }, kind))
            .find((filled) => filled !== null);
    if (!first) return null;
    const filled = {
      ...first,
      content: <Followed lead={lead} read={read} head={head} labels={labels} />,
    };
    followed.set(filled, { lead, read, labels, empty: new Map() });
    return filled;
  };
}

/**
 * The head of the first card of `carriers`, in page order, that has figures under the selected
 * kind: the chips sit in one card, and when the chip leaves that card empty (so it is not drawn)
 * they are in the next, so the reader can always choose another kind.
 */
export function firstShown(
  carriers: readonly Read[],
  self: Read,
  labels: PeriodLabels = foundationLabels,
): Head {
  const before = carriers.slice(0, carriers.indexOf(self));
  return (lead, kind) => {
    const view = kind === null ? lead : { ...lead, entry: entryOfKind(lead.entry, kind, labels) };
    return before.some((read) => read(view, kind) !== null) ? null : (
      <PagePeriods lead={lead} labels={labels} />
    );
  };
}

/** The page's one period control: the kinds the handoff holds, the selection every following card reads. */
export function PagePeriods({
  lead,
  labels = foundationLabels,
}: {
  lead: LeadProps;
  labels?: PeriodLabels;
}) {
  const kind = useSelectedKind(lead.entry, labels);
  return (
    <PeriodControl
      periods={labels(lead.entry).map((label) => ({ label }))}
      value={kind}
      onChange={(next) => {
        chooseKind(lead.entry, next);
      }}
    />
  );
}
