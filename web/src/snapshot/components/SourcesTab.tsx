// Tab 4: the only place file names, digests, the run code and the provenance register are drawn.
import { useState } from "react";
import { NEEDS_ADD_BACK_IDS, type SnapshotPayload, type ViewMode } from "../types";
import { BUTTON, FIELD, orDash, Panel, SELECTED, Table } from "./Panel";

const KINDS = [
  "All",
  "copied",
  "computed",
  "entered at run start",
  "analyst",
  "gap",
  "basis",
] as const;
const PAGE = 100;
const HASH = "block max-w-96 break-all font-mono text-xs";

type Sources = SnapshotPayload["sources"];

// The register's own columns, then the trace map's, one row shape for both. Search covers every
// field the register carries; the location column shows block, row and column (a trace shows its basis).
function registerRows(sources: Sources) {
  const entries = Object.entries(sources.traceById).map(([id, e]) => ({
    id,
    kind: e.kind,
    search: [e.moduleName, e.section, e.line, e.written, e.basis, e.kind],
    cells: [e.basis, e.moduleName, e.section, e.line === null ? null : String(e.line), e.written],
  }));
  const rows = sources.register.map((row) => ({
    id: null,
    kind: row.kind ?? "",
    search: Object.values(row),
    cells: [
      [row.block, row.row, row.column].filter(Boolean).join(" · ") || null,
      row.module ?? null,
      row.section ?? null,
      row.line ?? null,
      row.written ?? null,
    ],
  }));
  return [...rows, ...entries];
}

export function SourcesTab({
  sources,
  bridgeGapReason,
  d666,
  asOf,
  runKind,
  mode = "edit",
  highlightTraceId,
  onClearHighlight,
}: {
  sources: Sources;
  bridgeGapReason: string | null;
  d666: SnapshotPayload["recommendations"]["d666Review"];
  asOf: string;
  runKind: string;
  mode?: ViewMode;
  highlightTraceId: string | null;
  onClearHighlight: () => void;
}) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<(typeof KINDS)[number]>("All");
  const [all, setAll] = useState(false);
  const edit = mode === "edit";
  const allRows = registerRows(sources);
  const needle = query.trim().toLowerCase();
  const matches = edit
    ? allRows
        .filter(
          (row) =>
            (kind === "All" || row.kind === kind) &&
            row.search.join(" ").toLowerCase().includes(needle),
        )
        // The jumped-to trace is pinned first so page 1 always shows it.
        .sort((a, b) => Number(b.id === highlightTraceId) - Number(a.id === highlightTraceId))
    : allRows;
  const shown = edit && all ? matches : matches.slice(0, PAGE);
  const picked =
    edit && highlightTraceId !== null ? sources.traceById[highlightTraceId] : undefined;
  return (
    <>
      <Panel title="Run and limitations">
        <p className="text-sm text-text-primary">
          Run <span className="font-mono">{sources.runId}</span> ·{" "}
          <span className="font-mono">{sources.pathwayCode}</span> · as of {asOf} · {runKind}
        </p>
        <p className="text-sm text-text-primary">
          Review of conflicting figures: {d666.label} ({d666.ran ? "ran" : "did not run"},{" "}
          {d666.contradictions.length} found)
        </p>
        {d666.contradictions.map((c, index) => (
          <p
            key={`${c.factor}-${String(c.level)}-${String(index)}`}
            className="text-sm text-text-primary"
          >
            {c.factor} (level {c.level}): {c.figures.join(" vs ")}
          </p>
        ))}
        <ul className="pt-2">
          {bridgeGapReason === NEEDS_ADD_BACK_IDS && (
            <li className="border-t border-border-hairline py-1 text-sm text-text-primary">
              <span className="font-medium">EBITDA bridge</span>
              <span className="block">{bridgeGapReason}</span>
            </li>
          )}
          {sources.limitations.map((line, index) => (
            <li
              key={`${line}-${String(index)}`}
              className="border-t border-border-hairline py-1 text-sm text-text-primary"
            >
              {line}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Recorded files">
        <Table
          heads={["Module", "Handoff file", "SHA-256"]}
          rows={sources.handoffDigests.map((d) => [
            d.moduleName,
            d.fileName,
            <span key="h" title={d.sha256} className={HASH}>
              {d.sha256}
            </span>,
          ])}
        />
        <Table
          heads={["Source file", "SHA-256"]}
          rows={sources.sourceDigests.map((d) => [
            d.fileName,
            <span key="h" title={d.sha256} className={HASH}>
              {d.sha256}
            </span>,
          ])}
        />
      </Panel>
      {picked !== undefined && (
        <Panel
          title="Selected trace"
          action={
            <button
              type="button"
              className={`${BUTTON} snap-no-print text-action hover:bg-action-subtle`}
              onClick={onClearHighlight}
            >
              Clear highlight
            </button>
          }
        >
          <p className={`${SELECTED} p-2 text-sm text-text-primary`}>
            {orDash(picked.moduleName)} · {orDash(picked.section)} · line {picked.line ?? "–"} ·{" "}
            {picked.kind}: {orDash(picked.written)}
          </p>
        </Panel>
      )}
      <Panel title="Provenance register">
        {edit && (
          <div className="flex flex-wrap items-center gap-2 pb-2 snap-no-print">
            <input
              type="search"
              aria-label="Search the register"
              className={`${FIELD} max-w-72`}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
              }}
            />
            {KINDS.map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={kind === item}
                className={
                  `${BUTTON} border border-border-container aria-pressed:bg-action ` +
                  "aria-pressed:text-text-on-action"
                }
                onClick={() => {
                  setKind(item);
                }}
              >
                {item}
              </button>
            ))}
          </div>
        )}
        <Table
          heads={["Location / Basis", "Module", "Section", "Line", "Written"]}
          rows={shown.map((row) =>
            row.cells.map((cell, index) =>
              index === 1 ? (
                <span className="whitespace-nowrap">{orDash(cell)}</span>
              ) : (
                orDash(cell)
              ),
            ),
          )}
          marked={(index) =>
            edit && highlightTraceId !== null && shown[index]?.id === highlightTraceId
          }
        />
        {edit && !all && matches.length > PAGE && (
          <button
            type="button"
            className={`${BUTTON} snap-no-print mt-2 text-action hover:bg-action-subtle`}
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {matches.length} rows
          </button>
        )}
        {!edit && allRows.length > PAGE && (
          <p className="mt-2 text-xs text-text-secondary">
            {`Showing first ${String(PAGE)} of ${String(allRows.length)} provenance rows. ` +
              "Switch to Edit mode to search or view all rows."}
          </p>
        )}
      </Panel>
    </>
  );
}
