import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { evaluateTrialGrid } from "./appsApi";
import type {
  AppDefinition,
  TrialCell,
  TrialDocument,
  TrialGrid,
  TrialGridRequest,
} from "./appsApi";

type FixtureEdits = { replaced: boolean; denied: boolean };
type TrialInputs = { definition: AppDefinition; edits: FixtureEdits };
type TrialResult = TrialInputs & { grid: TrialGrid };

const statusColors = {
  not_attempted: "gray",
  refused: "error",
  unreadable_evidence: "warning",
  absent_full_search: "gap",
  found: "success",
} as const;

function sampleDocuments({ definition, edits }: TrialInputs): TrialDocument[] {
  return [1, 2, 3, 4, 5].map((number) => {
    const id = String(number);
    const replaced = number === 2 && edits.replaced;
    const value = number === 1 ? null : replaced ? "3.75x" : "4.50x";
    return {
      docId: `L${id}`,
      label: `Loan ${id}`,
      revision: replaced ? "rev-2" : "rev-1",
      contentSha256: (replaced ? "a" : id).repeat(64),
      access: number === 1 && edits.denied ? "denied" : "permitted",
      readability: number === 2 && !replaced ? "unreadable" : "readable",
      clauses: Object.fromEntries(definition.blocks.map(({ blockId }) => [blockId, value])),
    };
  });
}

function priorCells(grid?: TrialGrid): TrialGridRequest["priorCells"] {
  if (!grid) return undefined;
  return Object.fromEntries(
    grid.rows
      .filter(({ rowStatus }) => rowStatus === "evaluated")
      .map(({ docId, cells }) => [
        docId,
        Object.fromEntries(cells.map((cell) => [cell.blockId, cell])),
      ]),
  );
}

export function TrialGridPanel({ definition }: { definition: AppDefinition }) {
  const [edits, setEdits] = useState<FixtureEdits>({ replaced: false, denied: false });
  const [result, setResult] = useState<TrialResult>();
  const [failure, setFailure] = useState<TrialInputs>();
  const [busy, setBusy] = useState(false);
  // Keep earlier cells for rechecks, but only display a result for the current inputs.
  const grid =
    result?.definition === definition && result.edits === edits ? result.grid : undefined;
  const failed = failure?.definition === definition && failure.edits === edits;
  const offer = !busy && !failed && grid?.bulkOfferAllowed === true;
  const canConfirm = !busy && !failed && !!grid?.trialReceipt && grid.remainingCount > 0 && !offer;

  async function run(trialConfirmed: boolean) {
    if (busy || !definition.blocks.length || (trialConfirmed && !canConfirm)) return;
    const inputs = { definition, edits };
    setBusy(true);
    setFailure(undefined);
    try {
      const next = await evaluateTrialGrid({
        definition,
        documents: sampleDocuments(inputs),
        priorCells: priorCells(result?.grid),
        trialConfirmed,
        ...(trialConfirmed ? { trialReceipt: grid?.trialReceipt } : {}),
      });
      setResult({ ...inputs, grid: next });
    } catch {
      setFailure(inputs);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-label="Trial-3 document grid"
      aria-busy={busy}
      className="grid max-h-96 gap-3 overflow-auto bg-surface-card p-3 text-small"
    >
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-semibold">Offline sample documents</p>
        <Button
          size="sm"
          color="secondary"
          isDisabled={busy}
          onPress={() => {
            setEdits({ ...edits, replaced: !edits.replaced });
          }}
        >
          {edits.replaced ? "Restore L2" : "Replace L2"}
        </Button>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={edits.denied}
            disabled={busy}
            onChange={(event) => {
              setEdits({ ...edits, denied: event.target.checked });
            }}
          />
          Deny access to L1
        </label>
      </div>
      {!definition.blocks.length && <p>Add a block in Composer to run the trial.</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          isDisabled={busy || !definition.blocks.length}
          onPress={() => void run(false)}
        >
          {result && !grid ? "Recheck changed" : "Run Trial-3"}
        </Button>
        <Button size="sm" color="secondary" isDisabled={!canConfirm} onPress={() => void run(true)}>
          Confirm Trial-3 &amp; unlock bulk
        </Button>
        <span role="status">{offer ? "Bulk offered" : "Bulk locked until Trial-3 confirmed"}</span>
      </div>
      {failed && <p role="alert">The Trial-3 request failed. Run Trial-3 to try again.</p>}
      {grid && <GridResults grid={grid} />}
    </section>
  );
}

function GridResults({ grid }: { grid: TrialGrid }) {
  return (
    <>
      <div
        className="flex flex-wrap gap-x-4 gap-y-1 rounded-md bg-surface-subtle p-2 tabular-nums"
        role="status"
      >
        <span>Model calls: {grid.modelCalls}</span>
        <span>
          Trial: {grid.trialCount} / {grid.trialLimit}
        </span>
        <span>Queued for bulk: {grid.remainingCount}</span>
        <span>Rechecked: {grid.recheckedCount}</span>
      </div>
      <div className="overflow-x-auto rounded-md border border-border-hairline">
        <table aria-label="Trial-3 results" className="w-full text-left">
          <thead className="bg-surface-subtle">
            <tr>
              <th scope="col" className="p-2">
                Document
              </th>
              <th scope="col" className="p-2">
                Status
              </th>
              {grid.columns.map((id) => (
                <th key={id} scope="col" className="p-2 break-all">
                  {id}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border-hairline">
            {grid.rows.map((row) => (
              <tr key={row.docId} className="align-top">
                <th scope="row" className="p-2">
                  <div>{row.docId}</div>
                  <span className="font-normal">{row.label}</span>
                </th>
                <td className="p-2">
                  <Badge size="sm">
                    {row.rowStatus === "evaluated" ? "Evaluated" : "Queued for bulk"}
                  </Badge>
                </td>
                {row.cells.map((cell) => (
                  <ResultCell key={cell.blockId} cell={cell} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function ResultCell({ cell }: { cell: TrialCell }) {
  return (
    <td className="p-2">
      <div className="grid justify-items-start gap-1">
        <Badge size="sm" color={statusColors[cell.status]}>
          {cell.statusLabel}
        </Badge>
        {cell.valueText !== null && (
          <span className="font-semibold tabular-nums">{cell.valueText}</span>
        )}
        {cell.resultId !== null && <code className="text-caption">{cell.resultId}</code>}
        {cell.reused && (
          <Badge size="sm" color="success">
            Reused
          </Badge>
        )}
        {cell.replacedPriorResultId && (
          <Badge size="sm">Replaced {cell.replacedPriorResultId}</Badge>
        )}
      </div>
    </td>
  );
}
