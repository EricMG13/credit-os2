// The Model as a spreadsheet: Excel column letters and row numbers, sticky headings, collapsible
// groups, arrow and Tab navigation, inline overrides and multi-cell paste.
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
} from "react";
import { ChevronDown, ChevronRight } from "@untitledui/icons";
import { columnLetter, parseTsvPaste, type EvaluatedModel } from "../engines/modelEngine";
import type {
  AsReportedTable,
  ModelPeriod,
  ModelRow,
  ModelSection,
  SnapshotPayload,
} from "../types";
import { TraceButton } from "./TraceButton";
import { CommitInput, type CellRef } from "./FormulaBar";

type Model = SnapshotPayload["model"];

const GROUP_STYLE: Record<ModelPeriod["group"], { title: string; tone: string }> = {
  quarterly: { title: "Quarterly", tone: "bg-surface-subtle text-text-secondary" },
  ytd: { title: "YTD", tone: "bg-surface-subtle text-text-secondary" },
  historic: { title: "Historic", tone: "bg-surface-subtle text-text-secondary" },
  ltm: { title: "LTM", tone: "bg-surface-subtle text-text-secondary" },
  pf: { title: "PF", tone: "bg-surface-subtle text-text-secondary" },
  base: { title: "Base case", tone: "bg-surface-selected text-action" },
  downside: { title: "Downside case", tone: "bg-pastel-amber-fill text-pastel-amber-ink" },
};

const AS_REPORTED = "As reported";
const EMPTY_FOLDED: ReadonlySet<string> = new Set();
const GRID_FRAME = "rounded-ds-sm border border-border-container bg-surface-card";
const EDIT_WRAPPER = `relative z-0 isolate max-h-[70vh] overflow-auto ${GRID_FRAME}`;
const READER_WRAPPER = `snap-no-print overflow-x-auto print:overflow-visible ${GRID_FRAME}`;
const CELL_BASE =
  "h-8 whitespace-nowrap border-l border-border-hairline px-3 text-right font-mono tabular-nums";

// A scrolling grid is a named region the keyboard can focus to scroll it.
const SCROLL_FOCUS = { tabIndex: 0 };

type Line =
  | { kind: "section"; section: ModelSection; no: number }
  | { kind: "row"; row: ModelRow; no: number; depth: number; parent: boolean; printed: boolean };

// Row numbers follow the engine's coordinates: headings on row 1, then each section's title row and
// its rows, whether or not a group is folded away.
function layout(
  model: Model,
  folded: ReadonlySet<string>,
  asReportedOpen: boolean,
  editable: boolean,
): { lines: Line[]; rows: ModelRow[] } {
  const byId = new Map(model.sections.flatMap((s) => s.rows).map((row) => [row.id, row]));
  const parents = new Set(model.sections.flatMap((s) => s.rows).map((row) => row.groupParentId));
  const depthOf = (row: ModelRow): number => {
    let depth = 0;
    let up = row.groupParentId === null ? undefined : byId.get(row.groupParentId);
    while (up !== undefined && depth < 20) {
      depth += 1;
      up = up.groupParentId === null ? undefined : byId.get(up.groupParentId);
    }
    return depth;
  };
  const hidden = (row: ModelRow): boolean => {
    for (let id = row.groupParentId, hops = 0; id !== null && hops < 20; hops += 1) {
      if (folded.has(id)) return true;
      id = byId.get(id)?.groupParentId ?? null;
    }
    return false;
  };
  const lines: Line[] = [];
  const rows: ModelRow[] = [];
  let no = 1;
  for (const section of model.sections) {
    no += 1;
    const isAsReported = section.title === AS_REPORTED;
    if (editable || !isAsReported) lines.push({ kind: "section", section, no });
    for (const row of section.rows) {
      no += 1;
      if ((isAsReported && (!editable || !asReportedOpen)) || hidden(row)) continue;
      lines.push({
        kind: "row",
        row,
        no,
        depth: depthOf(row),
        parent: parents.has(row.id),
        printed: !isAsReported,
      });
      rows.push(row);
    }
  }
  return { lines, rows };
}

const keyOf = (rowId: string, periodId: string): string => `${rowId}:${periodId}`;

function bands(periods: readonly ModelPeriod[]): { group: ModelPeriod["group"]; span: number }[] {
  const out: { group: ModelPeriod["group"]; span: number }[] = [];
  for (const period of periods) {
    const last = out.at(-1);
    if (last?.group === period.group) last.span += 1;
    else out.push({ group: period.group, span: 1 });
  }
  return out;
}

export function ModelSheet({
  model,
  evaluated,
  periods,
  editable,
  selected,
  onSelect,
  highlighted,
  folded: controlledFolded,
  onToggleFold,
  flashed,
  onCommit,
  onClear,
  onPaste,
  onPasteStatus,
}: {
  model: Model;
  evaluated: EvaluatedModel;
  periods: readonly ModelPeriod[];
  editable: boolean;
  selected: CellRef | null;
  onSelect: (cell: CellRef | null) => void;
  highlighted: ReadonlySet<string>;
  folded?: ReadonlySet<string>;
  onToggleFold?: (id: string) => void;
  flashed?: ReadonlySet<string>;
  onCommit: (cell: CellRef, text: string) => void;
  onClear: (cell: CellRef) => void;
  onPaste: (values: Record<string, number>) => void;
  onPasteStatus?: (message: string) => void;
}) {
  const [internalFolded, setInternalFolded] = useState<ReadonlySet<string>>(new Set());
  const folded = editable ? (controlledFolded ?? internalFolded) : EMPTY_FOLDED;
  const [asReportedOpen, setAsReportedOpen] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const activeEditing = editable ? editing : null;
  const [status, setStatus] = useState("");
  const table = useRef<HTMLTableElement>(null);
  const { lines, rows } = useMemo(
    () => layout(model, folded, asReportedOpen, editable),
    [model, folded, asReportedOpen, editable],
  );
  const selectedKey = selected === null ? null : keyOf(selected.rowId, selected.periodId);
  const visible =
    selected !== null &&
    rows.some((row) => row.id === selected.rowId) &&
    periods.some((period) => period.id === selected.periodId);
  // The one cell in the tab order: the selection, else the first cell drawn.
  const first =
    rows[0] === undefined || periods[0] === undefined ? null : keyOf(rows[0].id, periods[0].id);
  const tabKey = visible ? selectedKey : first;
  const wasEditing = useRef(false);

  // A selection that a toggle or a fold has hidden is dropped.
  useEffect(() => {
    if (editable && selected !== null && !visible) onSelect(null);
  }, [editable, selected, visible, onSelect]);

  // Keyboard moves follow the selection: focus the cell it lands on, when focus is in the grid or
  // an inline edit has just closed and left it on the page body.
  useEffect(() => {
    const grid = table.current;
    const closed = wasEditing.current && activeEditing === null;
    wasEditing.current = activeEditing !== null;
    if (!editable || selectedKey === null || activeEditing !== null || grid === null) return;
    const active = grid.ownerDocument.activeElement;
    if (!grid.contains(active) && !(closed && active === grid.ownerDocument.body)) return;
    for (const cell of grid.querySelectorAll<HTMLElement>("[data-cell]")) {
      if (cell.dataset.cell === selectedKey) cell.focus();
    }
  }, [editable, selectedKey, activeEditing]);

  const move = (rowStep: number, colStep: number) => {
    if (selected === null) return false;
    const r = rows.findIndex((row) => row.id === selected.rowId);
    const c = periods.findIndex((period) => period.id === selected.periodId);
    const row = rows[r + rowStep];
    const period = periods[c + colStep];
    if (r < 0 || c < 0 || row === undefined || period === undefined) return false;
    onSelect({ rowId: row.id, periodId: period.id });
    return true;
  };

  // Tab runs along the row, then on to the next row's first column.
  const tab = (back: boolean) => {
    if (move(0, back ? -1 : 1)) return true;
    const next = rows[rows.findIndex((row) => row.id === selected?.rowId) + (back ? -1 : 1)];
    const period = back ? periods.at(-1) : periods[0];
    if (next === undefined || period === undefined) return false;
    onSelect({ rowId: next.id, periodId: period.id });
    return true;
  };

  const onKey = (event: KeyboardEvent, cell: CellRef, row: ModelRow) => {
    if (activeEditing !== null) return;
    const moved: Record<string, () => boolean> = {
      ArrowUp: () => move(-1, 0),
      ArrowDown: () => move(1, 0),
      ArrowLeft: () => move(0, -1),
      ArrowRight: () => move(0, 1),
      Tab: () => tab(event.shiftKey),
    };
    const go = moved[event.key];
    if (go !== undefined) {
      if (go()) event.preventDefault();
      return;
    }
    if (!editable || !row.editable) return;
    if (event.key === "Enter") {
      event.preventDefault();
      setEditing(keyOf(cell.rowId, cell.periodId));
    } else if (event.key === "Delete" || event.key === "Backspace") {
      if (evaluated.cells[keyOf(cell.rowId, cell.periodId)]?.isOverridden === true) {
        event.preventDefault();
        onClear(cell);
      }
    }
  };

  const paste = (event: ClipboardEvent) => {
    if (!editable || selected === null || activeEditing !== null) return;
    const grid = parseTsvPaste(event.clipboardData.getData("text/plain"));
    const r0 = rows.findIndex((row) => row.id === selected.rowId);
    const c0 = periods.findIndex((period) => period.id === selected.periodId);
    if (r0 < 0 || c0 < 0) return;
    event.preventDefault();
    const values: Record<string, number> = {};
    let skippedReadOnly = 0;
    let skippedUnreadable = 0;
    grid.forEach((line, dr) => {
      line.forEach((figure, dc) => {
        const row = rows[r0 + dr];
        const period = periods[c0 + dc];
        if (row === undefined || period === undefined) return;
        if (!row.editable) skippedReadOnly += 1;
        else if (figure === null) skippedUnreadable += 1;
        else values[keyOf(row.id, period.id)] = figure;
      });
    });
    const count = Object.keys(values).length;
    if (count > 0) onPaste(values);
    const noun = (n: number, singular: string, plural = `${singular}s`) =>
      `${String(n)} ${n === 1 ? singular : plural}`;
    const skippedParts = [
      skippedReadOnly > 0 ? noun(skippedReadOnly, "read-only cell") : null,
      skippedUnreadable > 0 ? noun(skippedUnreadable, "unreadable value") : null,
    ].filter((part): part is string => part !== null);
    const message =
      skippedParts.length > 0
        ? `Pasted ${noun(count, "value")}; skipped ${skippedParts.join(", ")}`
        : `Pasted ${noun(count, "value")}`;
    if (onPasteStatus !== undefined) onPasteStatus(message);
    else setStatus(message);
  };

  const toggleFold = (id: string) => {
    if (onToggleFold !== undefined) {
      onToggleFold(id);
      return;
    }
    setInternalFolded((now) => {
      const next = new Set(now);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  };

  const stick = editable ? "sticky z-10 bg-surface-card" : "bg-surface-card";
  const topStick = editable ? "sticky top-0 z-20 " : "";
  const subStick = editable ? "sticky top-8 z-20 " : "";
  const colNoHead = editable ? `${stick} left-0` : stick;
  const colTitleHead = editable ? `${stick} left-10` : stick;
  const rowHeadCls =
    `${colNoHead} h-8 w-10 border-b border-border-hairline px-2 text-right ` +
    "font-mono text-xs text-text-secondary";

  return (
    <div className="space-y-1">
      <div
        {...(editable ? SCROLL_FOCUS : {})}
        role="region"
        aria-label="Model grid"
        className={editable ? EDIT_WRAPPER : READER_WRAPPER}
      >
        <table
          ref={table}
          role={editable ? "grid" : undefined}
          aria-label="Model"
          className="min-w-full border-separate border-spacing-0 text-sm"
          onPaste={editable ? paste : undefined}
        >
          <thead>
            <tr>
              {editable && (
                <th
                  scope="col"
                  className={`${colNoHead} top-0 z-30 h-8 w-10 min-w-10 font-medium`}
                />
              )}
              <th
                scope="col"
                className={
                  `${colTitleHead}${editable ? " top-0 z-30" : ""} ` + "h-8 min-w-56 font-medium"
                }
              />
              {bands(periods).map((band, index) => (
                <th
                  key={`${band.group}${String(index)}`}
                  scope="colgroup"
                  colSpan={band.span}
                  className={
                    `${topStick}h-8 border-l border-border-hairline px-3 text-xs font-medium ` +
                    GROUP_STYLE[band.group].tone
                  }
                >
                  {GROUP_STYLE[band.group].title}
                </th>
              ))}
            </tr>
            <tr>
              {editable && (
                <th
                  scope="col"
                  className={`${colNoHead} top-8 z-30 h-8 w-10 min-w-10 font-medium`}
                />
              )}
              <th
                scope="col"
                className={
                  `${colTitleHead}${editable ? " top-8 z-30" : ""} h-8 min-w-56 border-b ` +
                  "border-border-container px-3 text-left text-xs font-medium text-text-secondary"
                }
              >
                Line item
              </th>
              {periods.map((period) => (
                <th
                  key={period.id}
                  scope="col"
                  className={
                    `${subStick}h-8 min-w-24 border-b border-l border-border-container ` +
                    "bg-surface-card px-3 text-right font-medium"
                  }
                >
                  {editable && (
                    <span className="mr-2 font-mono text-xs text-text-secondary">
                      {columnLetter(model.periods.indexOf(period) + 1)}
                    </span>
                  )}
                  <span className="text-xs font-medium text-text-primary">
                    {period.compactLabel}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.map((line) =>
              line.kind === "section" ? (
                <tr
                  key={line.section.id}
                  className={line.section.title === AS_REPORTED ? "print:hidden" : undefined}
                >
                  {editable && <td className={rowHeadCls}>{line.no}</td>}
                  <th
                    scope="rowgroup"
                    colSpan={periods.length + 1}
                    className="h-8 border-b border-border-hairline bg-surface-subtle px-3 text-left text-sm font-semibold text-text-primary"
                  >
                    {line.section.title === AS_REPORTED ? (
                      <button
                        type="button"
                        aria-expanded={asReportedOpen}
                        className="inline-flex min-h-8 items-center gap-1 print:hidden"
                        onClick={() => {
                          setAsReportedOpen((open) => !open);
                        }}
                      >
                        {asReportedOpen ? (
                          <ChevronDown className="h-4 w-4" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="h-4 w-4" aria-hidden="true" />
                        )}
                        {line.section.title}
                      </button>
                    ) : (
                      line.section.title
                    )}
                  </th>
                </tr>
              ) : (
                <tr key={line.row.id} className={line.printed ? undefined : "print:hidden"}>
                  {editable && <td className={rowHeadCls}>{line.no}</td>}
                  <th
                    scope="row"
                    className={
                      `${colTitleHead} h-8 min-w-56 whitespace-nowrap border-b ` +
                      "border-border-hairline px-3 text-left text-sm " +
                      (isSubtotal(line.row)
                        ? "border-t border-t-border-container font-medium text-text-primary"
                        : "font-normal text-text-primary")
                    }
                    style={{
                      paddingLeft: `${String(0.75 + line.depth + (line.row.style === "indent" ? 1 : 0))}rem`,
                    }}
                  >
                    {editable && line.parent ? (
                      <button
                        type="button"
                        aria-expanded={!folded.has(line.row.id)}
                        aria-label={
                          `${folded.has(line.row.id) ? "Expand" : "Collapse"} ` + line.row.label
                        }
                        className="inline-flex min-h-8 items-center gap-1 text-left"
                        onClick={() => {
                          toggleFold(line.row.id);
                        }}
                      >
                        {folded.has(line.row.id) ? (
                          <ChevronRight className="h-4 w-4" aria-hidden="true" />
                        ) : (
                          <ChevronDown className="h-4 w-4" aria-hidden="true" />
                        )}
                        {line.row.display}
                      </button>
                    ) : (
                      line.row.display
                    )}
                  </th>
                  {periods.map((period) => {
                    const cell: CellRef = { rowId: line.row.id, periodId: period.id };
                    const key = keyOf(cell.rowId, cell.periodId);
                    return (
                      <SheetCell
                        key={period.id}
                        cellKey={key}
                        row={line.row}
                        evaluated={evaluated}
                        selected={editable && key === selectedKey}
                        tabbable={editable && key === tabKey}
                        lit={editable && highlighted.has(key)}
                        flashed={editable && flashed?.has(key) === true}
                        editing={activeEditing === key}
                        editable={editable}
                        onSelect={() => {
                          onSelect(cell);
                        }}
                        onKey={(event) => {
                          onKey(event, cell, line.row);
                        }}
                        onEdit={() => {
                          setEditing(key);
                        }}
                        onCommit={(text) => {
                          setEditing(null);
                          onCommit(cell, text);
                        }}
                        onCancel={() => {
                          setEditing(null);
                        }}
                      />
                    );
                  })}
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
      {!editable && <PrintModelSheet periods={periods} lines={lines} evaluated={evaluated} />}
      {editable && (model.asReportedTables?.length ?? 0) > 0 && (
        <AsReportedTables tables={model.asReportedTables ?? []} />
      )}
      {editable && onPasteStatus === undefined && status !== "" && (
        <p role="status" className="text-xs text-text-secondary">
          {status}
        </p>
      )}
    </div>
  );
}

// A long plain decimal is drawn to one place; the written value stays in the editor and trace.
const ONE_PLACE = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const LONG_DECIMAL = /^-?\d+\.\d{2,}$/;
function tidyMoney(text: string): string {
  if (!LONG_DECIMAL.test(text)) return text;
  const drawn = ONE_PLACE.format(Number(text));
  // As the engine's formatFigure: a figure that rounds to zero carries no sign.
  return /[1-9]/.test(drawn) ? drawn : drawn.replace("-", "");
}

const PRINT_PERIODS_PER_TABLE = 6;

function PrintModelSheet({
  periods,
  lines,
  evaluated,
}: {
  periods: readonly ModelPeriod[];
  lines: readonly Line[];
  evaluated: EvaluatedModel;
}) {
  // Keep each table within portrait paper width at the normal caption size.
  const tables = Math.max(1, Math.ceil(periods.length / PRINT_PERIODS_PER_TABLE));
  return (
    <div className="snap-model-print" style={{ display: "none" }}>
      {Array.from({ length: tables }, (_, index) => {
        const start = index * PRINT_PERIODS_PER_TABLE;
        const columns = periods.slice(start, start + PRINT_PERIODS_PER_TABLE);
        const groups = bands(columns);
        return (
          <table key={index} aria-label="Model" className="border-separate border-spacing-0">
            <colgroup>
              <col className="snap-model-print-label" />
            </colgroup>
            {groups.map(({ span }, bandIndex) => (
              <colgroup key={bandIndex} span={span} />
            ))}
            <thead>
              <tr>
                <th className="font-medium" />
                {groups.map(({ group, span }, bandIndex) => (
                  <th
                    key={bandIndex}
                    scope="colgroup"
                    colSpan={span}
                    className={
                      "border-l border-border-hairline font-medium " + GROUP_STYLE[group].tone
                    }
                  >
                    {GROUP_STYLE[group].title}
                  </th>
                ))}
              </tr>
              <tr>
                <th scope="col" className="text-left font-medium">
                  Line item
                </th>
                {columns.map((period) => (
                  <th
                    key={period.id}
                    scope="col"
                    className="border-l border-border-hairline text-right font-medium"
                  >
                    {period.compactLabel}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {lines.map((line) =>
                line.kind === "section" ? (
                  <tr key={line.section.id}>
                    <th
                      scope="rowgroup"
                      colSpan={columns.length + 1}
                      className="bg-surface-subtle text-left font-semibold"
                    >
                      {line.section.title}
                    </th>
                  </tr>
                ) : (
                  <tr key={line.row.id}>
                    <th
                      scope="row"
                      className={`text-left ${isSubtotal(line.row) ? "font-medium" : "font-normal"}`}
                      style={{
                        paddingLeft: `${String(
                          0.25 +
                            Math.min(3, line.depth) * 0.5 +
                            (line.row.style === "indent" ? 0.5 : 0),
                        )}rem`,
                      }}
                    >
                      {line.row.display}
                    </th>
                    {columns.map((period) => {
                      const cell = evaluated.cells[keyOf(line.row.id, period.id)];
                      return (
                        <td key={period.id} className={sheetCellClass(line.row, cell)}>
                          {sheetCellDisplay(line.row, cellDisplayText(cell))}
                        </td>
                      );
                    })}
                  </tr>
                ),
              )}
            </tbody>
          </table>
        );
      })}
    </div>
  );
}

function AsReportedTables({ tables }: { tables: readonly AsReportedTable[] }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="space-y-1 print:hidden">
      <button
        type="button"
        aria-expanded={open}
        className="inline-flex min-h-8 items-center gap-1 text-sm font-semibold text-text-primary"
        onClick={() => {
          setOpen((now) => !now);
        }}
      >
        {open ? (
          <ChevronDown className="h-4 w-4" aria-hidden="true" />
        ) : (
          <ChevronRight className="h-4 w-4" aria-hidden="true" />
        )}
        As reported supporting tables
        <span className="rounded-ds-xs bg-surface-subtle px-2 text-xs text-text-secondary">
          {tables.length}
        </span>
      </button>
      {open &&
        tables.map((table, index) => (
          <div key={`${table.title}-${String(index)}`} className="space-y-1">
            <h3 className="text-sm font-medium text-text-primary">{table.title}</h3>
            <div
              {...SCROLL_FOCUS}
              role="region"
              aria-label={table.title}
              className="overflow-x-auto rounded-ds-sm border border-border-container bg-surface-card"
            >
              <table className="min-w-full text-sm tabular-nums">
                <thead>
                  <tr>
                    <th
                      scope="col"
                      className="px-2 py-1 text-left text-xs font-medium text-text-secondary"
                    >
                      Line
                    </th>
                    {table.columns.map((column) => (
                      <th
                        key={column}
                        scope="col"
                        className="px-2 py-1 text-right text-xs font-medium text-text-secondary"
                      >
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {table.rows.map((row) => (
                    <tr key={row.label} className="border-t border-border-hairline">
                      <th scope="row" className="px-2 py-1 text-left font-normal text-text-primary">
                        {row.label}
                      </th>
                      {table.columns.map((column) => {
                        const cell = row.cells[column];
                        return (
                          <td key={column} className="px-2 py-1 text-right text-text-primary">
                            <span className="inline-flex items-center gap-1">
                              {cell === undefined || cell.display.trim() === ""
                                ? "–"
                                : cell.display}
                              {cell?.traceId != null && (
                                <TraceButton
                                  traceId={cell.traceId}
                                  label={`${row.label} ${column}`}
                                />
                              )}
                            </span>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
    </section>
  );
}

// Row styles written by the template: plain, indent, subtotal, ratio and memo.
const isSubtotal = (row: ModelRow): boolean => row.style === "subtotal";
const isRatio = (row: ModelRow): boolean =>
  row.style === "ratio" || row.style === "memo" || row.formatKind !== "money";

type RenderedCell = EvaluatedModel["cells"][string] | undefined;

function cellDisplayText(cell: RenderedCell): string {
  return cell === undefined || cell.display.trim() === "" ? "–" : cell.display;
}

function sheetCellDisplay(row: ModelRow, text: string): string {
  return row.formatKind === "money" ? tidyMoney(text) : text;
}

function sheetCellClass(row: ModelRow, cell: RenderedCell): string {
  return [
    CELL_BASE,
    cell?.isOverridden === true || cell?.isScrubbed === true
      ? "text-pastel-amber-ink"
      : isRatio(row)
        ? "not-italic text-text-secondary"
        : "text-text-primary",
    isSubtotal(row) ? "border-t border-t-border-container font-medium" : "",
    "border-b",
  ]
    .filter(Boolean)
    .join(" ");
}

function SheetCell({
  cellKey,
  row,
  evaluated,
  selected,
  tabbable,
  lit,
  flashed = false,
  editing,
  editable,
  onSelect,
  onKey,
  onEdit,
  onCommit,
  onCancel,
}: {
  cellKey: string;
  row: ModelRow;
  evaluated: EvaluatedModel;
  selected: boolean;
  tabbable: boolean;
  lit: boolean;
  flashed?: boolean;
  editing: boolean;
  editable: boolean;
  onSelect: () => void;
  onKey: (event: KeyboardEvent) => void;
  onEdit: () => void;
  onCommit: (text: string) => void;
  onCancel: () => void;
}) {
  const cell = evaluated.cells[cellKey];
  const text = cellDisplayText(cell);
  const shown = sheetCellDisplay(row, text);
  const overridden = cell?.isOverridden === true;
  const scrubbed = cell?.isScrubbed === true;
  const baseTone = sheetCellClass(row, cell);
  if (!editable) {
    return (
      <td
        data-cell={cellKey}
        data-overridden={overridden ? "true" : undefined}
        data-scrubbed={scrubbed ? "true" : undefined}
        className={baseTone}
      >
        {shown}
      </td>
    );
  }
  const tone = [
    baseTone,
    "transition-colors duration-150 motion-reduce:transition-none",
    lit
      ? "bg-surface-selected ring-1 ring-inset ring-action"
      : flashed
        ? "bg-pastel-amber-fill"
        : "",
    selected ? "ring-2 ring-inset ring-action" : "",
    row.editable ? "cursor-cell" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <td
      role="gridcell"
      tabIndex={tabbable ? 0 : -1}
      aria-selected={selected}
      data-cell={cellKey}
      data-highlighted={lit ? "true" : undefined}
      data-flashed={flashed ? "true" : undefined}
      data-overridden={overridden ? "true" : undefined}
      data-scrubbed={scrubbed ? "true" : undefined}
      className={tone}
      onClick={onSelect}
      onKeyDown={onKey}
      onDoubleClick={() => {
        if (row.editable) onEdit();
      }}
    >
      {editing ? (
        <CommitInput
          focus
          initial={text === "–" ? "" : text}
          label={`Edit ${row.label}`}
          className="min-h-8 w-full bg-surface-card text-right font-mono text-sm tabular-nums text-text-primary"
          onCommit={onCommit}
          onCancel={onCancel}
        />
      ) : overridden ? (
        <span className="border-b border-dotted border-warning-mark">{shown}</span>
      ) : (
        shown
      )}
    </td>
  );
}
