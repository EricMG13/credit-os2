import { useEffect, useRef, useState } from "react";
import type { ComponentType, ReactNode, SubmitEvent } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Input } from "@/components/base/input/input";
import { stamp } from "../../connected/runFigures";
import type { SheetProps } from "./UsersGovernanceTab";
import {
  failureMessage,
  loadDeskDefaults,
  loadDeskRoster,
  permissionDenied,
  setDeskDefault,
  updateDeskRoster,
  type Account,
} from "./usersGovernanceApi";

const editor = { method: "post", className: "flex flex-wrap items-end gap-3 text-small" };
const input = { className: "max-w-36", isRequired: true };
const reason = { ...input, name: "reason", maxLength: 200, pattern: ".*\\S.*" };
const versionInput = { ...input, inputMode: "numeric", pattern: "[1-9][0-9]*" } as const;
const selectClass = "min-h-10 rounded-ds-sm border border-border-control bg-surface-card px-2";
type DeskData = Awaited<ReturnType<typeof loadDeskData>>;
type Draft<T> = T & { key: number };
async function deskResult<T>(request: Promise<T>, label: string) {
  try {
    return { value: await request, error: null };
  } catch (failure) {
    if (permissionDenied(failure)) throw failure;
    return { value: null, error: `${label}: ${failureMessage(failure)}` };
  }
}

async function loadDeskData(controller: AbortController) {
  const { signal } = controller;
  try {
    const [roster, defaults] = await Promise.all([
      deskResult(loadDeskRoster(signal), "Desk roster"),
      deskResult(loadDeskDefaults(signal), "Desk defaults"),
    ]);
    return {
      roster: roster.value,
      rosterError: roster.error,
      defaults: defaults.value,
      defaultsError: defaults.error,
    };
  } catch (failure) {
    controller.abort();
    throw failure;
  }
}

function field(form: FormData, key: string) {
  const value = form.get(key);
  return typeof value === "string" ? value.trim() : "";
}
const focusReason = (input: HTMLInputElement | null) => {
  input?.focus();
};

type PickerProps = { label: string; name: string; value: string; children: ReactNode };
function Picker({ label, name, value, children }: PickerProps) {
  return (
    <label className="grid gap-1">
      {label}
      <select name={name} defaultValue={value} required className={selectClass}>
        {children}
      </select>
    </label>
  );
}

export default function DeskRosterSection({
  accounts,
  Sheet,
  onBusyChange,
  onPermissionDenied,
}: {
  accounts: Account[];
  Sheet: ComponentType<SheetProps>;
  onBusyChange?: (busy: boolean) => void;
  onPermissionDenied?: (message: string) => void;
}) {
  const [data, setData] = useState<DeskData | null>(null);
  const [busy, setBusy] = useState(true);
  const [{ error, notice }, setFeedback] = useState<{ error?: string; notice?: string }>({});
  const locked = useRef(false);
  const [member, setMember] = useState<Draft<NonNullable<DeskData["roster"]>["members"][number]>>();
  const [deskDefault, setDefault] =
    useState<Draft<NonNullable<DeskData["defaults"]>["defaults"][number]>>();
  const { roster, rosterError, defaults, defaultsError } = data ?? {};

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    onBusyChange?.(true);
    async function load() {
      try {
        const snapshot = await loadDeskData(controller);
        if (active) setData(snapshot);
      } catch (failure) {
        if (!active) return;
        const error = failureMessage(failure);
        setData(null);
        setMember(undefined);
        setDefault(undefined);
        setFeedback({ error });
        onPermissionDenied?.(error);
      } finally {
        if (active) {
          setBusy(false);
          onBusyChange?.(false);
        }
      }
    }
    void load();
    return () => {
      active = false;
      controller.abort();
      onBusyChange?.(false);
    };
  }, [onBusyChange, onPermissionDenied]);

  async function refresh(change?: () => Promise<string>) {
    if (locked.current || busy) return;
    locked.current = true;
    onBusyChange?.(true);
    setBusy(true);
    setFeedback({});
    try {
      const notice = change ? await change() : undefined;
      setData(await loadDeskData(new AbortController()));
      setFeedback({ notice });
    } catch (failure) {
      const error = failureMessage(failure);
      if (permissionDenied(failure)) {
        setData(null);
        setMember(undefined);
        setDefault(undefined);
        onPermissionDenied?.(error);
      }
      setFeedback({ error });
    } finally {
      locked.current = false;
      setBusy(false);
      onBusyChange?.(false);
    }
  }

  function saveMember(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const reason = field(form, "reason");
    const desk_id = field(form, "desk");
    const account_id = Number(field(form, "account"));
    const action = field(form, "action");
    if (!roster || !reason || !desk_id || (action !== "add" && action !== "remove")) return;
    if (!Number.isSafeInteger(account_id) || account_id <= 0) return;
    void refresh(async () => {
      const result = await updateDeskRoster({
        desk_id,
        account_id,
        action,
        reason,
        expected_roster_rev: roster.rosterRev,
      });
      element.reset();
      return "Roster updated. Revoked shares: " + String(result.revokedShares) + ".";
    });
  }

  function saveDefault(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const reason = field(form, "reason");
    const desk_id = field(form, "desk");
    const app_id = field(form, "app");
    const approved_version = Number(field(form, "version"));
    const status = field(form, "status");
    if (!defaults || !reason || !desk_id || !app_id || approved_version < 1) return;
    if (!Number.isSafeInteger(approved_version) || (status !== "active" && status !== "withdrawn"))
      return;
    void refresh(async () => {
      await setDeskDefault({ desk_id, app_id, approved_version, status, reason });
      element.reset();
      return status === "active" ? "Desk default approved." : "Desk default withdrawn.";
    });
  }

  const names = new Map(accounts.map((a) => [a.id, a.display_name + " (" + a.email + ")"]));
  const rosterRev = roster?.rosterRev ?? defaults?.rosterRev;
  const version = deskDefault?.approved_version.toString();
  const button = { size: "sm" as const, isDisabled: busy };
  const actionButton = (label: string, onPress: () => void) => (
    <Button key={label} {...button} color="secondary" onPress={onPress}>
      {label}
    </Button>
  );
  return (
    <>
      <div className="flex items-center gap-3">
        {rosterRev !== undefined && <Badge className="tabular-nums">Roster rev {rosterRev}</Badge>}
        <Button
          {...button}
          color="secondary"
          onPress={() => {
            void refresh();
          }}
        >
          Refresh roster
        </Button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {[error, rosterError, defaultsError].filter(Boolean).map((message) => (
        <p key={message} role="alert" className="text-small text-error-text">
          {message}
        </p>
      ))}
      {busy && <p role="status">Contacting the server…</p>}
      {roster && (
        <>
          <Sheet
            title="Desk memberships"
            headers={["Desk ID", "Account", "Status", "Rev", "Updated", "Action"]}
            rows={roster.members.map((row) => ({
              key: JSON.stringify([row.desk_id, row.account_id]),
              cells: [
                row.desk_id,
                names.get(row.account_id) ?? "Account " + String(row.account_id),
                row.status === "active" ? "Active" : "Removed",
                row.roster_rev,
                stamp(row.updated_at),
                row.status === "active" &&
                  actionButton("Remove", () => {
                    setMember((prior) => ({ ...row, key: (prior?.key ?? 0) + 1 }));
                  }),
              ],
            }))}
          />
          <form {...editor} key={member?.key} aria-label="Desk membership" onSubmit={saveMember}>
            <Input {...input} label="Desk ID" name="desk" defaultValue={member?.desk_id} />
            <Picker label="Account" name="account" value={member ? String(member.account_id) : ""}>
              <option value="">Select account</option>
              {Array.from(names, ([id, name]) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
              {member && !names.has(member.account_id) && (
                <option value={member.account_id}>Account {member.account_id}</option>
              )}
            </Picker>
            <Picker label="Action" name="action" value={member ? "remove" : "add"}>
              <option value="add">Add</option>
              <option value="remove">Remove</option>
            </Picker>
            <Input {...reason} label="Roster reason" ref={member && focusReason} />
            <Button {...button} type="submit">
              Save membership
            </Button>
          </form>
        </>
      )}
      {defaults && (
        <>
          <Sheet
            title="Desk defaults"
            headers={["Desk ID", "App ID", "Version", "Status", "Reason", "Action"]}
            rows={defaults.defaults.map((row) => ({
              key: JSON.stringify([row.desk_id, row.app_id]),
              cells: [
                row.desk_id,
                row.app_id,
                row.approved_version,
                row.status === "active" ? "Active" : "Withdrawn",
                row.reason,
                row.status === "active" &&
                  actionButton("Withdraw", () => {
                    setDefault((prior) => ({ ...row, key: (prior?.key ?? 0) + 1 }));
                  }),
              ],
            }))}
          />
          <form {...editor} key={deskDefault?.key} aria-label="Desk default" onSubmit={saveDefault}>
            <Input {...input} label="Desk ID" name="desk" defaultValue={deskDefault?.desk_id} />
            <Input {...input} label="App ID" name="app" defaultValue={deskDefault?.app_id} />
            <Input {...versionInput} label="Version" name="version" defaultValue={version} />
            <Picker label="Status" name="status" value={deskDefault ? "withdrawn" : "active"}>
              <option value="active">Approve</option>
              <option value="withdrawn">Withdraw</option>
            </Picker>
            <Input {...reason} label="Default reason" ref={deskDefault && focusReason} />
            <Button {...button} type="submit">
              Save desk default
            </Button>
          </form>
        </>
      )}
      {roster && (
        <Sheet
          title="Desk roster audit log"
          headers={["Audit ID", "Desk ID", "Account ID", "Action", "Rev", "Reason", "Recorded"]}
          rows={roster.audit.map((row) => ({
            key: String(row.audit_id),
            cells: [
              row.audit_id,
              row.desk_id,
              row.account_id,
              row.action === "add" ? "Add" : "Remove",
              row.roster_rev,
              row.reason,
              stamp(row.recorded_at),
            ],
          }))}
        />
      )}
    </>
  );
}
