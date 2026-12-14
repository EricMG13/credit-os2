import { useCallback, useEffect, useRef, useState } from "react";
import { FileSearch02 } from "@untitledui/icons";
import type { Trace } from "@/pages/library/slice";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import {
  evidenceHref,
  outputEntries,
  resolveEvidenceLocation,
  type CatalogueRun,
  type Snapshot,
} from "../publishedReport";
import { headlineSources } from "../reportView";
import { traceForLine } from "../ReportContent";
import type { LoadSnapshot } from "./rowSnapshot";

function metricIdentity(metric: CatalogueRun["metrics"][string] | undefined) {
  const { value = null, unit = null, period = null } = metric ?? {};
  return JSON.stringify([value, unit, period]);
}

function catalogueMetric(snapshot: Snapshot, id: string, key: string) {
  const matches = snapshot.catalogue.real.filter((item) => item.id === id);
  return matches.length === 1 ? matches[0]?.metrics[key] : undefined;
}

/** A source the reply names itself (Secured lev): the evidence address of its row. */
export type DirectSource = { href: string };

function resolveFigureSource(
  snapshot: Snapshot,
  catalogue: CatalogueRun,
  key: string,
  direct?: DirectSource,
) {
  const matches = Object.entries(snapshot.workspace.runs).filter(
    ([, run]) => run.folder === catalogue.id,
  );
  const [match] = matches;
  if (!match || matches.length !== 1) return null;
  const [routeKey, run] = match;
  const entries = outputEntries(snapshot, run, routeKey);
  const foundations = entries.filter((entry) => entry.selected && entry.output.module === "CP-1");
  if (!direct && foundations.length !== 1) return null;
  const source = direct ?? headlineSources(foundations[0], catalogue, run.folder)[key];
  return source ? { entries, source, folder: run.folder } : null;
}

/** The handoff row a library figure is read from, in the run's own report (read once per row). */
async function figureSource(
  catalogue: CatalogueRun,
  key: string,
  load: LoadSnapshot,
  direct?: DirectSource,
) {
  const snapshot = await load(catalogue.id);
  if (!snapshot) return null;
  if (
    !direct &&
    metricIdentity(catalogueMetric(snapshot, catalogue.id, key)) !==
      metricIdentity(catalogue.metrics[key])
  )
    return null;
  const result = resolveFigureSource(snapshot, catalogue, key, direct);
  if (!result) return null;
  const { entries, source, folder } = result;
  const prefix = evidenceHref(folder, "");
  if (!source.href.startsWith(prefix)) return null;
  const location = resolveEvidenceLocation(entries, source.href.slice(prefix.length));
  if (!location || location.line === undefined) return null;
  const trace = traceForLine(
    snapshot,
    location.entry,
    location.index,
    location.line,
    undefined,
    true,
  );
  return trace ? { trace, href: source.href } : null;
}

type Lookup = {
  scope: string;
  key?: string;
  name?: string;
  trace?: Trace;
  href?: string;
  error?: string;
};

const NO_ROW =
  "The original source row for this figure is not available in this run’s published record.";
const NOT_LOADED = "Sources for this figure could not be loaded. Try its source control again.";

/**
 * One trace lookup for a run's row figures. `button(key, name, owner)` is the figure's single source
 * control; `notes` draws the loading or failure sentence and the drawer once for the row. A caller
 * with its own control (the Library's TraceButton) calls `request(key, name)` and sets `triggerRef`
 * to the control, which regains focus when the drawer closes.
 */
export function useFigureTrace(catalogue: CatalogueRun, load: LoadSnapshot) {
  const scope = `${catalogue.id}:${JSON.stringify(catalogue.metrics)}`;
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const controller = useRef<AbortController | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const focusRaf = useRef(0);
  useEffect(
    () => () => {
      controller.current?.abort();
      cancelAnimationFrame(focusRaf.current);
    },
    [scope],
  );
  const request = useCallback(
    async (key: string, name: string, direct?: DirectSource) => {
      controller.current?.abort();
      cancelAnimationFrame(focusRaf.current);
      const own = new AbortController();
      controller.current = own;
      setLookup({ scope, key, name });
      try {
        const found = await figureSource(catalogue, key, load, direct);
        if (own.signal.aborted) return;
        setLookup(
          found
            ? { scope, href: found.href, trace: { ...found.trace, heading: name } }
            : { scope, error: NO_ROW },
        );
      } catch {
        if (!own.signal.aborted) setLookup({ scope, error: NOT_LOADED });
      }
    },
    [catalogue, scope, load],
  );
  const active = lookup?.scope === scope ? lookup : null;
  const button = (key: string, name: string, owner: string) => (
    <button
      type="button"
      aria-label={`Show sources for ${name}, ${owner}`}
      title="Show sources"
      onClick={(event) => {
        triggerRef.current = event.currentTarget;
        void request(key, name);
      }}
      className="flex size-9 min-h-9 min-w-9 flex-none cursor-pointer items-center justify-center rounded-ds-sm border border-transparent text-text-tertiary outline-focus-ring hover:border-border-control hover:bg-action-subtle hover:text-pastel-blue-ink focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:size-11"
    >
      <FileSearch02 aria-hidden="true" className="size-4" />
    </button>
  );
  const statusMessage =
    active?.key && !active.trace && !active.error
      ? `Loading sources for ${active.name ?? "this figure"}…`
      : active?.error;
  const notes = (
    <>
      {statusMessage && (
        <div className="border-t border-[var(--cs-border)] px-3.5 py-2">
          <p role="status" className="text-caption text-text-small-strong">
            {statusMessage}
          </p>
        </div>
      )}
      <TraceDrawer
        trace={active?.trace ?? null}
        evidenceHref={active?.href}
        isOpen={Boolean(active?.trace && active.href)}
        cleanSheet
        onClose={() => {
          setLookup({ scope });
        }}
        onDismissed={() => {
          const target = triggerRef.current;
          if (!target) return;
          cancelAnimationFrame(focusRaf.current);
          focusRaf.current = requestAnimationFrame(() => {
            if (
              target.isConnected &&
              !document.querySelector('[role="dialog"]') &&
              (!document.activeElement || document.activeElement === document.body)
            ) {
              target.focus({ preventScroll: true });
            }
          });
        }}
      />
    </>
  );
  return { button, notes, request, triggerRef };
}
