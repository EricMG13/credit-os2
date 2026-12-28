import type { FC, ReactNode } from "react";
import type { BentoSize } from "@/components/kit/Bento";
import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";

/** What a module's lead visual is given: the run, and the module's own selected output. */
export interface LeadProps {
  snapshot: Snapshot;
  run: PublishedRun;
  view: ReportView;
  entry: OutputEntry;
  entryIndex: number;
}

/** The rendering and handoff sections selected by a slot's reader. */
export interface ModuleSlotContent {
  content: ReactNode;
  /** Section heading lines consumed by the slot. */
  sectionLines: readonly number[];
  /** Rows the slot read but does not draw, with reader columns only: Records draws them. */
  unshownRows?: readonly Extract<
    OutputEntry["sections"][number]["blocks"][number],
    { type: "table" }
  >[];
  indicator?: "gap" | "limitation";
  /** The slot draws fallback navigation while its own content was not collected. */
  unfilled?: true;
  /** The supplied content already has its own chart tile and source control. */
  presentation?: "tile";
}

/** A declared slot has the same place and identifier in every run of its module. */
export interface ModuleSlot {
  id: string;
  title: string;
  label: string;
  /** The card's size in the module's bento grid (§1.9.7), by what the slot draws. */
  size: BentoSize;
  /** Use the typed field or the module's older-handoff reader. Null leaves the slot in place. */
  read: (props: LeadProps) => ModuleSlotContent | null;
}

/** A kind of drawing a module's output publishes: chart figures, event lanes, relationship maps. */
export type LeadKind = "figures" | "events" | "maps";

/**
 * A module's lead visual. `draws` lists the kinds it draws itself: the page frame draws every kind
 * not listed, so each figure is drawn once. A drawing section written as prose is the frame's in
 * every case, so a lead draws no tile for it.
 */
export type Lead = FC<LeadProps> & {
  draws?: readonly LeadKind[];
  /** Once declared, the shared frame renders these slots in order. */
  slots?: readonly ModuleSlot[];
};

/** A stage's lead visuals, keyed by module code ("CP-1"). A module without one draws none. */
export type Leads = Record<string, Lead>;
