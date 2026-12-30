import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type Dispatch,
  type SetStateAction,
} from "react";
import { flushSync } from "react-dom";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Button } from "@/components/base/buttons/button";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { SelectMenu } from "@/components/base/select/select-menu";
import { Expanding } from "@/components/kit/Expanding";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { TextLink } from "@/pages/run/TextLink";
import { postJson, request } from "./api";
import { errorText, useResource } from "./useResource";

const API = "/connected/admin/market";
const BAND_LABELS = {
  leverage: "Gross or net leverage (x)",
  cover: "Interest cover (x)",
  fcf_debt: "Free cash flow / debt (%)",
  liquidity: "Liquidity / near-term debt (x)",
  covenant_headroom: "Covenant headroom (pp)",
} as const;
type Band = keyof typeof BAND_LABELS;
type Options = {
  path: string;
  interval_minutes: number;
  enabled: boolean;
  bands: Record<Band, [number, number]>;
};
type Read = { read_at: string; row_count: number | null; error: string | null };
type TabRead = {
  tab: string;
  result: string;
  rows: number;
  kept: boolean;
  rows_read_at: string | null;
  notes: string[];
};
type Mapping = { tab: string; l1: string; l2: string };
type Flag = {
  figi: string;
  tab: string;
  line: number;
  borrower_name: string;
  issuer: string | null;
  flags: string[];
  failure: string | null;
  returned_name: string | null;
  market_sector: string | null;
  security_type: string | null;
};
type OpenFigi = {
  enabled: boolean;
  state: "idle" | "running";
  last_run: string | null;
  checked_read_at: string | null;
  failures: string[];
  skipped: { tab: string; line: number; reason: string }[];
  flags: Flag[];
};
type Binding = {
  issuer: string;
  name: string;
  figis: string[];
  rows: { tab: string; line: number }[];
};
type Alias = { name: string; borrower_name: string };
type Status = {
  options: Options;
  last_read: string | null;
  last_error: string | null;
  row_count: number | null;
  stale: boolean;
  history: Read[];
  reader: string;
  tabs: TabRead[];
  header_changes: string[];
  notices: string[];
  mapping: Mapping[];
  bics: Record<string, string[]>;
  aliases: Alias[];
  unmatched: { issuer: string; name: string; reason: string }[];
  unmatched_borrowers: string[];
  sector_notes: { tab: string; line: number; l1: string; l2: string; reason: string }[];
  openfigi: OpenFigi;
  bindings: Binding[];
  compactionPending?: boolean;
  compactionNote?: string;
  compactionFailed?: boolean;
  compactionFailures?: number;
  rv_history?: {
    retain: boolean;
    snapshot_count: number;
    earliest_date: string | null;
    latest_date: string | null;
  };
};

/** The status is re-read this often while the OpenFIGI check runs, and at most this many times. */
const POLL_MS = 5000;
const POLL_LIMIT = 1000;

const FIELD =
  "min-h-10 w-full rounded-ds-sm border border-border-control bg-surface-card px-3 py-2 text-body text-text-primary outline-focus-ring focus-visible:outline-2";
const LABEL = "grid min-w-0 gap-1 text-small font-medium text-text-primary";
const CARD = "rounded-ds-md border border-border-subtle p-4";
const HEADING = "text-small font-semibold text-text-primary";
const SWITCH = "flex min-h-10 items-center gap-2 text-small font-medium text-text-primary";
const ALIAS_COLUMNS = "grid grid-cols-2 gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_5rem]";
const SUMMARY = "min-h-8 py-1.5 text-text-primary";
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
  const [open, setOpen] = useState(false);
  const keys = Object.keys(BAND_LABELS) as Band[];
  return (
    <Expanding
      className={CARD}
      triggerClassName={SUMMARY}
      summary="Credit temperature bands"
      open={open}
      onOpenChange={setOpen}
    >
      <div
        className="mt-3 grid gap-3"
        onInvalidCapture={() => {
          if (open) return;
          flushSync(() => {
            setOpen(true);
          });
        }}
      >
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
    </Expanding>
  );
}

/**
 * Orders the replies that set the page's status. Every request takes a ticket when it starts; a
 * reply older than the newest one already applied is dropped, so a poll that was in flight when
 * an action ran cannot put back the state the action changed.
 */
type Sync = {
  begin: () => number;
  /** Applies the reply and returns true, or drops it as stale and returns false. */
  apply: (ticket: number, updated: Status, action: boolean) => boolean;
  /** Whether no newer reply has been applied since this ticket was taken. */
  isCurrent: (ticket: number) => boolean;
  /** Marks an admin action pending; returns the call that marks it finished, told whether its reply was applied. */
  hold: () => (applied: boolean) => void;
  /** Called when an action starts and again when it finishes: every sub-form removes its previous result message. */
  announce: () => void;
  /** Registers a sub-form's message clearer; returns the call that removes it. */
  listen: (clear: () => void) => () => void;
};

/** One admin action: the pending key, the words after it and the server's text when refused. */
function useAdminAction(sync: Sync) {
  const [pending, setPending] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(
    () =>
      sync.listen(() => {
        setError("");
        setMessage("");
      }),
    [sync],
  );
  const run = async (key: string, init: RequestInit | undefined, done: string) => {
    setPending(key);
    sync.announce();
    const ticket = sync.begin();
    const release = sync.hold();
    let applied = false;
    try {
      const updated = await request<Status>(API, init);
      applied = sync.apply(ticket, updated, true);
      sync.announce();
      setMessage(done);
      return updated;
    } catch (failure) {
      sync.announce();
      setError(errorText(failure));
      return null;
    } finally {
      release(applied);
      setPending(null);
    }
  };
  return { pending, message, error, run };
}

function Feedback({ message, error }: { message: string; error: string }) {
  return (
    <>
      <span role="status" className="text-small text-text-small-strong">
        {message}
      </span>
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}
        </p>
      )}
    </>
  );
}

type AdminAction = ReturnType<typeof useAdminAction>;

function MarketReadStatus({
  status,
  refresh,
  busy,
  showRefreshFeedback,
  onRefresh,
}: {
  status: Status;
  refresh: AdminAction;
  busy: boolean;
  showRefreshFeedback: boolean;
  onRefresh: () => void;
}) {
  return (
    <div className={`grid min-w-0 gap-3 ${CARD}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={HEADING}>Read status</h3>
        <Button type="button" size="sm" color="secondary" isDisabled={busy} onPress={onRefresh}>
          {refresh.pending ? "Refreshing…" : "Refresh status"}
        </Button>
      </div>
      <dl className="grid grid-cols-2 gap-3 text-small">
        <div>
          <dt className="text-text-small-strong">Last successful read (UTC)</dt>
          <dd className="font-medium text-text-primary">
            {when(status.last_read)}
            {status.stale && <span className="ml-2 text-warning-text">Stale</span>}
          </dd>
        </div>
        <div>
          <dt className="text-text-small-strong">Instrument rows</dt>
          <dd className="font-medium tabular-nums">{status.row_count ?? "–"}</dd>
        </div>
      </dl>
      {status.last_error && (
        <p className="text-small text-error-text">Last read failed. {status.last_error}</p>
      )}
      {showRefreshFeedback && <Feedback message={refresh.message} error={refresh.error} />}
      {status.history.length > 0 && (
        <Expanding className={CARD} triggerClassName={SUMMARY} summary="Read history">
          <ul className="mt-2 grid divide-y divide-border-hairline">
            {status.history.map((item, index) => (
              <li className="grid gap-1 py-2 text-small" key={item.read_at + String(index)}>
                <span>{when(item.read_at)} UTC</span>
                <span className={item.error ? "text-error-text" : "text-text-small-strong"}>
                  {item.error ??
                    `${String(item.row_count)} instrument ${item.row_count === 1 ? "row" : "rows"}`}
                </span>
              </li>
            ))}
          </ul>
        </Expanding>
      )}
    </div>
  );
}

const TAB_COLUMNS: DataTableColumn<TabRead>[] = [
  { key: "tab", header: "Tab", cell: (row) => row.tab },
  { key: "result", header: "Result", cell: (row) => row.result },
  { key: "rows", header: "Rows", numeric: true, cell: (row) => row.rows },
  { key: "kept", header: "Rows from", cell: (row) => (row.kept ? "An earlier read" : "This read") },
  {
    key: "read",
    header: "Read at (UTC)",
    cell: (row) => (row.rows_read_at ? when(row.rows_read_at) : null),
  },
  { key: "notes", header: "Notes", cell: (row) => row.notes.join(" ") },
];

function Tabs({ status }: { status: Status }) {
  return (
    <>
      {status.tabs.length > 0 && (
        <div className="grid gap-2">
          <h3 className={HEADING}>Tabs read</h3>
          <DataTable
            label="Tabs read"
            columns={TAB_COLUMNS}
            rows={status.tabs}
            rowId={(row) => row.tab}
            rowHeight={32}
          />
        </div>
      )}
      {status.header_changes.length > 0 && (
        <div className="grid gap-2">
          <h3 className={HEADING}>Header changes</h3>
          <ul className="grid divide-y divide-border-hairline">
            {status.header_changes.map((text) => (
              <li key={text} className="py-2 text-small wrap-anywhere">
                {text}
              </li>
            ))}
          </ul>
        </div>
      )}
      {status.notices.length > 0 && (
        <div className="grid gap-2">
          <h3 className={HEADING}>Notices</h3>
          <ul className="grid divide-y divide-border-hairline">
            {status.notices.map((text, index) => (
              <li key={`${String(index)}:${text}`} className="py-2 text-small wrap-anywhere">
                {text}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** A tab title as the backend compares it: case-folded, inner whitespace collapsed. */
const fold = (tab: string) => tab.toLowerCase().split(/\s+/).filter(Boolean).join(" ");

/** One row per tab the reader read, filled from the stored mapping; a stored tab not read stays. */
function mappingRows(status: Status): Mapping[] {
  const stored = new Map(status.mapping.map((row) => [fold(row.tab), row]));
  const read = status.tabs.map((item) => item.tab);
  const readFolded = new Set(read.map(fold));
  const rows = read.map((tab) => {
    const found = stored.get(fold(tab));
    return found ? { ...found, tab } : { tab, l1: "", l2: "" };
  });
  return [...rows, ...status.mapping.filter((row) => !readFolded.has(fold(row.tab)))];
}

function MappingTable({
  status,
  mapping,
  setMapping,
  sync,
}: {
  status: Status;
  mapping: Mapping[];
  setMapping: Dispatch<SetStateAction<Mapping[]>>;
  sync: Sync;
}) {
  const { pending, message, error, run } = useAdminAction(sync);
  if (mapping.length === 0) return null;
  const l1Options = Object.keys(status.bics).map((name) => ({ value: name, label: name }));
  const change = (tab: string, patch: Partial<Mapping>) => {
    setMapping(mapping.map((row) => (row.tab === tab ? { ...row, ...patch } : row)));
  };
  const columns: DataTableColumn<Mapping>[] = [
    { key: "tab", header: "Tab", cell: (row) => row.tab },
    {
      key: "l1",
      header: "L1 sector",
      cell: (row) => (
        <SelectMenu
          label={`${row.tab} L1`}
          labelHidden
          options={l1Options}
          value={row.l1 || null}
          onChange={(value) => {
            change(row.tab, { l1: value, l2: "" });
          }}
        />
      ),
    },
    {
      key: "l2",
      header: "L2 group",
      cell: (row) => (
        <SelectMenu
          label={`${row.tab} L2`}
          labelHidden
          options={
            row.l1
              ? (status.bics[row.l1] ?? []).map((name) => ({ value: name, label: name }))
              : // SelectMenu draws nothing without options, so the disabled control keeps one.
                [{ value: "", label: "Choose an L1 sector first" }]
          }
          disabled={!row.l1}
          value={row.l2 || null}
          onChange={(value) => {
            change(row.tab, { l2: value });
          }}
        />
      ),
    },
  ];
  const complete = (row: Mapping) => row.l1 !== "" && row.l2 !== "";
  const storedFor = (tab: string) => status.mapping.find((row) => fold(row.tab) === fold(tab));
  // The backend replaces the whole mapping, so an incomplete row keeps its stored pair.
  const done = mapping.flatMap((row) => {
    const use = complete(row) ? row : storedFor(row.tab);
    return use ? [use] : [];
  });
  const kept = mapping.filter((row) => !complete(row) && storedFor(row.tab));
  const unsaved = mapping.filter((row) => !complete(row) && !storedFor(row.tab));
  return (
    <div className="grid gap-2">
      <h3 className={HEADING}>Tab sector mapping</h3>
      {mapping.some((row) => !row.l1) && (
        <p className="text-small text-text-small-strong">Choose an L1 sector first</p>
      )}
      <DataTable
        label="Tab sector mapping"
        columns={columns}
        rows={mapping}
        rowId={(row) => row.tab}
        rowHeight={32}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          size="sm"
          isDisabled={pending !== null}
          onPress={() => {
            void run(
              "mapping",
              postJson({ action: "mapping", mapping: done }),
              "Tab sector mapping saved.",
            ).then((updated) => {
              // Rows edited while the save was pending are kept, as `sync.apply` keeps them.
              if (updated)
                setMapping((rows) => (same(rows, mapping) ? mappingRows(updated) : rows));
            });
          }}
        >
          {pending === "mapping" ? "Saving…" : "Save mapping"}
        </Button>
        {kept.length > 0 && (
          <span className="text-small text-text-small-strong">
            {/* PROPOSED copy (C-S4-T7-M1): not yet ruled by the owner. */}
            {kept.length === 1 ? "Keeps its saved sector" : "Keep their saved sectors"} until both
            an L1 sector and an L2 group are chosen: {kept.map((row) => row.tab).join(", ")}.
          </span>
        )}
        {unsaved.length > 0 && (
          <span className="text-small text-text-small-strong">
            {/* PROPOSED copy (C-S4-T7-M1): not yet ruled by the owner. */}
            Not saved until both an L1 sector and an L2 group are chosen:{" "}
            {unsaved.map((row) => row.tab).join(", ")}.
          </span>
        )}
        <Feedback message={message} error={error} />
      </div>
    </div>
  );
}

const blank = (row: Alias) => row.name.trim() === "" || row.borrower_name.trim() === "";

function AliasEditor({
  status,
  aliases,
  setAliases,
  sync,
}: {
  status: Status;
  aliases: Alias[];
  setAliases: Dispatch<SetStateAction<Alias[]>>;
  sync: Sync;
}) {
  const { pending, message, error, run } = useAdminAction(sync);
  const change = (index: number, patch: Partial<Alias>) => {
    setAliases(aliases.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  };
  const hasBlank = aliases.some(blank);
  return (
    <div className="grid gap-2">
      <h3 className={HEADING}>Name aliases</h3>
      {aliases.length > 0 && (
        <>
          <div
            aria-hidden="true"
            className={`${ALIAS_COLUMNS} text-small font-medium text-text-primary`}
          >
            <span>Issuer name</span>
            <span>Borrower name in the RV book</span>
          </div>
          <ul className="grid gap-2">
            {aliases.map((row, index) => (
              <li key={index} className={`${ALIAS_COLUMNS} items-end`}>
                <input
                  className={FIELD}
                  aria-label={`Issuer name, alias ${String(index + 1)}`}
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  value={row.name}
                  onChange={(event) => {
                    change(index, { name: event.currentTarget.value });
                  }}
                />
                <input
                  className={FIELD}
                  aria-label={`Borrower name in the RV book, alias ${String(index + 1)}`}
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  value={row.borrower_name}
                  onChange={(event) => {
                    change(index, { borrower_name: event.currentTarget.value });
                  }}
                />
                <Button
                  type="button"
                  size="sm"
                  color="secondary"
                  aria-label={`Remove alias ${String(index + 1)}`}
                  className="justify-self-start"
                  onPress={() => {
                    setAliases(aliases.filter((_, at) => at !== index));
                  }}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          size="sm"
          color="secondary"
          onPress={() => {
            setAliases([...aliases, { name: "", borrower_name: "" }]);
          }}
        >
          Add alias
        </Button>
        {(aliases.length > 0 || status.aliases.length > 0) && (
          <Button
            type="button"
            size="sm"
            isDisabled={pending !== null || hasBlank}
            onPress={() => {
              void run(
                "aliases",
                postJson({ action: "aliases", aliases }),
                "Name aliases saved.",
              ).then((updated) => {
                // Rows edited while the save was pending are kept, as `sync.apply` keeps them.
                if (updated) setAliases((rows) => (same(rows, aliases) ? updated.aliases : rows));
              });
            }}
          >
            {pending === "aliases" ? "Saving…" : "Save aliases"}
          </Button>
        )}
        {hasBlank && (
          <span className="text-small text-text-small-strong">
            {/* PROPOSED copy (C-S4-T7-M1): not yet ruled by the owner. */}
            Enter both names in every row to save.
          </span>
        )}
        <Feedback message={message} error={error} />
      </div>
    </div>
  );
}

function Matching({ status }: { status: Status }) {
  return (
    <>
      {status.unmatched.length > 0 && (
        <Expanding
          className={CARD}
          triggerClassName={SUMMARY}
          summary={`Issuers with no RV book row · ${String(status.unmatched.length)}`}
        >
          <ul className="mt-2 divide-y divide-border-hairline">
            {status.unmatched.map((item) => (
              <li key={item.issuer} className="py-2 text-small wrap-anywhere">
                {item.name} · {item.reason}
              </li>
            ))}
          </ul>
        </Expanding>
      )}
      {status.unmatched_borrowers.length > 0 && (
        <Expanding
          className={CARD}
          triggerClassName={SUMMARY}
          summary={`Borrower names matching no issuer · ${String(status.unmatched_borrowers.length)}`}
        >
          <ul className="mt-2 divide-y divide-border-hairline">
            {status.unmatched_borrowers.map((name) => (
              <li key={name} className="py-2 text-small wrap-anywhere">
                {name}
              </li>
            ))}
          </ul>
        </Expanding>
      )}
      {status.sector_notes.length > 0 && (
        <Expanding
          className={CARD}
          triggerClassName={SUMMARY}
          summary={`Sector notes · ${String(status.sector_notes.length)}`}
        >
          <ul className="mt-2 divide-y divide-border-hairline">
            {status.sector_notes.map((note) => (
              <li
                key={`${note.tab}|${String(note.line)}`}
                className="py-2 text-small wrap-anywhere"
              >
                {note.tab}, line {note.line} · {note.l1} / {note.l2} · {note.reason}
              </li>
            ))}
          </ul>
        </Expanding>
      )}
    </>
  );
}

/** A flagged row, or the open detail under it (one `fullRow`). */
type FlagRow = { kind: "flag" | "detail"; flag: Flag };

/** A flag's own identity: the backend sends one flag per RV book row, so a FIGI can repeat. */
const flagKey = (flag: Flag) => `${flag.figi}|${flag.tab}|${String(flag.line)}`;

function flagColumns(
  opened: ReadonlySet<string>,
  toggle: (key: string) => void,
): DataTableColumn<FlagRow>[] {
  return [
    { key: "figi", header: "FIGI", cell: (row) => row.flag.figi },
    { key: "row", header: "Row", cell: (row) => `${row.flag.tab}, line ${String(row.flag.line)}` },
    { key: "borrower", header: "Borrower name", cell: (row) => row.flag.borrower_name },
    { key: "returned", header: "OpenFIGI name", cell: (row) => row.flag.returned_name },
    { key: "flags", header: "Flags", cell: (row) => row.flag.flags.join(", ") },
    { key: "failure", header: "Failure", cell: (row) => row.flag.failure },
    {
      key: "trace",
      header: "Detail",
      cell: (row) => (
        <span className="-my-1.5 inline-flex self-center">
          <TraceButton
            label={`${opened.has(flagKey(row.flag)) ? "Hide" : "Show"} detail for ${row.flag.figi}`}
            status={{ state: "limitation", count: row.flag.flags.length }}
            labelWithState={false}
            opens="inline"
            expanded={opened.has(flagKey(row.flag))}
            open={() => {
              toggle(flagKey(row.flag));
            }}
          />
        </span>
      ),
    },
  ];
}

function FlagDetail({ flag }: { flag: Flag }) {
  return (
    <dl className="grid grid-cols-3 gap-3 py-2 text-small">
      <div>
        <dt className="text-text-small-strong">Issuer</dt>
        <dd className="wrap-anywhere">{flag.issuer ?? "No issuer match"}</dd>
      </div>
      <div>
        <dt className="text-text-small-strong">Market sector</dt>
        <dd>{flag.market_sector ?? "–"}</dd>
      </div>
      <div>
        <dt className="text-text-small-strong">Security type</dt>
        <dd>{flag.security_type ?? "–"}</dd>
      </div>
    </dl>
  );
}

function OpenFigiSection({
  status,
  sync,
  pollError,
  stopped,
  checkRefresh,
  refreshBusy,
  onRefresh,
}: {
  status: Status;
  sync: Sync;
  pollError: string;
  stopped: boolean;
  checkRefresh?: AdminAction;
  refreshBusy: boolean;
  onRefresh: () => void;
}) {
  const { pending, message, error, run } = useAdminAction(sync);
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const check = status.openfigi;
  const toggle = (key: string) => {
    const next = new Set(opened);
    if (!next.delete(key)) next.add(key);
    setOpened(next);
  };
  const rows = check.flags.flatMap((flag): FlagRow[] =>
    opened.has(flagKey(flag))
      ? [
          { kind: "flag", flag },
          { kind: "detail", flag },
        ]
      : [{ kind: "flag", flag }],
  );
  return (
    <div className="grid gap-2">
      <h3 className={HEADING}>OpenFIGI check</h3>
      <div className="flex flex-wrap items-center gap-4">
        <label className={SWITCH}>
          <input
            type="checkbox"
            checked={check.enabled}
            disabled={pending !== null}
            className="size-4 accent-action"
            onChange={(event) => {
              void run(
                "openfigi",
                postJson({ action: "openfigi", enabled: event.currentTarget.checked }),
                "OpenFIGI setting saved.",
              );
            }}
          />
          Use OpenFIGI to check names
        </label>
        <Button
          type="button"
          size="sm"
          color="secondary"
          isDisabled={pending !== null || !check.enabled || check.state === "running"}
          onPress={() => {
            void run("check", postJson({ action: "check" }), "Check started.");
          }}
        >
          Run check
        </Button>
        {check.state === "running" && (
          <span className="text-small text-text-small-strong">Check running…</span>
        )}
        <Feedback
          message={message || checkRefresh?.message || ""}
          error={error || checkRefresh?.error || pollError}
        />
      </div>
      <p className="text-small text-text-small-strong">
        Changes to the OpenFIGI setting take effect immediately.
      </p>
      {stopped && (
        <div className="flex flex-wrap items-center gap-2">
          <p role="status" className="text-small text-warning-text">
            This page has stopped re-reading the check.
          </p>
          <Button
            type="button"
            size="sm"
            color="secondary"
            isDisabled={refreshBusy}
            onPress={onRefresh}
          >
            {checkRefresh?.pending ? "Refreshing…" : "Refresh OpenFIGI status"}
          </Button>
        </div>
      )}
      <p className="text-small text-text-small-strong">
        Last run {check.last_run ? `${when(check.last_run)} UTC` : "never"}
        {check.checked_read_at ? `, on the read of ${when(check.checked_read_at)} UTC.` : "."}
      </p>
      {check.failures.length > 0 && (
        <ul className="grid divide-y divide-border-hairline">
          {check.failures.map((text) => (
            <li key={text} className="py-2 text-small text-error-text wrap-anywhere">
              {text}
            </li>
          ))}
        </ul>
      )}
      {check.skipped.length > 0 && (
        <Expanding
          className={CARD}
          triggerClassName={SUMMARY}
          summary={`Rows skipped · ${String(check.skipped.length)}`}
        >
          <ul className="mt-2 divide-y divide-border-hairline">
            {check.skipped.map((item) => (
              <li key={`${item.tab}|${String(item.line)}`} className="py-2 text-small">
                {item.tab}, line {item.line} · {item.reason}
              </li>
            ))}
          </ul>
        </Expanding>
      )}
      {rows.length > 0 && (
        <DataTable
          label="Flagged FIGIs"
          columns={flagColumns(opened, toggle)}
          rows={rows}
          rowId={(row) => `${flagKey(row.flag)}|${row.kind}`}
          rowHeight={32}
          fullRow={(row) => (row.kind === "detail" ? <FlagDetail flag={row.flag} /> : null)}
        />
      )}
    </div>
  );
}

function Bindings({ status, sync }: { status: Status; sync: Sync }) {
  const { pending, message, error, run } = useAdminAction(sync);
  const [confirm, setConfirm] = useState<Binding | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    cancel.current?.focus();
  }, [confirm]);
  const titleId = useId();
  const detailId = useId();
  // The last binding may just have gone: its reply is written into the same Feedback, which keeps
  // its tree position whether or not bindings exist.
  const hasBindings = status.bindings.length > 0;
  const columns: DataTableColumn<Binding>[] = [
    { key: "name", header: "Issuer", cell: (row) => row.name },
    { key: "figis", header: "FIGIs", cell: (row) => row.figis.join(", ") },
    {
      key: "rows",
      header: "RV book rows",
      // Ends in a full stop so the last line number stays a separate word from the next cell.
      cell: (row) =>
        `${row.rows.map((item) => `${item.tab}, line ${String(item.line)}`).join("; ")}.`,
    },
    {
      key: "clear",
      header: "Clear",
      cell: (row) => (
        <Button
          type="button"
          size="sm"
          color="secondary"
          aria-label={`Clear binding for ${row.name}`}
          isDisabled={pending !== null}
          onPress={() => {
            setConfirm(row);
          }}
        >
          Clear binding
        </Button>
      ),
    },
  ];
  // Always mounted (the status span must keep its node); out of the flow while it has nothing to show.
  const wrapperClass = hasBindings || message || error ? "grid gap-2" : "sr-only";
  return (
    <div className={wrapperClass}>
      {hasBindings && <h3 className={HEADING}>Bindings</h3>}
      {hasBindings && (
        <DataTable
          label="Issuer bindings"
          columns={columns}
          rows={status.bindings}
          rowId={(row) => row.issuer}
          rowHeight={32}
        />
      )}
      <Feedback message={message} error={error} />
      {confirm && (
        <ModalOverlay
          isOpen
          onOpenChange={(open) => {
            if (!open) setConfirm(null);
          }}
        >
          <Modal className="max-w-md">
            <Dialog
              aria-labelledby={titleId}
              aria-describedby={detailId}
              className="grid gap-4 p-5"
            >
              <h4 id={titleId} className="font-display text-h4 text-text-primary">
                Clear the binding for {confirm.name}?
              </h4>
              <p id={detailId} className="text-small text-text-primary">
                Its stored FIGIs are forgotten; the issuer is matched again by name the next time
                this page loads.
              </p>
              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  ref={cancel}
                  size="sm"
                  color="secondary"
                  onPress={() => {
                    setConfirm(null);
                  }}
                >
                  Cancel
                </Button>
                <Button
                  size="sm"
                  color="primary-destructive"
                  onPress={() => {
                    setConfirm(null);
                    void run(
                      "clear",
                      postJson({ action: "clear_binding", issuer: confirm.issuer }),
                      "Binding cleared.",
                    );
                  }}
                >
                  Confirm clear binding
                </Button>
              </div>
            </Dialog>
          </Modal>
        </ModalOverlay>
      )}
    </div>
  );
}

type Polling = {
  status: Status;
  sync: Sync;
  /** Re-reads made since the last action reply. */
  polled: number;
  setPolled: Dispatch<SetStateAction<number>>;
  setPollError: (text: string) => void;
};

/** While the check runs, re-reads the status every POLL_MS, at most POLL_LIMIT times in a row. */
function usePollWhileRunning({ status, sync, polled, setPolled, setPollError }: Polling) {
  const running = status.openfigi.state === "running";
  useEffect(() => {
    if (!running || polled >= POLL_LIMIT) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      const ticket = sync.begin();
      request<Status>(API, { signal: controller.signal }).then(
        (updated) => {
          if (controller.signal.aborted) return;
          sync.apply(ticket, updated, false);
          setPolled((count) => count + 1);
        },
        (failure: unknown) => {
          if (controller.signal.aborted) return;
          if (sync.isCurrent(ticket)) setPollError(errorText(failure));
          setPolled((count) => count + 1);
        },
      );
    }, POLL_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [running, polled, sync, setPolled, setPollError]);
}

function SettingsForm({
  options,
  save,
  busy,
}: {
  options: Options;
  save: AdminAction;
  busy: boolean;
}) {
  const [draft, setDraft] = useState(options);
  const { pending, message, error, run } = save;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void run("save", postJson(draft), "Market file settings saved.");
      }}
      className="grid gap-4"
    >
      <div className="grid gap-1">
        <h3 className={HEADING}>Scheduled reads</h3>
        <p className="text-small text-text-small-strong">
          Save settings to apply changes to the file, schedule and temperature bands.
        </p>
      </div>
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
        <span className="text-caption font-normal text-text-small-strong">
          {/* PROPOSED copy (coordinator, L-S4b2): XLSX only, because the server refuses .csv. */}
          Absolute path to the RV book (.xlsx).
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
        <label className={SWITCH}>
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
        <Button type="submit" size="sm" isDisabled={busy}>
          {pending === "save" ? "Saving…" : "Save settings"}
        </Button>
        <Feedback message={message} error={error} />
      </div>
    </form>
  );
}

function RvHistorySection({ status, sync }: { status: Status; sync: Sync }) {
  const { pending, message, error, run } = useAdminAction(sync);
  const [confirm, setConfirm] = useState(false);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => cancel.current?.focus(), [confirm]);
  const { retain, snapshot_count: count, earliest_date, latest_date } = status.rv_history ?? {};
  const dates = [...new Set([earliest_date, latest_date].filter(Boolean))].join(" to ");
  const purge = () => {
    setConfirm(false);
    void run("purge_history", postJson({ action: "purge_history" }), "RV history purged.");
  };
  const open = setConfirm.bind(null, true);
  const dismiss = setConfirm.bind(null, false);
  const alert = { role: "alertdialog", "aria-modal": true, "aria-label": "Purge RV history" };
  return (
    <section className={`grid gap-3 ${CARD}`} aria-label="RV history">
      <h3 className={HEADING}>RV history</h3>
      <p className="text-small text-text-small-strong">
        {count
          ? `${String(count)} stored ${count === 1 ? "snapshot" : "snapshots"} · ${dates}`
          : "No stored RV history yet"}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <label className={SWITCH}>
          <input
            type="checkbox"
            checked={retain === true}
            disabled={pending !== null}
            className="size-4 accent-action"
            onChange={(event) => {
              void run(
                "retain_history",
                postJson({ action: "retain_history", enabled: event.currentTarget.checked }),
                "RV history policy saved.",
              );
            }}
          />
          Retain RV history
        </label>
        <Button
          color="link-destructive"
          className="min-h-8"
          isDisabled={!!pending || !count}
          onPress={open}
        >
          Purge stored RV history
        </Button>
      </div>
      <Feedback message={message} error={error} />
      <p className="text-small text-text-small-strong">
        Changes to retention take effect immediately.
      </p>
      <ModalOverlay isOpen={confirm} onOpenChange={setConfirm}>
        <Modal className="max-w-md">
          <div {...alert} aria-describedby="rv-purge-description" className="grid gap-4 p-5">
            <p id="rv-purge-description" className="text-small text-text-primary">
              Purge retained daily RV snapshots? The active current RV Book stays intact.
            </p>
            <div className="flex justify-end gap-2">
              <Button ref={cancel} size="sm" color="secondary" onPress={dismiss}>
                Cancel
              </Button>
              <Button size="sm" color="primary-destructive" onPress={purge}>
                Confirm purge
              </Button>
            </div>
          </div>
        </Modal>
      </ModalOverlay>
      {status.compactionPending && status.compactionNote && (
        <p
          role={status.compactionFailed ? "alert" : "status"}
          className={
            status.compactionFailed
              ? "text-small text-error-text"
              : "text-small text-text-small-strong"
          }
        >
          {status.compactionNote}
        </p>
      )}
    </section>
  );
}

function MarketForm({ initial }: { initial: Status }) {
  const [status, setStatus] = useState(initial);
  const [mapping, setMapping] = useState(() => mappingRows(initial));
  const [aliases, setAliases] = useState(initial.aliases);
  const [polled, setPolled] = useState(0);
  const [pollError, setPollError] = useState("");
  const [refreshFromCheck, setRefreshFromCheck] = useState(false);
  const seeded = useRef({ mapping: mappingRows(initial), aliases: initial.aliases });
  // `held` counts pending actions; a re-read whose ticket is at or below `fence` started before the
  // last applied action finished, so its reply may predate the action's write. A refused action
  // wrote nothing, so it leaves the fence where it was.
  const tickets = useRef({ issued: 0, applied: 0, held: 0, fence: 0 });
  const listeners = useRef(new Set<() => void>());
  const sync = useMemo<Sync>(
    () => ({
      announce: () => {
        listeners.current.forEach((clear) => {
          clear();
        });
      },
      listen: (clear) => {
        listeners.current.add(clear);
        return () => {
          listeners.current.delete(clear);
        };
      },
      begin: () => (tickets.current.issued += 1),
      isCurrent: (ticket) => ticket >= tickets.current.applied,
      hold: () => {
        tickets.current.held += 1;
        return (applied) => {
          tickets.current.held -= 1;
          if (applied) tickets.current.fence = tickets.current.issued;
        };
      },
      apply: (ticket, updated, action) => {
        if (ticket < tickets.current.applied) return false;
        // While an action is pending, or for a re-read that began before it finished, the action's
        // own reply is the one to draw.
        if (!action && (tickets.current.held > 0 || ticket <= tickets.current.fence)) return false;
        tickets.current.applied = ticket;
        // The mapping table follows the server unless it holds edits that are not saved yet.
        const before = seeded.current;
        const next = { mapping: mappingRows(updated), aliases: updated.aliases };
        seeded.current = next;
        setMapping((rows) => (same(rows, before.mapping) ? next.mapping : rows));
        setAliases((rows) => (same(rows, before.aliases) ? next.aliases : rows));
        setStatus(updated);
        setPollError("");
        if (action) setPolled(0);
        return true;
      },
    }),
    [],
  );
  const save = useAdminAction(sync);
  const refresh = useAdminAction(sync);
  const settingsBusy = save.pending !== null || refresh.pending !== null;
  const refreshStatus = (fromCheck: boolean) => {
    setRefreshFromCheck(fromCheck);
    void refresh.run("refresh", undefined, "Market file status refreshed.");
  };
  usePollWhileRunning({ status, sync, polled, setPolled, setPollError });
  const stopped = status.openfigi.state === "running" && polled >= POLL_LIMIT;
  return (
    <>
      <MarketReadStatus
        status={status}
        refresh={refresh}
        busy={settingsBusy}
        showRefreshFeedback={!refreshFromCheck}
        onRefresh={() => {
          refreshStatus(false);
        }}
      />
      <SettingsForm options={status.options} save={save} busy={settingsBusy} />
      <RvHistorySection status={status} sync={sync} />
      <Tabs status={status} />
      <MappingTable status={status} mapping={mapping} setMapping={setMapping} sync={sync} />
      <AliasEditor status={status} aliases={aliases} setAliases={setAliases} sync={sync} />
      <Matching status={status} />
      <OpenFigiSection
        status={status}
        sync={sync}
        pollError={pollError}
        stopped={stopped}
        checkRefresh={refreshFromCheck ? refresh : undefined}
        refreshBusy={settingsBusy}
        onRefresh={() => {
          refreshStatus(true);
        }}
      />
      <Bindings status={status} sync={sync} />
    </>
  );
}

function subscribeMarketFragment(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => {
    window.removeEventListener("hashchange", listener);
  };
}

const hasMarketFragment = () => window.location.hash === "#market-file";

export function MarketFileSettings({ embedded = false }: { embedded?: boolean }) {
  const { value, error, retry } = useResource(read);
  const legacyFragment = useSyncExternalStore(subscribeMarketFragment, hasMarketFragment);
  const showNotice = legacyFragment && !embedded;
  const heading = useRef<HTMLHeadingElement>(null);
  const Heading = embedded ? "h3" : "h2";
  useEffect(() => {
    if (showNotice) heading.current?.scrollIntoView();
  }, [showNotice]);
  return (
    <section
      aria-labelledby="market-file"
      className="grid min-w-0 gap-4 rounded-ds-lg border border-border-hairline bg-surface-card p-[var(--cs-pad-card)]"
    >
      <Heading
        ref={heading}
        id="market-file"
        className="scroll-mt-16 font-display text-h3 text-text-primary"
      >
        Market file
      </Heading>
      {showNotice ? (
        <p className="max-w-[74ch] text-small text-text-secondary">
          Market file settings are also available in Admin.{" "}
          <TextLink href="/admin/data" className="min-h-8">
            Open Data and sources
          </TextLink>
        </p>
      ) : null}
      {value ? (
        <MarketForm initial={value} />
      ) : !error ? (
        <p role="status" className="text-small text-text-small-strong">
          Loading market file settings…
        </p>
      ) : null}
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}{" "}
          <Button color="link-gray" className="min-h-8 text-text-small-strong" onPress={retry}>
            Try again
          </Button>
        </p>
      )}
    </section>
  );
}
