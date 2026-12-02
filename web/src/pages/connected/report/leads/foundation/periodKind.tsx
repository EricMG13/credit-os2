import { useSyncExternalStore } from "react";
import type { PeriodKind } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";
import type { OutputEntry, Table } from "../../../publishedReport";
import { PeriodControl } from "../../PeriodControl";
import { GapNote } from "../../overview/Tile";
import type { LeadProps, ModuleSlotContent } from "../types";
import { statedPeriods } from "./foundationData";

// G-28 on Financial foundation: the selected period kind is one choice for the page, held here
// per handoff entry (the cards are separate slots with no common parent to hold it). A card that
// follows the chip reads a view of its handoff with the periods of other kinds left out, so its
// own readers compare the periods that remain. Nothing is computed: periods are only left out.

const chosen = new WeakMap<OutputEntry, PeriodKind>();
const listeners = new Set<() => void>();
const held = new WeakMap<OutputEntry, readonly PeriodKind[]>();
const views = new WeakMap<OutputEntry, Map<PeriodKind, OutputEntry>>();

/** The kinds the handoff's figure tables state, FY then LTM then Quarter. */
export function heldKinds(entry: OutputEntry): readonly PeriodKind[] {
  const known = held.get(entry);
  if (known) return known;
  const kinds = periodKinds(statedPeriods(entry).labels.map((label) => ({ label })));
  held.set(entry, kinds);
  return kinds;
}

/** The chosen kind when the handoff holds it, else the first it holds; null with no readable period. */
function selectedKind(entry: OutputEntry): PeriodKind | null {
  const kinds = heldKinds(entry);
  const pick = chosen.get(entry);
  return pick !== undefined && kinds.includes(pick) ? pick : (kinds[0] ?? null);
}

function chooseKind(entry: OutputEntry, kind: PeriodKind) {
  chosen.set(entry, kind);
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

function useSelectedKind(entry: OutputEntry): PeriodKind | null {
  return useSyncExternalStore(
    subscribe,
    () => selectedKind(entry),
    () => selectedKind(entry),
  );
}

const kindOfLabel = (label: string): PeriodKind | undefined =>
  periodKinds([{ label: label.split(" / ")[0] ?? label }])[0];

const PERIOD_COLUMN = /^(?:fiscal )?period$/iu;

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
export function entryOfKind(entry: OutputEntry, kind: PeriodKind): OutputEntry {
  if (heldKinds(entry).length < 2) return entry;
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

const WORDS: Record<PeriodKind, string> = {
  FY: "fiscal-year",
  LTM: "last-twelve-months",
  Quarter: "quarterly",
};

function Followed({
  lead,
  read,
}: {
  lead: LeadProps;
  read: (lead: LeadProps) => ModuleSlotContent | null;
}) {
  const kind = useSelectedKind(lead.entry);
  if (kind === null) return read(lead)?.content ?? null;
  const filled = read({ ...lead, entry: entryOfKind(lead.entry, kind) });
  // The empty rule: a card the module states no figure of this kind for says so, in its place.
  return (
    filled?.content ?? (
      <GapNote>{`This module states no ${WORDS[kind]} figures for this card.`}</GapNote>
    )
  );
}

/** A slot reader whose card follows the page's chip (G-28); drawn when any kind it holds has figures. */
export function followingKind(read: (lead: LeadProps) => ModuleSlotContent | null) {
  return (lead: LeadProps): ModuleSlotContent | null => {
    const kinds = heldKinds(lead.entry);
    const first =
      kinds.length === 0
        ? read(lead)
        : kinds
            .map((kind) => read({ ...lead, entry: entryOfKind(lead.entry, kind) }))
            .find((filled) => filled !== null);
    return first ? { ...first, content: <Followed lead={lead} read={read} /> } : null;
  };
}

/** The page's one period control: the kinds the handoff holds, the selection every following card reads. */
export function FoundationPeriods({ lead }: { lead: LeadProps }) {
  const kind = useSelectedKind(lead.entry);
  return (
    <PeriodControl
      periods={statedPeriods(lead.entry).labels.map((label) => ({ label }))}
      value={kind}
      onChange={(next) => {
        chooseKind(lead.entry, next);
      }}
      comparator
    />
  );
}
