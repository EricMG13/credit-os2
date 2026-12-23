import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode, SubmitEvent } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alert } from "@/components/alert/Alert";
import { DataTable } from "@/components/application/table/data-table";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { PATHWAYS, RequestError } from "../../connected/api";
import AdminTabFrame from "../AdminTabFrame";
import { capEditError, loadSpend, saveCap } from "./spendControlsApi";
import type { PathwayCap, SpendProjection } from "./spendControlsApi";

const REVEAL_KEY = "credit-os.admin.reveal-usd";
const STATES = [
  ["settled", "Settled"],
  ["held", "Held"],
  ["unknown", "Unknown exposure"],
] as const;
const SERVICES = [
  ["cpos", "CP-OS", "var(--color-chart-1)"],
  ["iq", "IQ", "var(--color-chart-2)"],
  ["signal", "Signal AI", "var(--color-chart-4)"],
] as const;
const NOTE = "max-w-[74ch] text-small text-text-small-strong";
const FIELD = "min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-3";
const TICK = { fill: "var(--color-text-secondary)", fontSize: 12 };
const STACK = { stackId: "usd", isAnimationActive: false };

function storedReveal() {
  try {
    return window.sessionStorage.getItem(REVEAL_KEY) === "true";
  } catch (error) {
    console.warn("Admin USD preference could not be read", error);
    return false;
  }
}

function usd(value: string | null, masked = false) {
  return masked || value === null ? "—" : `USD ${value}`;
}

function authMessage(error: unknown) {
  if (!(error instanceof RequestError) || (error.status !== 401 && error.status !== 403)) return;
  return error.status === 401 || error.message === "auth_required"
    ? "Sign in as an Admin to access spend and controls. Sign-in must be enabled."
    : "Only authenticated Admins can access spend and controls.";
}

type SpendRow = { id: string; name: string; amounts: string[]; action?: ReactNode };
type SpendTableProps = {
  title: string;
  columns: readonly string[];
  rows: SpendRow[];
  masked: boolean;
};
function SpendTable({ title, columns, rows, masked }: SpendTableProps) {
  return (
    <DataTable
      label={title}
      rows={rows}
      rowId={(row) => row.id}
      columns={columns.map((header, index) => ({
        key: header,
        header,
        pinned: index === 0,
        numeric: index > 0 && header !== "Controls",
        cell: (row: SpendRow) => {
          if (index === 0) return row.name;
          if (header === "Controls") return row.action;
          return usd(row.amounts[index - 1] ?? null, masked);
        },
      }))}
    />
  );
}

function SpendChart({ services, masked }: Pick<SpendProjection, "services"> & { masked: boolean }) {
  useEffect(
    () => () => {
      if (!document.querySelector(".recharts-wrapper"))
        document.getElementById("recharts_measurement_span")?.remove();
    },
    [masked],
  );
  if (masked) return <p className={NOTE}>USD chart masked while Hide USD is enabled</p>;
  if (!services) return <p className={NOTE}>Service breakdown is unavailable.</p>;

  const rows = STATES.map(([key, bucket]) => ({
    bucket,
    cpos: Number(services.cpos[key]),
    iq: Number(services.iq[key]),
    signal: Number(services.signal[key]),
  }));
  if (rows.some((row) => SERVICES.some(([key]) => !Number.isFinite(row[key])))) {
    return <p role="alert">The service breakdown is outside the chart’s range.</p>;
  }

  return (
    <>
      <div className="h-52 min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ left: 12, right: 12 }}>
            <XAxis dataKey="bucket" tick={TICK} />
            <YAxis width={84} tickFormatter={(tick: number) => usd(String(tick))} tick={TICK} />
            <Tooltip
              content={({ active, label, payload }) => {
                if (!active || payload.length === 0) return null;
                const state = STATES.find(([, name]) => name === label);
                if (!state) return null;
                return (
                  <div className="rounded-ds-sm border border-border-container bg-surface-card p-3 text-small tabular-nums">
                    {SERVICES.map(([key, name]) => (
                      <div key={key}>
                        {name} · {usd(services[key][state[0]])}
                      </div>
                    ))}
                  </div>
                );
              }}
            />
            {SERVICES.map(([key, name, fill]) => (
              <Bar key={key} dataKey={key} name={name} fill={fill} {...STACK} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-2 text-small text-text-small-strong">
        {SERVICES.map(([key, name, fill]) => (
          <li key={key} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="size-3 rounded-ds-xs"
              style={{ backgroundColor: fill }}
            />
            {name}
          </li>
        ))}
      </ul>
      <details className="text-small text-text-small-strong">
        <summary className="min-h-8 cursor-pointer py-2">Exact amounts by service</summary>
        <SpendTable
          title="Amounts by service"
          columns={["Service", ...STATES.map(([, name]) => name)]}
          rows={SERVICES.map(([key, name]) => ({
            id: key,
            name,
            amounts: STATES.map(([state]) => services[key][state]),
          }))}
          masked={false}
        />
      </details>
    </>
  );
}

type CapActions = { reload: (saved: boolean) => void; onAuthError: (message: string) => void };

function CapEditor({
  cap,
  masked,
  cancel,
  reload,
  onAuthError,
}: { cap: PathwayCap; masked: boolean; cancel: () => void } & CapActions) {
  const id = useId();
  const [capUsd, setCapUsd] = useState(cap.cap);
  const [reason, setReason] = useState("");
  const [review, setReview] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mustReload, setMustReload] = useState(false);
  const pending = useRef(false);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (masked || pending.current || mustReload) return;
    const nextCap = capUsd.trim();
    const why = reason.trim();
    const invalid = capEditError(nextCap, why, cap);
    setError(invalid);
    if (invalid) return;
    if (!review) {
      setReview(true);
      return;
    }
    pending.current = true;
    setBusy(true);
    try {
      await saveCap(cap.pathway, nextCap, why);
      reload(true);
    } catch (failure) {
      const message = authMessage(failure);
      if (message) onAuthError(message);
      else {
        setMustReload(true);
        setError("The cap update could not be confirmed. Reload before retrying.");
      }
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  if (masked) return null;
  return (
    <form
      aria-labelledby={id}
      className="mt-3 grid max-w-xl gap-3 rounded-ds-sm border border-border-container bg-surface-card p-4 text-small"
      method="post"
      onSubmit={(event) => {
        void submit(event);
      }}
    >
      <h4 id={id} className="font-semibold">
        Edit cap for {PATHWAYS[cap.pathway]?.label ?? cap.pathway}
      </h4>
      {review ? (
        <div className="grid gap-1 tabular-nums">
          <p>Current cap {usd(cap.cap)}</p>
          <p>New cap {usd(capUsd.trim())}</p>
          <p className="wrap-anywhere">Reason · {reason.trim()}</p>
        </div>
      ) : (
        <>
          <label className="grid gap-1">
            New cap in USD
            <input
              name="cap_usd"
              className={`w-full max-w-56 tabular-nums ${FIELD}`}
              inputMode="decimal"
              maxLength={64}
              value={capUsd}
              onChange={(event) => {
                setCapUsd(event.currentTarget.value);
              }}
              required
            />
          </label>
          <label className="grid gap-1">
            Reason
            <textarea
              name="reason"
              className={`py-2 ${FIELD}`}
              rows={2}
              value={reason}
              onChange={(event) => {
                setReason(event.currentTarget.value);
              }}
              required
            />
          </label>
        </>
      )}
      {error ? <p role="alert">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" type="submit" isDisabled={busy || mustReload}>
          {review ? "Confirm cap update" : "Review change"}
        </Button>
        <Button
          size="sm"
          color="secondary"
          isDisabled={busy}
          onPress={() => {
            if (mustReload) {
              reload(false);
            } else if (review) {
              setReview(false);
              setError("");
            } else {
              cancel();
            }
          }}
        >
          {mustReload ? "Reload spend and controls" : review ? "Back to edit" : "Cancel"}
        </Button>
      </div>
    </form>
  );
}

function SpendDetails({
  data,
  masked,
  ...actions
}: { data: SpendProjection; masked: boolean } & CapActions) {
  const [selected, setSelected] = useState<string>();
  const cap = data.caps?.find((row) => row.pathway === selected);
  const metrics = [
    ...STATES.map(([key, label]) => [label, data.totals[key]] as const),
    ["IQ budget remaining", data.iqRemaining],
    ["Signal AI budget remaining", data.signalRemaining],
  ] as const;
  return (
    <>
      <dl className="grid gap-px overflow-hidden rounded-ds-sm border border-border-container bg-surface-subtle sm:grid-cols-2 xl:grid-cols-5">
        {metrics.map(([name, value]) => (
          <div className="grid gap-1 bg-surface-card p-4" key={name}>
            <dt className="text-small text-text-small-strong">{name}</dt>
            <dd className="text-body font-semibold break-all tabular-nums">{usd(value, masked)}</dd>
          </div>
        ))}
      </dl>
      <section className="grid min-w-0 gap-3 rounded-ds-sm border border-border-container p-4">
        <h3 className="font-semibold">Spend by service</h3>
        <SpendChart services={data.services} masked={masked} />
      </section>
      <section className="grid min-w-0 gap-2">
        <h3 className="font-semibold">Spend by analyst</h3>
        {data.analysts?.length ? (
          <SpendTable
            title="Spend by analyst"
            columns={["Analyst", ...STATES.map(([, name]) => name)]}
            rows={data.analysts.map((row) => ({
              id: row.id,
              name: row.name,
              amounts: STATES.map(([key]) => row[key]),
            }))}
            masked={masked}
          />
        ) : (
          <p className={NOTE}>
            {data.analysts ? "No analyst spend recorded." : "Analyst breakdown is unavailable."}
          </p>
        )}
      </section>
      <section className="grid min-w-0 gap-2">
        <h3 className="font-semibold">Pathway caps</h3>
        {data.caps?.length ? (
          <SpendTable
            title="Pathway caps"
            columns={["Pathway", "Current cap", "Ruled ceiling", "Controls"]}
            rows={data.caps.map((row) => {
              const name = PATHWAYS[row.pathway]?.label ?? row.pathway;
              return {
                id: row.pathway,
                name,
                amounts: [row.cap, row.ceiling],
                action: masked ? (
                  "—"
                ) : (
                  <Button
                    size="sm"
                    color="secondary"
                    aria-label={`Edit cap for ${name}`}
                    isDisabled={cap !== undefined}
                    onPress={() => {
                      setSelected(row.pathway);
                    }}
                  >
                    Edit cap
                  </Button>
                ),
              };
            })}
            masked={masked}
          />
        ) : (
          <p className={NOTE}>
            {data.caps
              ? "No pathway caps returned."
              : "Current caps and ruled ceilings are unavailable."}
          </p>
        )}
        {cap ? (
          <CapEditor
            key={cap.pathway}
            cap={cap}
            masked={masked}
            cancel={() => {
              setSelected(undefined);
            }}
            {...actions}
          />
        ) : null}
      </section>
      <section className="grid min-w-0 gap-2">
        <h3 className="font-semibold">IQ settlements</h3>
        {data.holds?.length ? (
          <SpendTable
            title="Unknown IQ holds"
            columns={["Hold", "Reserved max", "Observed partial"]}
            rows={data.holds.map((hold) => ({
              id: hold.id,
              name: hold.id,
              amounts: [hold.reserved, hold.observed],
            }))}
            masked={masked}
          />
        ) : null}
        <p className={NOTE}>Exact USD settlement is not available yet.</p>
        <a className="flex min-h-8 w-fit items-center text-text-link underline" href="/iq/admin">
          Settle by percentage in IQ Admin
        </a>
      </section>
    </>
  );
}

export default function SpendControlsTab() {
  const [hideUsd, setHideUsd] = useState(() => !storedReveal());
  const [data, setData] = useState<SpendProjection>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const pending = useRef(false);

  function clearSpend(message: string) {
    setData(undefined);
    setNotice("");
    setError(message);
  }

  function reload(saved: boolean) {
    if (pending.current) return;
    pending.current = true;
    setLoading(true);
    clearSpend("");
    if (saved) setNotice("Cap update saved.");
    void loadSpend()
      .then(setData)
      .catch((failure: unknown) => {
        setNotice("");
        setError(authMessage(failure) ?? "Spend and controls could not be loaded. Try again.");
      })
      .finally(() => {
        pending.current = false;
        setLoading(false);
      });
  }
  function load() {
    reload(false);
  }

  return (
    <AdminTabFrame
      title="Spend and controls"
      description="Review this month’s provider spend, unknown exposure and limits for new runs."
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex min-h-8 w-fit items-center gap-2 text-small text-text-small-strong">
          <input
            type="checkbox"
            className="size-4 accent-action"
            checked={hideUsd}
            onChange={(event) => {
              const checked = event.currentTarget.checked;
              setHideUsd(checked);
              try {
                window.sessionStorage.setItem(REVEAL_KEY, String(!checked));
              } catch (failure) {
                console.warn("Admin USD preference could not be saved", failure);
              }
            }}
          />
          Hide USD
        </label>
        {!data ? (
          <Button size="sm" isDisabled={loading} onPress={load}>
            {error ? "Retry" : "Load spend and controls"}
          </Button>
        ) : null}
      </div>
      {notice ? <p role="status">{notice}</p> : null}
      {loading ? (
        <div role="status" aria-label="Loading spend and controls">
          <Skeleton lines={3} />
        </div>
      ) : null}
      {error ? <Alert tone="error" title={error} /> : null}
      {data ? (
        <SpendDetails data={data} masked={hideUsd} onAuthError={clearSpend} reload={reload} />
      ) : null}
    </AdminTabFrame>
  );
}
