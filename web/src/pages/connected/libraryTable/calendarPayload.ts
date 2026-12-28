import type { Block, Section, Snapshot } from "../publishedReport";

type Descriptor = { table: number; lane?: string; gap?: string | null };
type ModuleOutputs = { outputs: string[]; default: string | null };

/** What `calendar_payload` (react_frontend/library_cards.py) returns for one run: all the Calendar reader reads. */
export type CalendarPayload = {
  folder: string;
  asOf: string | null;
  pathway: string | null;
  modules: Record<string, ModuleOutputs>;
  outputs: Record<
    string,
    {
      id: string;
      module: string;
      sha256?: string;
      state?: { established: boolean | null };
      events: Descriptor[];
    }
  >;
  handoffs: Record<string, { heading: string; level: number; line: number; blocks: Block[] }[]>;
};

/**
 * The minimal snapshot `nextDatedEvent` reads for one run, rebuilt from its Library payload. No
 * other field of the run, output or workspace is read by that one reader, so none is invented.
 */
export function calendarSnapshot(runKey: string, payload: CalendarPayload): Snapshot {
  const run = {
    folder: payload.folder,
    asOf: payload.asOf,
    pathway: payload.pathway,
    modules: payload.modules,
  };
  const handoffs: Record<string, Section[]> = payload.handoffs;
  const snapshot = {
    catalogue: { real: [] },
    workspace: { runs: { [runKey]: run }, outputs: payload.outputs, handoffs, models: [] },
    chips: {},
  };
  // The reader takes only the fields above; the rest of Snapshot's types are never read for a Calendar.
  return snapshot as unknown as Snapshot;
}
