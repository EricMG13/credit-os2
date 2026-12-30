import { useCallback, useId, useRef, useState, type ReactNode, type SubmitEvent } from "react";
import { DataTable } from "@/components/application/table/data-table";
import { Button, type ButtonProps } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { Skeleton } from "@/components/gap/Skeleton";
import { stamp } from "../../connected/runFigures";
import AdminTabFrame from "../AdminTabFrame";
import DeskRoster from "./DeskRosterSection";
import {
  accountActions,
  failureMessage,
  loadDirectory,
  permissionDenied,
  saveChange,
} from "./usersGovernanceApi";
import type { Account, Change, Clearance, IssuedInvite, Profile } from "./usersGovernanceApi";

type Directory = Awaited<ReturnType<typeof loadDirectory>>;
type Action = () => Promise<IssuedInvite | null>;
type Diff = { before: string; after: string };
type Pending = {
  title: string;
  target: string;
  diff?: Diff;
  apply: (reason: string) => ReturnType<Action>;
};
type SectionProps = { data: Directory; stage: (change: Pending) => void };
type Row = { key: string | number; cells: ReactNode[] };
export type SheetProps = { title: string; headers: string[]; rows: Row[] | string };

const sections = [
  "Accounts & invites",
  "Access & entitlements",
  "Coverage owners",
  "Desk roster & defaults",
  "Audit log",
];
const profiles: Record<Profile, string> = { reader: "Reader", analyst: "Analyst", admin: "Admin" };
const statuses = {
  active: "Active",
  invited: "Invited",
  needs_invite: "Needs an invite",
  disabled: "Disabled",
};
const clearances: Record<Clearance, string> = {
  private_read: "Private read",
  private_write: "Private write",
  owner: "Owner",
};
const control = "min-h-8 min-w-8 rounded-ds-sm border border-border-control bg-surface-card px-2";
const formRow = "flex flex-wrap items-end gap-3 text-small";

function SmallButton({ color = "secondary", ...props }: ButtonProps) {
  return <Button {...props} color={color} size="sm" className="min-h-8 min-w-8" />;
}
function textField(form: FormData, name: string) {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}
function rowsOf<T>(items: T[] | string, map: (item: T) => Row) {
  return typeof items === "string" ? items : items.map(map);
}
function Sheet({ title, headers, rows }: SheetProps) {
  return (
    <section className="grid gap-2">
      <h3 className="font-semibold text-text-primary">{title}</h3>
      {typeof rows === "string" ? (
        <p role="alert" className="text-small text-error-text">
          {rows}
        </p>
      ) : rows.length === 0 ? (
        <p className="text-small text-text-secondary">No records</p>
      ) : (
        <DataTable
          label={title}
          rows={rows}
          rowId={(row) => String(row.key)}
          columns={headers.map((header, index) => ({
            key: header,
            header,
            pinned: index === 0,
            cell: (row: Row) => row.cells[index],
          }))}
        />
      )}
    </section>
  );
}

function accountLabel(account: Account) {
  return `${account.display_name} (${account.email})`;
}
function accountName(data: Directory, id: number | null): string {
  if (id === null) return "Unassigned";
  const account = data.accounts.find((item) => item.id === id);
  return account ? accountLabel(account) : `Account ${String(id)}`;
}
type PickerProps = { label: string; name: string; options: [string, string][] };
function Picker({ label, name, options }: PickerProps) {
  return (
    <label className="grid gap-1">
      {label}
      <select className={control} name={name}>
        {options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}
function openReview(stage: SectionProps["stage"], pending: Pending) {
  return () => {
    stage(pending);
  };
}
function sessionRows({ data, stage }: SectionProps) {
  return rowsOf(data.sessions, (session) => {
    const name = accountName(data, session.user_id);
    const signedIn = stamp(session.created_at);
    const pending = {
      title: "Revoke session",
      target: `${name} · ${signedIn}`,
      apply: () => accountActions.revoke(session.id),
    };
    return {
      key: session.id,
      cells: [
        name,
        signedIn,
        stamp(session.expires_at),
        <SmallButton key="revoke" onPress={openReview(stage, pending)}>
          Revoke session
        </SmallButton>,
      ],
    };
  });
}
function Accounts({ data, stage, issue }: SectionProps & { issue: (action: Action) => void }) {
  function invite(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const name = textField(form, "name");
    const email = textField(form, "email");
    const profile = textField(form, "profile");
    if (name && email && (profile === "reader" || profile === "analyst" || profile === "admin")) {
      issue(async () => {
        const receipt = await accountActions.invite(name, email, profile);
        element.reset();
        return receipt;
      });
    }
  }
  return (
    <>
      <Sheet
        title="Account directory"
        headers={["Name", "Work email", "Profile", "Status", "Action"]}
        rows={data.accounts.map((account) => ({
          key: account.id,
          cells: [
            account.display_name,
            account.email,
            profiles[account.profile_type],
            statuses[account.state],
            account.disabled || account.id === data.self ? (
              "Not available"
            ) : (
              <SmallButton
                key="reset"
                aria-label={`Reset passcode for ${account.display_name}`}
                onPress={openReview(stage, {
                  title: "Reset passcode",
                  target: `${accountLabel(account)} will lose their passcode and sessions.`,
                  apply: () => accountActions.reset(account.id),
                })}
              >
                Reset passcode
              </SmallButton>
            ),
          ],
        }))}
      />
      <form aria-label="Create invite" method="post" onSubmit={invite} className={formRow}>
        <Input className="max-w-64" label="Full name" name="name" isRequired maxLength={60} />
        <Input className="max-w-64" label="Work email" name="email" type="email" isRequired />
        <Picker label="Profile" name="profile" options={Object.entries(profiles)} />
        <SmallButton type="submit">Create invite</SmallButton>
      </form>
      <Sheet
        title="Active sessions"
        headers={["Account", "Signed in", "Expires", "Action"]}
        rows={sessionRows({ data, stage })}
      />
    </>
  );
}

function reviewChange(change: Change, target: string, diff: Diff): Pending {
  return { title: "Save change", target, diff, apply: (reason) => saveChange(change, reason) };
}
function Grants({ data, stage }: SectionProps) {
  const grants = data.grants;
  const analysts = data.accounts.filter((a) => a.profile_type === "analyst" && !a.disabled);
  const rows = rowsOf(typeof grants === "string" ? grants : analysts, (analyst) => {
    const user_id = analyst.id;
    const before =
      typeof grants !== "string" && grants.some((g) => g.user_id === user_id && g.enabled);
    const pending = reviewChange(
      { kind: "grant", user_id, before, enabled: !before },
      `Research Notes access · ${accountLabel(analyst)}`,
      { before: before ? "Enabled" : "Disabled", after: before ? "Disabled" : "Enabled" },
    );
    return {
      key: user_id,
      cells: [
        accountLabel(analyst),
        before ? "Enabled" : "Disabled",
        <SmallButton key="grant" onPress={openReview(stage, pending)}>
          {before ? "Disable access" : "Enable access"}
        </SmallButton>,
      ],
    };
  });
  return (
    <Sheet title="Research Notes access" headers={["Analyst", "Access", "Action"]} rows={rows} />
  );
}
function clearanceLabel(clearance: Clearance | null) {
  return clearance === null ? "No access" : clearances[clearance];
}
function issuerChange(data: Directory, form: FormData, coverage: boolean): Pending | null {
  const issuer_id = textField(form, "issuer");
  const account = textField(form, "account");
  const user_id = data.accounts.find(({ id }) => String(id) === account)?.id;
  if (!issuer_id || (account && user_id === undefined)) return null;
  if (coverage) {
    if (typeof data.owners === "string") return null;
    const owner = data.owners.find((row) => row.issuer_id === issuer_id);
    const before = owner?.owner_user_id ?? null;
    const owner_user_id = user_id ?? null;
    if (before === owner_user_id) return null;
    return reviewChange(
      { kind: "owner", issuer_id, before, owner_user_id },
      `Coverage owner · ${issuer_id}`,
      { before: accountName(data, before), after: accountName(data, owner_user_id) },
    );
  }
  if (typeof data.entitlements === "string" || user_id === undefined) return null;
  const value = textField(form, "clearance");
  if (value !== "" && value !== "private_read" && value !== "private_write" && value !== "owner")
    return null;
  const clearance = value === "" ? null : value;
  const entry = data.entitlements.find((e) => e.issuer_id === issuer_id && e.user_id === user_id);
  const before = entry?.clearance ?? null;
  if (before === clearance) return null;
  return reviewChange(
    { kind: "entitlement", issuer_id, user_id, before, clearance },
    `${issuer_id} · ${accountName(data, user_id)}`,
    { before: clearanceLabel(before), after: clearanceLabel(clearance) },
  );
}

function IssuerAccess({ data, coverage = false, stage }: SectionProps & { coverage?: boolean }) {
  const { accounts, owners, entitlements } = data;
  const title = coverage ? "Designated coverage owners" : "Deal entitlements";
  const [noChange, setNoChange] = useState(false);
  function review(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const change = issuerChange(data, new FormData(event.currentTarget), coverage);
    setNoChange(change === null);
    if (change) stage(change);
  }
  const rows = coverage
    ? rowsOf(owners, (row) => ({
        key: row.issuer_id,
        cells: [row.issuer_id, accountName(data, row.owner_user_id)],
      }))
    : rowsOf(entitlements, (row) => ({
        key: `${row.issuer_id}:${String(row.user_id)}`,
        cells: [row.issuer_id, accountName(data, row.user_id), clearanceLabel(row.clearance)],
      }));
  return (
    <>
      <Sheet
        title={title}
        headers={coverage ? ["Issuer", "House view owner"] : ["Issuer", "Account", "Clearance"]}
        rows={rows}
      />
      {typeof rows !== "string" && (
        <form
          aria-label={`Edit ${title.toLowerCase()}`}
          method="post"
          onSubmit={review}
          className={formRow}
        >
          <Input className="max-w-64" label="Issuer ID" name="issuer" isRequired pattern=".*\S.*" />
          <Picker
            label={coverage ? "Coverage owner" : "Account"}
            name="account"
            options={[
              ["", coverage ? "Unassigned" : "Select account"],
              ...accounts.map((a): [string, string] => [String(a.id), accountLabel(a)]),
            ]}
          />
          {!coverage && (
            <Picker
              label="Clearance"
              name="clearance"
              options={[["", "No access"], ...Object.entries(clearances)]}
            />
          )}
          <SmallButton type="submit">Review change</SmallButton>
          {noChange && <p role="status">No change to review</p>}
        </form>
      )}
    </>
  );
}

function Audit({ data }: { data: Directory }) {
  return (
    <Sheet
      title="Governance audit log"
      headers={["Time", "Source", "Actor", "Action", "Target", "Reason"]}
      rows={rowsOf(data.audit, (entry) => ({
        key: `${entry.source}:${String(entry.id)}`,
        cells: [
          stamp(entry.created_at),
          entry.source === "d1019" ? "Account audit" : "Admin audit",
          entry.actor_id === null ? "System" : accountName(data, entry.actor_id),
          entry.action,
          entry.target,
          entry.reason,
        ],
      }))}
    />
  );
}

function focusForm(form: HTMLFormElement | null) {
  form?.focus();
}
type ConfirmationProps = {
  pending: Pending;
  busy: boolean;
  onSave: (reason: string) => void;
  onCancel: () => void;
};
function Confirmation({ pending, busy, onSave, onCancel }: ConfirmationProps) {
  const headingId = useId();
  const { title, target, diff } = pending;
  return (
    <form
      aria-labelledby={headingId}
      ref={focusForm}
      tabIndex={-1}
      method="post"
      className="grid max-w-[74ch] gap-3 rounded-ds-sm border border-border-control bg-surface-subtle p-4 text-small"
      onSubmit={(event) => {
        event.preventDefault();
        const reason = textField(new FormData(event.currentTarget), "reason");
        if (!busy && (!diff || reason)) onSave(reason);
      }}
    >
      <h3 id={headingId} className="font-semibold">
        {diff ? "Confirm change" : title}
      </h3>
      <p>{target}</p>
      {diff && (
        <>
          <p>Before · {diff.before}</p>
          <p>After · {diff.after}</p>
          <Input label="Audit reason" name="reason" isRequired pattern=".*\S.*" />
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <SmallButton color="primary" type="submit" isDisabled={busy}>
          {title}
        </SmallButton>
        <SmallButton type="button" isDisabled={busy} onPress={onCancel}>
          Cancel
        </SmallButton>
      </div>
    </form>
  );
}

export default function UsersGovernanceTab() {
  const [section, setSection] = useState("Accounts & invites");
  const [data, setData] = useState<Directory | null>(null);
  const [busy, setBusy] = useState(false);
  const [rosterBusy, setRosterBusy] = useState(false);
  const locked = useRef(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [issued, setIssued] = useState<IssuedInvite | null>(null);
  const clearDirectory = useCallback((message: string) => {
    setData(null);
    setPending(null);
    setIssued(null);
    setBusy(false);
    setRosterBusy(false);
    setError(message);
  }, []);
  const directoryBlocked = busy || pending !== null || issued !== null;
  const blocked = directoryBlocked || rosterBusy;
  async function run(action?: Action) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError("");
    let reading = action === undefined;
    try {
      if (action) {
        setIssued(await action());
        setPending(null);
      }
      reading = true;
      setData(await loadDirectory());
    } catch (failure) {
      if (permissionDenied(failure)) {
        clearDirectory(failureMessage(failure));
        return;
      }
      if (reading) setData(null);
      setError(
        reading && action
          ? "Change accepted. Refresh the directory to see the current records."
          : failureMessage(failure),
      );
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }
  function start(action: Action) {
    void run(action);
  }
  return (
    <AdminTabFrame
      title="Users and governance"
      description="Manage sign-in accounts, Research Notes access, and private deal permissions."
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label="Governance sections" className="flex flex-wrap gap-1">
          {sections.map((item) => (
            <SmallButton
              key={item}
              color={section === item ? "secondary" : "tertiary"}
              aria-pressed={section === item}
              isDisabled={blocked}
              onPress={() => {
                setSection(item);
              }}
            >
              {item}
            </SmallButton>
          ))}
        </div>
        <SmallButton
          color="primary"
          isDisabled={blocked}
          onPress={() => {
            void run();
          }}
        >
          {data ? "Refresh" : error ? "Retry" : "Load directory & governance"}
        </SmallButton>
      </div>
      {busy && (
        <p role="status" className="text-small">
          Contacting the server…
        </p>
      )}
      {busy && !data && <Skeleton lines={3} />}
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}
        </p>
      )}
      {issued && (
        <div className="grid max-w-[74ch] justify-items-start gap-2 rounded-ds-sm border border-border-control p-4 text-small">
          <p>Invite for {issued.account.display_name}. Share this code privately.</p>
          <code className="break-all tabular-nums">{issued.invite.code}</code>
          <p>Expires {stamp(issued.invite.expires_at)}</p>
          <SmallButton
            onPress={() => {
              setIssued(null);
            }}
          >
            Dismiss code
          </SmallButton>
        </div>
      )}
      {pending && data && (
        <Confirmation
          pending={pending}
          busy={busy}
          onSave={(reason) => {
            start(() => pending.apply(reason));
          }}
          onCancel={() => {
            setPending(null);
          }}
        />
      )}
      {data && (
        <div className="grid min-w-0 gap-4 tabular-nums" inert={directoryBlocked}>
          {section === "Accounts & invites" && (
            <Accounts data={data} stage={setPending} issue={start} />
          )}
          {section === "Access & entitlements" && (
            <>
              <Grants data={data} stage={setPending} />
              <IssuerAccess data={data} stage={setPending} />
            </>
          )}
          {section === "Coverage owners" && (
            <IssuerAccess data={data} coverage stage={setPending} />
          )}
          {section === "Desk roster & defaults" && (
            <DeskRoster
              accounts={data.accounts}
              Sheet={Sheet}
              onBusyChange={setRosterBusy}
              onPermissionDenied={clearDirectory}
            />
          )}
          {section === "Audit log" && <Audit data={data} />}
        </div>
      )}
    </AdminTabFrame>
  );
}
