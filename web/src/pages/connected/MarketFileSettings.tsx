import { useEffect, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { request } from "./api";
import { useResource } from "./useResource";

const API = "/connected/admin/market";
const BAND_LABELS = {
  leverage: "Gross or net leverage (x)",
  cover: "Interest cover (x)",
  fcf_debt: "Free cash flow / debt (%)",
  liquidity: "Liquidity / near-term debt (x)",
  covenant_headroom: "Covenant headroom (%)",
} as const;
type Band = keyof typeof BAND_LABELS;
type Options = {
  path: string;
  interval_minutes: number;
  enabled: boolean;
  bands: Record<Band, [number, number]>;
};
type Read = { read_at: string; row_count: number | null; error: string | null };
type Status = {
  options: Options;
  last_read: string | null;
  last_error: string | null;
  row_count: number | null;
  stale: boolean;
  history: Read[];
  unmatched: { line: number; issuer: string; ticker: string; cik: string; instrument: string }[];
};

const FIELD =
  "min-h-10 w-full rounded-ds-sm border border-border-control bg-surface-card px-3 py-2 text-body text-text-primary outline-focus-ring focus-visible:outline-2";
const LABEL = "grid min-w-0 gap-1 text-small font-medium text-text-primary";
const GROUP = "grid gap-3 rounded-ds-md border border-border-subtle p-4";
const SUMMARY =
  "cursor-pointer rounded-ds-xs text-small font-medium text-text-primary outline-focus-ring focus-visible:outline-2";
const read = (signal: AbortSignal) => request<Status>(API, { signal });

function when(value: string | null) {
  if (!value) return "No successful read";
  return new Date(value).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
}

function TemperatureBands({
  bands,
  update,
}: {
  bands: Options["bands"];
  update: (key: Band, index: 0 | 1, value: number) => void;
}) {
  const keys = Object.keys(BAND_LABELS) as Band[];
  return (
    <details className={GROUP}>
      <summary className={SUMMARY}>Credit temperature bands</summary>
      <div className="mt-3 grid gap-3">
        {keys.map((key) => (
          <fieldset key={key} className="grid min-w-0 grid-cols-2 gap-3">
            <legend className="mb-1 text-small font-semibold text-text-primary">
              {BAND_LABELS[key]}
            </legend>
            {(["Warm", "Hot"] as const).map((label, index) => {
              const position = index === 0 ? 0 : 1;
              const value = bands[key][position];
              return (
                <label className={LABEL} key={label}>
                  {label}
                  <input
                    className={FIELD}
                    aria-label={BAND_LABELS[key] + " " + label.toLowerCase()}
                    required
                    type="number"
                    step="any"
                    value={Number.isFinite(value) ? value : ""}
                    onChange={(event) => {
                      update(key, position, event.currentTarget.valueAsNumber);
                    }}
                  />
                </label>
              );
            })}
          </fieldset>
        ))}
      </div>
    </details>
  );
}

function MarketReadStatus({ status }: { status: Status }) {
  return (
    <div className="grid min-w-0 gap-3">
      <dl className="grid grid-cols-2 gap-3 border-t border-border-hairline pt-3 text-small">
        <div>
          <dt className="text-text-tertiary">Last successful read (UTC)</dt>
          <dd className="font-medium text-text-primary">
            {when(status.last_read)}
            {status.stale && <span className="ml-2 text-warning-text">Stale</span>}
          </dd>
        </div>
        <div>
          <dt className="text-text-tertiary">Instrument rows</dt>
          <dd className="font-medium tabular-nums">{status.row_count ?? "–"}</dd>
        </div>
      </dl>
      {status.last_error && (
        <p className="text-small text-error-text">Last read failed. {status.last_error}</p>
      )}
      {status.history.length > 0 && (
        <details className={GROUP}>
          <summary className={SUMMARY}>Read history</summary>
          <ul className="mt-2 grid divide-y divide-border-hairline">
            {status.history.map((item, index) => (
              <li className="grid gap-1 py-2 text-small" key={item.read_at + String(index)}>
                <span>{when(item.read_at)} UTC</span>
                <span className={item.error ? "text-error-text" : "text-text-secondary"}>
                  {item.error ??
                    `${String(item.row_count)} instrument ${item.row_count === 1 ? "row" : "rows"}`}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {status.unmatched.length > 0 && (
        <details className={GROUP}>
          <summary className={SUMMARY}>Unmatched instruments · {status.unmatched.length}</summary>
          <ul className="mt-2 divide-y divide-border-hairline">
            {status.unmatched.map(({ line, issuer, ticker, cik, instrument }) => (
              <li key={line} className="py-2 text-small wrap-anywhere">
                {[issuer, ticker, cik, instrument, `Row ${String(line)}`]
                  .filter(Boolean)
                  .join(" · ")}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function MarketForm({ initial }: { initial: Status }) {
  const [draft, setDraft] = useState(initial.options);
  const [status, setStatus] = useState(initial);
  const [pending, setPending] = useState<"save" | "refresh" | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const update = async (action: "save" | "refresh") => {
    setPending(action);
    setError("");
    setMessage("");
    try {
      const updated = await request<Status>(
        API,
        action === "save"
          ? {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(draft),
            }
          : undefined,
      );
      setStatus(updated);
      if (action === "save") setMessage("Market file settings saved.");
      else setMessage("Market file status refreshed.");
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "Could not update market file settings.",
      );
    } finally {
      setPending(null);
    }
  };
  return (
    <>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void update("save");
        }}
        className="grid gap-4"
      >
        <label className={LABEL}>
          Market file path
          <input
            className={FIELD}
            type="text"
            autoComplete="off"
            spellCheck={false}
            maxLength={4096}
            required={draft.enabled}
            value={draft.path}
            onChange={(event) => {
              setDraft({ ...draft, path: event.currentTarget.value });
            }}
          />
          <span className="text-caption font-normal text-text-tertiary">
            Absolute path to a CSV or XLSX file.
          </span>
        </label>
        <div className="flex flex-wrap items-end gap-4">
          <label className={LABEL}>
            Read interval (minutes)
            <input
              className={FIELD}
              type="number"
              required
              min={15}
              max={1440}
              value={Number.isFinite(draft.interval_minutes) ? draft.interval_minutes : ""}
              onChange={(event) => {
                setDraft({ ...draft, interval_minutes: event.currentTarget.valueAsNumber });
              }}
            />
          </label>
          <label className="flex min-h-10 items-center gap-2 text-small font-medium">
            <input
              type="checkbox"
              checked={draft.enabled}
              className="size-4 accent-action"
              onChange={(event) => {
                setDraft({ ...draft, enabled: event.currentTarget.checked });
              }}
            />
            Enable scheduled reads
          </label>
        </div>
        <TemperatureBands
          bands={draft.bands}
          update={(key, position, value) => {
            const pair = [...draft.bands[key]] as [number, number];
            pair[position] = value;
            setDraft({ ...draft, bands: { ...draft.bands, [key]: pair } });
          }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" size="sm" isDisabled={pending !== null}>
            {pending === "save" ? "Saving…" : "Save settings"}
          </Button>
          <Button
            type="button"
            size="sm"
            color="secondary"
            isDisabled={pending !== null}
            onPress={() => void update("refresh")}
          >
            {pending === "refresh" ? "Refreshing…" : "Refresh status"}
          </Button>
          <span role="status" className="text-small text-text-secondary">
            {message}
          </span>
        </div>
        {error && (
          <p role="alert" className="text-small text-error-text">
            {error}
          </p>
        )}
      </form>
      <MarketReadStatus status={status} />
    </>
  );
}

export function MarketFileSettings() {
  const { value, error, retry } = useResource(read);
  useEffect(() => {
    if (window.location.hash === "#market-file")
      document.getElementById("market-file")?.scrollIntoView();
  }, []);
  return (
    <section
      aria-labelledby="market-file"
      className="grid min-w-0 gap-4 border-t border-border-hairline pt-5"
    >
      <h2 id="market-file" className="scroll-mt-16 font-display text-h3 text-text-primary">
        Market file
      </h2>
      {value ? (
        <MarketForm initial={value} />
      ) : !error ? (
        <p role="status" className="text-small text-text-secondary">
          Loading market file settings…
        </p>
      ) : null}
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}{" "}
          <Button color="link-gray" onPress={retry}>
            Try again
          </Button>
        </p>
      )}
    </section>
  );
}
