import { render } from "@testing-library/react";
import type { OutputEntry } from "../publishedReport";
import { leadProps } from "./leads/lead.fixture";
import { proofHandoff } from "./leads/proof.fixture";
import { Modules } from "./Modules";
import { PublishedTraceProvider } from "./PublishedTrace";

/**
 * For tests only: the tracked synthetic Northbridge handoff of `module` (proof/handoffs/<module>.md,
 * issuer "Northbridge Synthetic Group", as of 2025-03-31), with the chart descriptors the store
 * publishes where `proof.fixture.ts` holds them. A module it does not list gets none.
 */
export const northbridge = (module: string): OutputEntry => proofHandoff(module);

/** For tests only: a module's page in the Modules route, the run's other outputs beside it. */
export function renderModulePage(
  module: string,
  name: string,
  entry: OutputEntry,
  others: OutputEntry[] = [],
) {
  const { snapshot, run, view } = leadProps(entry, others);
  const workspace = { ...snapshot, chips: {} };
  return render(
    <PublishedTraceProvider
      snapshot={workspace}
      folder={run.folder}
      entries={[entry, ...others]}
      route={`modules/${module}`}
    >
      <Modules
        module={module}
        view={{
          ...view,
          modules: [
            { id: module, name, state: "Delivered" as const, outputs: [entry] },
            ...others.map((other) => ({
              id: other.output.module,
              name: other.output.module,
              state: "Delivered" as const,
              outputs: [other],
            })),
          ],
        }}
        run={{ ...run, asOf: "2025-03-31" }}
        snapshot={workspace}
      />
    </PublishedTraceProvider>,
  );
}

/** For tests only: an element's visible text with runs of whitespace collapsed. */
export const textOf = (node: Element | null) =>
  (node?.textContent ?? "").replace(/\s+/g, " ").trim();

/** For tests only: a page's cells of one row, as text. */
export const cellsOf = (row: Element) =>
  [...row.querySelectorAll('th,td,[role="cell"],[role="columnheader"],[role="rowheader"]')].map(
    textOf,
  );

/**
 * For tests only: whether `reason` is reachable in `root`, as text or as an accessible name or
 * title (it may sit in a tooltip trigger).
 */
export const reachable = (root: Element, reason: RegExp) =>
  reason.test(textOf(root)) ||
  [...root.querySelectorAll("[aria-label],[title]")].some((node) =>
    reason.test(`${node.getAttribute("aria-label") ?? ""} ${node.getAttribute("title") ?? ""}`),
  );
