// Tab 4: the only place file names, digests, the run code and the provenance register are drawn.
import { useState } from "react";
import type { SnapshotPayload } from "../types";
import { BUTTON, FIELD, orDash, Panel, SELECTED, Table } from "./Panel";

const KINDS = ["All", "copied", "computed", "entered at run start", "analyst", "gap"] as const;
const PAGE = 100;
const HASH = "block max-w-96 break-all font-mono text-xs";

type Sources = SnapshotPayload["sources"];

// The register's own columns, then the trace map's, one row shape for both.
function registerRows(sources: Sources) {
  const entries = Object.entries(sources.traceById).map(([id, e]) => ({
    id,
    kind: e.kind,
    cells: [e.moduleName, e.section, e.line === null ? null : String(e.line), e.written, e.basis],
  }));
  const rows = sources.register.map((row) => ({
    id: null,
    kind: row.kind ?? "",
    cells: [row.module, row.section, row.line, row.written, row.basis].map((v) => v ?? null),
  }));
  return [...rows, ...entries];
}

export function SourcesTab({
  sources,
  d666,
  asOf,
  runKind,
  highlightTraceId,
  onClearHighlight,
}: {
  sources: Sources;
  d666: SnapshotPayload["recommendations"]["d666Review"];
  asOf: string;
  runKind: string;
  highlightTraceId: string | null;
  onClearHighlight: () => void;
}) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<(typeof KINDS)[number]>("All");
  const [all, setAll] = useState(false);
  const needle = query.trim().toLowerCase();
  const matches = registerRows(sources).filter(
    (row) =>
      (kind === "All" || row.kind === kind) && row.cells.join(" ").toLowerCase().includes(needle),
  );
  const shown = all ? matches : matches.slice(0, PAGE);
  const picked = highlightTraceId === null ? undefined : sources.traceById[highlightTraceId];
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
        <ul className="pt-2">
          {sources.limitations.map((line) => (
            <li
              key={line}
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
              className={`${BUTTON} text-action hover:bg-action-subtle`}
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
        <div className="flex flex-wrap items-center gap-2 pb-2 print:hidden">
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
              className={`${BUTTON} border border-border-container aria-pressed:bg-action aria-pressed:text-text-on-action`}
              onClick={() => {
                setKind(item);
              }}
            >
              {item}
            </button>
          ))}
        </div>
        <Table
          heads={["Module", "Section", "Line", "Written", "Basis"]}
          rows={shown.map((row) => row.cells.map(orDash))}
          marked={(index) => highlightTraceId !== null && shown[index]?.id === highlightTraceId}
        />
        {!all && matches.length > PAGE && (
          <button
            type="button"
            className={`${BUTTON} mt-2 text-action hover:bg-action-subtle`}
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {matches.length} rows
          </button>
        )}
      </Panel>
    </>
  );
}
