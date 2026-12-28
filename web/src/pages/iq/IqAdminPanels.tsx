import { useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import type { AdminStopsReply } from "./api";

const HEADER_ROW = "border-b border-[var(--cs-border)] text-caption text-text-small-strong";
const FIELD =
  "min-h-9 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-3 py-1.5 text-small text-[var(--cs-ink)] " +
  "placeholder:text-[var(--cs-ink-muted)] focus:border-[var(--cs-accent)] focus:outline-none";

const IQ_MODELS = [
  { id: "copilot-luna-xhigh", label: "Luna xhigh" },
  { id: "copilot-sol-medium", label: "Sol medium" },
  { id: "copilot-sol-high", label: "Sol high" },
  { id: "copilot-opus-medium", label: "Opus medium" },
  { id: "copilot-opus-high", label: "Opus high" },
] as const;

type UnknownRow = AdminStopsReply["unknown"][number];
type AnalystRow = AdminStopsReply["analysts"][number];
type SettingsValue = AdminStopsReply["settings"];
type HoldDraft = { pct: string; reason: string };
type AnalystDraft = { limit?: string; model?: string };

function badgeState(state: string): "Success" | "Warning" | "Error" {
  if (state === "Stopped") return "Error";
  return state === "Warning" ? "Warning" : "Success";
}

function Panel({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="cs-ops-card">
      <h2 id={id} className="mb-3 text-h4 font-semibold text-[var(--cs-ink)]">
        {title}
      </h2>
      {children}
    </section>
  );
}

function AdminTable({
  titleId,
  columns,
  children,
}: {
  titleId: string;
  columns: readonly string[];
  children: ReactNode;
}) {
  return (
    <div className="overflow-x-auto">
      <table aria-labelledby={titleId} className="w-full border-collapse text-left text-small">
        <thead>
          <tr className={HEADER_ROW}>
            {columns.map((col, idx) => {
              const pad =
                idx === 0 ? "py-2 pr-3" : idx === columns.length - 1 ? "py-2 pl-3" : "px-3 py-2";
              const align = col === "Used" || col === "Opened" ? " text-right" : "";
              return (
                <th key={col} scope="col" className={`${pad} font-medium${align}`}>
                  {col}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--cs-border)]">{children}</tbody>
      </table>
    </div>
  );
}

function ActionButton({
  label,
  disabled,
  onPress,
}: {
  label: string;
  disabled: boolean;
  onPress: () => Promise<unknown>;
}) {
  return (
    <Button
      type="button"
      size="sm"
      color="secondary"
      isDisabled={disabled}
      onPress={() => {
        void onPress();
      }}
    >
      {label}
    </Button>
  );
}

export function UnknownHoldsSection({
  rows,
  isBusy,
  onSettle,
}: {
  rows: UnknownRow[];
  isBusy: (holdId: number) => boolean;
  onSettle: (holdId: number, reason: string, percent: string) => Promise<boolean>;
}) {
  const [drafts, setDrafts] = useState<Partial<Record<number, HoldDraft>>>({});

  const patchRow = (holdId: number, patch: Partial<HoldDraft>) => {
    setDrafts((p) => ({
      ...p,
      [holdId]: { pct: p[holdId]?.pct ?? "", reason: p[holdId]?.reason ?? "", ...patch },
    }));
  };

  async function submitRow(holdId: number) {
    const draft = drafts[holdId];
    const percent = (draft?.pct ?? "").trim();
    const reason = (draft?.reason ?? "").trim();
    if (!percent || !reason || isBusy(holdId)) return;
    if (await onSettle(holdId, reason, percent)) {
      setDrafts((prev) => ({ ...prev, [holdId]: { pct: "", reason: "" } }));
    }
  }

  return (
    <Panel id="iq-unknown-holds-title" title="Unknown holds">
      {rows.length === 0 ? (
        <p className="text-body text-[var(--cs-ink-secondary)]">No unknown holds.</p>
      ) : (
        <AdminTable
          titleId="iq-unknown-holds-title"
          columns={["Analyst", "Opened", "Charges", "Action"]}
        >
          {rows.map((row) => {
            const draft = drafts[row.holdId] ?? { pct: "", reason: "" };
            const busy =
              draft.pct.trim() === "" || draft.reason.trim() === "" || isBusy(row.holdId);
            return (
              <tr key={row.holdId} className="align-middle">
                <td className="py-2.5 pr-3 font-medium text-[var(--cs-ink)]">{row.account.name}</td>
                <td className="px-3 py-2.5 tabular-nums text-text-small-strong">
                  <time dateTime={row.at}>{row.at}</time>
                </td>
                <td className="px-3 py-2.5 text-[var(--cs-ink)]">
                  {`charges seen: ${row.seenPercent}% of the hold`}
                </td>
                <td className="py-2.5 pl-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      inputMode="decimal"
                      value={draft.pct}
                      aria-label={`Settlement percent for ${row.account.name} (${row.at})`}
                      placeholder="Percent"
                      onChange={(e) => {
                        patchRow(row.holdId, { pct: e.target.value });
                      }}
                      className={`${FIELD} w-28`}
                    />
                    <input
                      type="text"
                      value={draft.reason}
                      aria-label={`Reason to settle hold for ${row.account.name} (${row.at})`}
                      placeholder="Reason to settle"
                      onChange={(e) => {
                        patchRow(row.holdId, { reason: e.target.value });
                      }}
                      className={`${FIELD} w-48`}
                    />
                    <ActionButton
                      label="Settle"
                      disabled={busy}
                      onPress={() => submitRow(row.holdId)}
                    />
                  </div>
                </td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </Panel>
  );
}

export function AnalystsSection({
  rows,
  highestRatio,
  unattributed,
  isBusy,
  onSave,
}: {
  rows: AnalystRow[];
  highestRatio: string | null;
  unattributed: number;
  isBusy: (accountId: number) => boolean;
  onSave: (accountId: number, limit: string, model: string) => Promise<boolean>;
}) {
  const [drafts, setDrafts] = useState<Partial<Record<number, AnalystDraft>>>({});

  async function submitRow(row: AnalystRow) {
    const id = row.account.id;
    const draft = drafts[id];
    const rawLimit = draft?.limit;
    const rawModel = draft?.model;
    const limit = (rawLimit ?? "").trim();
    const model = rawModel ?? row.model;
    if (!limit || isBusy(id)) return;
    if (await onSave(id, limit, model)) {
      setDrafts((prev) => {
        const current = prev[id];
        if (!current) return prev;
        const keepLimit = current.limit !== rawLimit;
        const keepModel = current.model !== rawModel;
        const next = { ...prev };
        if (!keepLimit && !keepModel) {
          Reflect.deleteProperty(next, id);
        } else {
          const updated: AnalystDraft = {};
          if (keepLimit && current.limit !== undefined) updated.limit = current.limit;
          if (keepModel && current.model !== undefined) updated.model = current.model;
          next[id] = updated;
        }
        return next;
      });
    }
  }

  return (
    <Panel id="iq-analysts-title" title="Analysts">
      <dl className="mb-4 flex flex-wrap gap-6 text-small">
        <div>
          <dt className="text-caption text-text-small-strong">Highest charge-to-hold ratio</dt>
          <dd className="font-medium tabular-nums text-[var(--cs-ink)]">{highestRatio ?? "—"}</dd>
        </div>
        <div>
          <dt className="text-caption text-text-small-strong">Unattributed charges</dt>
          <dd className="font-medium tabular-nums text-[var(--cs-ink)]">{String(unattributed)}</dd>
        </div>
      </dl>
      {rows.length === 0 ? (
        <p className="text-body text-[var(--cs-ink-secondary)]">No analysts configured.</p>
      ) : (
        <AdminTable
          titleId="iq-analysts-title"
          columns={["Analyst", "Used", "State", "Model", "Monthly budget", "Action"]}
        >
          {rows.map((row) => {
            const id = row.account.id;
            const draft = drafts[id];
            const limit = draft?.limit ?? "";
            const selectedModel = draft?.model ?? row.model;
            const busy = isBusy(id);
            return (
              <tr key={id} className="align-middle">
                <td className="py-2.5 pr-3 font-medium text-[var(--cs-ink)]">{row.account.name}</td>
                <td className="px-3 py-2.5 tabular-nums text-text-small-strong">
                  {row.percent !== null ? `${String(row.percent)}%` : "No budget set"}
                </td>
                <td className="px-3 py-2.5">
                  <StatusBadge set="Status" state={badgeState(row.state)} label={row.state} />
                  {row.cause !== null && row.cause !== "" && (
                    <span className="mt-1 block text-caption text-text-small-strong">
                      {row.cause}
                    </span>
                  )}
                </td>
                <td className="px-3 py-2.5">
                  <select
                    aria-label={`Model for ${row.account.name}`}
                    value={selectedModel}
                    disabled={busy}
                    onChange={(e) => {
                      setDrafts((p) => ({ ...p, [id]: { ...p[id], model: e.target.value } }));
                    }}
                    className={`${FIELD} w-40`}
                  >
                    {IQ_MODELS.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="px-3 py-2.5">
                  <input
                    type="text"
                    inputMode="decimal"
                    value={limit}
                    aria-label={`Monthly budget for ${row.account.name}`}
                    placeholder="e.g. 100.00"
                    disabled={busy}
                    onChange={(e) => {
                      setDrafts((p) => ({ ...p, [id]: { ...p[id], limit: e.target.value } }));
                    }}
                    className={`${FIELD} w-32`}
                  />
                </td>
                <td className="py-2.5 pl-3">
                  <ActionButton
                    label="Save"
                    disabled={limit.trim() === "" || busy}
                    onPress={() => submitRow(row)}
                  />
                </td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </Panel>
  );
}

export function SettingsSection({
  settings,
  saving,
  onSave,
}: {
  settings: SettingsValue;
  saving: boolean;
  onSave: (cap: number, allowance: number) => Promise<boolean>;
}) {
  const base = `${String(settings.cap)}:${String(settings.allowance)}`;
  const [draft, setDraft] = useState<{ base: string; cap: string; allowance: string } | null>(null);
  const cap = draft !== null && draft.base === base ? draft.cap : String(settings.cap);
  const allowance =
    draft !== null && draft.base === base ? draft.allowance : String(settings.allowance);

  const fields = [
    ["iq-setting-cap", "Cap", cap, (v: string) => ({ cap: v, allowance })],
    ["iq-setting-allowance", "Allowance", allowance, (v: string) => ({ cap, allowance: v })],
  ] as const;

  return (
    <Panel id="iq-settings-title" title="Settings">
      <div className="flex flex-wrap items-end gap-4">
        {fields.map(([id, label, value, update]) => (
          <div key={id} className="flex flex-col gap-1">
            <label htmlFor={id} className="text-caption text-text-small-strong">
              {label}
            </label>
            <input
              id={id}
              type="number"
              step="1"
              value={value}
              onChange={(e) => {
                setDraft({ base, ...update(e.target.value) });
              }}
              className={`${FIELD} w-28`}
            />
          </div>
        ))}
        <ActionButton
          label="Save"
          disabled={cap.trim() === "" || allowance.trim() === "" || saving}
          onPress={() => onSave(Number(cap), Number(allowance))}
        />
      </div>
    </Panel>
  );
}
