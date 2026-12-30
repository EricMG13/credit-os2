import { useId, useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { appFailureMessage, appPermissionDenied, evaluateTrialGrid } from "./appsApi";
import type {
  AppDefinition,
  TrialCell,
  TrialDocument,
  TrialGrid,
  TrialGridRequest,
} from "./appsApi";

type FixtureEdits = { replaced: boolean; denied: boolean };
type TrialInputs = { definition: AppDefinition; revision: number };
type TrialResult = TrialInputs & { grid: TrialGrid };

const statusColors = {
  not_attempted: "gray",
  refused: "error",
  unreadable_evidence: "warning",
  absent_full_search: "gap",
  found: "success",
} as const;

function sampleDocuments(definition: AppDefinition, edits: FixtureEdits): TrialDocument[] {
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

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isTrialDocument(value: unknown): value is TrialDocument {
  if (!isRecord(value) || Object.keys(value).length !== 7) return false;
  const { docId, label, revision, contentSha256, access, readability, clauses } = value;
  return (
    typeof docId === "string" &&
    !!docId.trim() &&
    typeof label === "string" &&
    typeof revision === "string" &&
    !!revision.trim() &&
    typeof contentSha256 === "string" &&
    /^[a-f0-9]{64}$/i.test(contentSha256) &&
    (access === "permitted" || access === "denied") &&
    (readability === "readable" || readability === "unreadable") &&
    isRecord(clauses) &&
    Object.values(clauses).every((clause) => clause === null || typeof clause === "string")
  );
}

// JSON.parse checks the grammar first. Here only object boundaries and member names matter.
function hasDuplicateJsonKeys(text: string): boolean {
  const objects: Set<string>[] = [];
  for (const [token, name, colon] of text.matchAll(/("(?:[^"\\]|\\.)*")(\s*:)?|[{}]/g)) {
    if (token === "{") objects.push(new Set<string>());
    else if (token === "}") objects.pop();
    else if (name && colon) {
      const key = JSON.parse(name) as string;
      const keys = objects.at(-1);
      if (keys?.has(key)) return true;
      keys?.add(key);
    }
  }
  return false;
}

function parseDocuments(json: string): { documents: TrialDocument[] } | { error: string } {
  let raw: unknown;
  try {
    raw = JSON.parse(json);
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    return { error: "Enter valid JSON containing an array of supplied documents." };
  }
  if (hasDuplicateJsonKeys(json))
    return { error: "Supplied documents JSON contains duplicate object keys." };
  if (!Array.isArray(raw) || raw.length < 1 || raw.length > 20)
    return { error: "Supply a JSON array of 1 to 20 documents." };
  if (!raw.every(isTrialDocument))
    return {
      error: "Each document needs ID, label, revision, SHA-256, access, readability and clauses.",
    };
  if (new Set(raw.map(({ docId }) => docId)).size !== raw.length)
    return { error: "Each supplied document must have a unique docId." };
  return { documents: raw };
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

export function TrialGridPanel({
  definition,
  onAccessError,
}: {
  definition: AppDefinition;
  onAccessError?: (failure: unknown) => void;
}) {
  const modeName = useId();
  const [sample, setSample] = useState(true);
  const [supplied, setSupplied] = useState("");
  const [edits, setEdits] = useState<FixtureEdits>({ replaced: false, denied: false });
  const [result, setResult] = useState<TrialResult>();
  const [failure, setFailure] = useState<TrialInputs & { message: string }>();
  const [busy, setBusy] = useState(false);
  const [inputRev, setInputRev] = useState(0);
  const bump = () => {
    setInputRev((rev) => rev + 1);
  };
  // Keep earlier cells for rechecks, but only display a result for the current inputs.
  const grid =
    result?.definition === definition && result.revision === inputRev ? result.grid : undefined;
  const failed = failure?.definition === definition && failure.revision === inputRev;
  const offer = !busy && !failed && grid?.bulkOfferAllowed === true;
  const canConfirm = !busy && !failed && !!grid?.trialReceipt && grid.remainingCount > 0 && !offer;

  async function run(trialConfirmed: boolean) {
    if (busy || !definition.blocks.length || (trialConfirmed && !canConfirm)) return;
    const inputs = { definition, revision: inputRev };
    const parsed = sample
      ? { documents: sampleDocuments(definition, edits) }
      : parseDocuments(supplied);
    if ("error" in parsed) {
      setFailure({ ...inputs, message: parsed.error });
      return;
    }
    setBusy(true);
    setFailure(undefined);
    try {
      const next = await evaluateTrialGrid({
        definition,
        documents: parsed.documents,
        priorCells: priorCells(result?.grid),
        trialConfirmed,
        ...(trialConfirmed ? { trialReceipt: grid?.trialReceipt } : {}),
      });
      setResult({ ...inputs, grid: next });
    } catch (error) {
      if (appPermissionDenied(error)) setResult(undefined);
      onAccessError?.(error);
      setFailure({
        ...inputs,
        message: appFailureMessage(error, "The Trial-3 request failed. Run Trial-3 to try again."),
      });
    } finally {
      setBusy(false);
    }
  }

  function switchMode(useSample: boolean) {
    setSample(useSample);
    bump();
    setResult(undefined);
    setFailure(undefined);
  }

  return (
    <section
      aria-label="Trial-3 document grid"
      aria-busy={busy}
      className="grid max-h-96 gap-3 overflow-auto bg-surface-card p-3 text-small"
    >
      <fieldset disabled={busy} className="flex flex-wrap gap-x-4 gap-y-2">
        <legend className="font-semibold">Trial-3 documents</legend>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name={modeName}
            checked={sample}
            onChange={() => {
              switchMode(true);
            }}
          />
          Offline sample
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name={modeName}
            checked={!sample}
            onChange={() => {
              switchMode(false);
            }}
          />
          Supplied documents
        </label>
      </fieldset>
      {sample ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className="w-full">
            Sample fixture only — operational bulk requires supplied documents
          </p>
          <Button
            size="sm"
            color="secondary"
            isDisabled={busy}
            onPress={() => {
              setEdits({ ...edits, replaced: !edits.replaced });
              bump();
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
                bump();
              }}
            />
            Deny access to L1
          </label>
        </div>
      ) : (
        <label className="grid gap-1">
          Supplied Trial-3 documents JSON
          <textarea
            aria-label="Supplied Trial-3 documents JSON"
            className="rounded-md border border-border-control bg-surface-card p-2 font-mono"
            rows={4}
            value={supplied}
            disabled={busy}
            onChange={(event) => {
              setSupplied(event.target.value);
              bump();
            }}
          />
        </label>
      )}
      {!definition.blocks.length && <p>Add a block in Composer to run the trial.</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          isDisabled={busy || !definition.blocks.length}
          onPress={() => {
            void run(false);
          }}
        >
          {result && !grid ? "Recheck changed" : "Run Trial-3"}
        </Button>
        <Button
          size="sm"
          color="secondary"
          isDisabled={!canConfirm}
          onPress={() => {
            void run(true);
          }}
        >
          Confirm Trial-3 &amp; unlock bulk
        </Button>
        <span role="status">{offer ? "Bulk offered" : "Bulk locked until Trial-3 confirmed"}</span>
        {offer && (
          <Badge size="sm" color={sample ? "gray" : "success"}>
            {sample ? "Sample confirmation only (offline fixture)" : "Operational bulk eligible"}
          </Badge>
        )}
      </div>
      {failed && <p role="alert">{failure.message}</p>}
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
