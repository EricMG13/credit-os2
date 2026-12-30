import { useState, type SyntheticEvent } from "react";
import { Button } from "@/components/base/buttons/button";
import { sub, parseBigDecimal, toExactString } from "@/snapshot/engines/bigDecimal";
import { type DatedCapex, quantizeFourPlaces } from "@/snapshot/engines/datedRunway";
import { field } from "../layout";
import { Tile } from "../report/overview/Tile";
import type { useForecastSandbox } from "./useForecastSandbox";

type Sandbox = ReturnType<typeof useForecastSandbox>;
type Summary = NonNullable<Sandbox["savedCheckpoint"]>["datedLiquidity"];
type Minimum = NonNullable<Summary>["datedMinimum"];
const EMPTY_EDIT = { date: "", amount: "", unit: "" };
const NONE = "Not available";
const STALE_ANNUAL_OMISSION_NOTICE =
  "Annual figures are omitted from new checkpoints because the open report still shows the prior baseline. Reload the report to use the latest annual figures.";
const STALE_BASELINE_DISCLOSURE =
  "Dated liquidity reflects the latest admitted baseline while this open Forecast page still shows an earlier annual baseline. Reload the report to align both comparisons.";
const REBASE_BLOCKERS = new Map([
  ["dated_liquidity_unavailable", "The new baseline has no dated liquidity inputs."],
  ["invalid_unit", "A dated capex unit does not match the new baseline’s reporting unit."],
]);

function DatedMinimum({ minimum }: { minimum: Minimum }) {
  if (!minimum) return null;
  const available = minimum.projectedAvailableLiquidity;
  const measures = [
    ["Cash before draw", minimum.cashBeforeDraw],
    ["Required draw", minimum.drawAmount],
    ["Available liquidity", available ?? NONE],
    ["Shortfall", minimum.shortfallAmount ?? (available === null ? NONE : "None")],
  ];
  return (
    <div className="grid gap-2 rounded-ds-md border border-border-hairline bg-surface-subtle p-3">
      <p className="text-small font-semibold text-text-primary tabular-nums">
        Dated trough · {minimum.eventDate}
      </p>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {measures.map(([label, value]) => (
          <div key={label} className="grid gap-1">
            <dt className="text-small text-text-small-strong">{label}</dt>
            <dd className="text-body font-semibold text-text-primary tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

type CashRow = { periodEndDate: string; baseline: string; scenario: string; difference: string };

function CashComparison({
  rows,
  showScenario = true,
}: {
  rows: CashRow[];
  showScenario?: boolean;
}) {
  if (!rows.length) return null;
  return (
    <table className="w-full table-fixed text-small tabular-nums">
      <caption className="pb-2 text-left font-semibold text-text-primary">Quarter-end cash</caption>
      <thead className="text-text-small-strong">
        <tr>
          <th scope="col" className="py-1 text-left font-medium">
            Date
          </th>
          {(showScenario ? ["Baseline", "Scenario", "Change"] : ["Published baseline"]).map(
            (label) => (
              <th key={label} scope="col" className="px-1 py-1 text-right font-medium">
                {label}
              </th>
            ),
          )}
        </tr>
      </thead>
      <tbody>
        {rows.map(({ periodEndDate, baseline, scenario, difference }) => (
          <tr key={periodEndDate} className="border-t border-border-hairline">
            <th scope="row" className="py-1 text-left font-medium wrap-anywhere">
              {periodEndDate}
            </th>
            {(showScenario ? [baseline, scenario, difference] : [baseline]).map((value, index) => (
              <td key={index} className="px-1 py-1 text-right wrap-anywhere">
                {value}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CapexList({ capex }: { capex: DatedCapex[] }) {
  if (!capex.length) return null;
  return (
    <ul className="grid gap-1 text-small text-text-small-strong tabular-nums">
      {capex.map(({ date, amount, unit }, index) => (
        <li key={index}>
          {date} · {amount} {unit}
        </li>
      ))}
    </ul>
  );
}

function CapexEditor({ sandbox, label }: { sandbox: Sandbox; label: string }) {
  const [edit, setEdit] = useState(EMPTY_EDIT);
  const [index, setIndex] = useState<number>();
  const [revision, setRevision] = useState(sandbox.datedCapex);
  if (revision !== sandbox.datedCapex) {
    setRevision(sandbox.datedCapex);
    setEdit(EMPTY_EDIT);
    setIndex(undefined);
  }

  function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    sandbox.putCapex(edit, index);
  }

  return (
    <form className="grid gap-2" onSubmit={submit} onBlur={sandbox.finishDriverEdit}>
      <div className="grid items-end gap-2 sm:grid-cols-3">
        <label className="grid gap-1 text-small text-text-small-strong">
          Capex date
          <input
            className={`${field} h-9`}
            type="date"
            value={edit.date}
            onChange={(event) => {
              setEdit({ ...edit, date: event.currentTarget.value });
            }}
          />
        </label>
        <label className="grid gap-1 text-small text-text-small-strong">
          Capex amount
          <input
            className={`${field} h-9`}
            inputMode="decimal"
            value={edit.amount}
            onChange={(event) => {
              setEdit({ ...edit, amount: event.currentTarget.value });
            }}
          />
        </label>
        <label className="grid gap-1 text-small text-text-small-strong">
          Capex unit
          <select
            className={`${field} h-9`}
            value={edit.unit}
            onChange={(event) => {
              setEdit({ ...edit, unit: event.currentTarget.value });
            }}
          >
            <option value="">Select unit</option>
            <option value={label}>{label}</option>
          </select>
        </label>
      </div>
      <div className="justify-self-start">
        <Button type="submit" size="sm" color="secondary">
          {index === undefined ? "Add dated capex" : "Apply capex edit"}
        </Button>
      </div>
      {sandbox.datedCapex.length > 0 && (
        <ul className="grid gap-1 text-small text-text-small-strong tabular-nums">
          {sandbox.datedCapex.map((capex, position) => (
            <li key={position} className="flex flex-wrap items-center gap-x-3">
              <span>
                {capex.date} · {capex.amount} {capex.unit}
              </span>
              <Button
                size="sm"
                color="secondary"
                onPress={() => {
                  setEdit({ date: capex.date ?? "", amount: capex.amount, unit: capex.unit });
                  setIndex(position);
                }}
              >
                Edit <span className="sr-only">capex on {capex.date}</span>
              </Button>
              <Button
                size="sm"
                color="secondary"
                onPress={() => {
                  sandbox.removeCapex(position);
                }}
              >
                Remove <span className="sr-only">capex on {capex.date}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}

export function DatedLiquidityCard({ sandbox }: { sandbox: Sandbox }) {
  const { liquidity, schedule, mode } = sandbox;
  if (!liquidity || !schedule) return null;
  if ("error" in liquidity) {
    return (
      <Tile span={12} label="Dated liquidity" title="Dated liquidity">
        <p>{liquidity.error}</p>
      </Tile>
    );
  }
  const { baseline, scenario } = liquidity;
  const projection = mode === "sandbox" ? scenario : baseline;
  const rows = baseline.periods.flatMap((period, index) => {
    const closing = scenario.periods[index]?.endingCash;
    if (closing === undefined) return [];
    const left = parseBigDecimal(period.endingCash);
    const right = parseBigDecimal(closing);
    const difference = left && right ? quantizeFourPlaces(toExactString(sub(right, left))) : NONE;
    return [
      {
        periodEndDate: period.periodEndDate,
        baseline: period.endingCash,
        scenario: closing,
        difference,
      },
    ];
  });
  const unit = schedule.unit.startsWith(`${schedule.currency} `)
    ? schedule.unit
    : `${schedule.currency} ${schedule.unit}`;
  return (
    <Tile span={12} label="Dated liquidity" title="Dated liquidity" kicker={unit}>
      {sandbox.reportBaselineStale && (
        <p role="status">
          {mode === "sandbox" ? STALE_ANNUAL_OMISSION_NOTICE : STALE_BASELINE_DISCLOSURE}
        </p>
      )}
      {projection.disclosures.map((message) => (
        <p key={message}>{message}</p>
      ))}
      <DatedMinimum minimum={projection.datedMinimum} />
      {projection.firstBreachDate && (
        <p className="tabular-nums">First shortfall · {projection.firstBreachDate}</p>
      )}
      {projection.shortfallAmount === null && !projection.disclosures.length && (
        <p className="text-small text-text-small-strong">No shortfall in the dated forecast.</p>
      )}
      <CashComparison rows={rows} showScenario={mode === "sandbox"} />
      {projection.undatedReceipts.length > 0 && (
        <div className="grid gap-1 text-small text-text-small-strong">
          <h3 className="font-semibold text-text-primary">Undated receipts</h3>
          <p>These receipts are excluded from the dated cash projection.</p>
          <ul className="grid gap-1">
            {projection.undatedReceipts.map(({ label, amount }, index) => (
              <li key={index}>
                {label} · {amount} {unit}
              </li>
            ))}
          </ul>
        </div>
      )}
      {mode === "sandbox" && <CapexEditor sandbox={sandbox} label={unit} />}
    </Tile>
  );
}

export function ScenarioCheckpointPanel({ sandbox }: { sandbox: Sandbox }) {
  const { savedCheckpoint: checkpoint, transfer, error, busy } = sandbox;
  const retryable = transfer.status === "checkpoint_only" || transfer.status === "retryable";
  return (
    <Tile span={12} label="Scenario checkpoint" title="Scenario checkpoint">
      {sandbox.unitError && <p role="alert">{sandbox.unitError}</p>}
      {error && <p role="alert">{error}</p>}
      {sandbox.reportBaselineStale &&
        (!sandbox.liquidity || !sandbox.schedule || "error" in sandbox.liquidity) && (
          <p role="status">{STALE_ANNUAL_OMISSION_NOTICE}</p>
        )}
      {checkpoint && (
        <p role="status">
          {checkpoint.title} · Revision {checkpoint.revision}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {sandbox.mode === "sandbox" && (
          <Button size="sm" color="secondary" isDisabled={!sandbox.canUndo} onPress={sandbox.undo}>
            Undo
          </Button>
        )}
        {sandbox.mode === "sandbox" && sandbox.canSaveCheckpoint && (
          <Button
            size="sm"
            isDisabled={busy}
            onPress={() => {
              void sandbox.save();
            }}
          >
            Save checkpoint
          </Button>
        )}
        {checkpoint && transfer.status === "idle" && sandbox.canTransfer && (
          <Button
            size="sm"
            color="secondary"
            isDisabled={busy}
            onPress={() => {
              void sandbox.send();
            }}
          >
            Transfer to Snapshot
          </Button>
        )}
      </div>
      {transfer.status === "checking" && <p role="status">Checking the Snapshot revision.</p>}
      {checkpoint && retryable && (
        <div className="grid justify-items-start gap-2">
          <p role="status">Only the checkpoint is saved.</p>
          {sandbox.canTransfer && sandbox.canRetryTransfer && (
            <Button
              size="sm"
              isDisabled={busy}
              onPress={() => {
                void sandbox.send();
              }}
            >
              Retry transfer
            </Button>
          )}
        </div>
      )}
      {transfer.status === "unavailable" && (
        <p role="status">The Snapshot transfer is unavailable.</p>
      )}
      {transfer.status === "unconfirmed" && (
        <div className="grid justify-items-start gap-2">
          <p role="status">The Snapshot transfer could not be confirmed.</p>
          <Button
            size="sm"
            isDisabled={busy}
            onPress={() => {
              void sandbox.checkTransfer();
            }}
          >
            Check transfer status
          </Button>
        </div>
      )}
      {transfer.status === "version_conflict" && (
        <p role="alert">Snapshot changed since you opened it. Manual reconciliation is required.</p>
      )}
      {transfer.status === "baseline_changed" && (
        <RebaseNotice sandbox={sandbox} conflict={transfer.conflict} />
      )}
      {transfer.status === "transferred" && <TransferReceipt snapshot={transfer.snapshot} />}
    </Tile>
  );
}

function RebaseNotice({
  sandbox,
  conflict,
}: {
  sandbox: Sandbox;
  conflict: Extract<Sandbox["transfer"], { status: "baseline_changed" }>["conflict"];
}) {
  const { checkpointBaseline, currentBaseline, rebasedComparison } = conflict;
  const { datedLiquidity, outputs } = rebasedComparison;
  const blocked = rebasedComparison.blocked?.trim();
  return (
    <div className="grid gap-3">
      <p role="alert">
        {checkpointBaseline.edition === currentBaseline.edition
          ? `Edition ${String(currentBaseline.edition)} has a new published baseline.`
          : `The published baseline changed from edition ${String(checkpointBaseline.edition)} to edition ${String(currentBaseline.edition)}.`}
      </p>
      {blocked && <p role="alert">{REBASE_BLOCKERS.get(blocked) ?? blocked}</p>}
      {(rebasedComparison.annualComparisonUnavailable || outputs.annualComparisonUnavailable) && (
        <p>Annual scenario outputs could not be recalculated for the new baseline.</p>
      )}
      <DatedMinimum minimum={datedLiquidity?.datedMinimum ?? null} />
      {datedLiquidity?.disclosures.map((message) => (
        <p key={message}>{message}</p>
      ))}
      <CashComparison rows={outputs.datedCashComparison} />
      <div className="flex flex-wrap gap-2">
        {!blocked && sandbox.canTransfer && (
          <Button
            size="sm"
            isDisabled={sandbox.busy}
            onPress={() => {
              void sandbox.send(currentBaseline);
            }}
          >
            Accept rebased comparison
          </Button>
        )}
        <Button
          size="sm"
          color="secondary"
          isDisabled={sandbox.busy}
          onPress={sandbox.declineRebase}
        >
          Decline rebase
        </Button>
      </div>
    </div>
  );
}

function TransferReceipt({
  snapshot: { id, receipt },
}: {
  snapshot: Extract<Sandbox["transfer"], { status: "transferred" }>["snapshot"];
}) {
  const { baseline, checkpointId, checkpointRevision } = receipt;
  return (
    <div className="grid gap-2 rounded-ds-md border border-success-edge bg-action-subtle p-3">
      <p role="status" className="text-small font-semibold text-text-primary">
        Saved to Snapshot
      </p>
      <p className="text-small text-text-small-strong">
        Saved checkpoint · Revision {checkpointRevision}
      </p>
      <p className="text-small text-text-small-strong">Baseline · Edition {baseline.edition}</p>
      <CapexList capex={receipt.assumptions.dated_capex} />
      <DatedMinimum minimum={receipt.datedMinimum} />
      <details className="text-small text-text-small-strong wrap-anywhere">
        <summary className="w-fit cursor-pointer rounded-ds-xs outline-focus focus-visible:outline-2">
          Transfer trace
        </summary>
        <dl className="mt-2 grid gap-1">
          <dt>Checkpoint ID</dt>
          <dd>{checkpointId}</dd>
          <dt>Snapshot revision ID</dt>
          <dd>{id}</dd>
          <dt>Run folder</dt>
          <dd>{baseline.runFolder}</dd>
          <dt>Run digest</dt>
          <dd>{baseline.runDigest}</dd>
        </dl>
      </details>
    </div>
  );
}
