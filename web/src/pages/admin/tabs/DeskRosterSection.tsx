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
type DeskData = Awaited<ReturnType<typeof loadDeskData>>;
type Draft<T> = T & { key: number };

async function loadDeskData() {
  const [roster, defaults] = await Promise.all([loadDeskRoster(), loadDeskDefaults()]);
  return { roster, defaults: defaults.defaults };
}

function field(form: FormData, key: string) {
  const value = form.get(key);
  return typeof value === "string" ? value.trim() : "";
}

function focusReason(input: HTMLInputElement | null) {
  input?.focus();
}

function Reason({ label, staged }: { label: string; staged: boolean }) {
  return <Input {...reason} label={label} ref={staged ? focusReason : undefined} />;
}

type PickerProps = { label: string; name: string; value: string; children: ReactNode };
function Picker({ label, name, value, children }: PickerProps) {
  return (
    <label className="grid gap-1">
      {label}
      <select
        name={name}
        defaultValue={value}
        required
        className="min-h-10 rounded-ds-sm border border-border-control bg-surface-card px-2"
      >
        {children}
      </select>
    </label>
  );
}

export default function DeskRosterSection({
  accounts,
  Sheet,
}: {
  accounts: Account[];
  Sheet: ComponentType<SheetProps>;
}) {
  const [data, setData] = useState<DeskData | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const locked = useRef(false);
  const [member, setMember] = useState<Draft<DeskData["roster"]["members"][number]>>();
  const [deskDefault, setDefault] = useState<Draft<DeskData["defaults"][number]>>();

  useEffect(() => {
    let active = true;
    void loadDeskData().then(
      (snapshot) => {
        if (!active) return;
        setData(snapshot);
        setBusy(false);
      },
      (failure: unknown) => {
        if (!active) return;
        setError(failureMessage(failure));
        setBusy(false);
      },
    );
    return () => {
      active = false;
    };
  }, []);

  async function refresh(change?: () => Promise<string>) {
    if (locked.current || busy) return;
    locked.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    let reading = !change;
    try {
      if (change) setNotice(await change());
      reading = true;
      setData(await loadDeskData());
    } catch (failure) {
      if (reading || permissionDenied(failure)) setData(null);
      setError(failureMessage(failure));
    } finally {
      locked.current = false;
      setBusy(false);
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
    if (!data || !reason || !desk_id || account_id < 1 || !Number.isSafeInteger(account_id)) return;
    if (action !== "add" && action !== "remove") return;
    void refresh(async () => {
      const result = await updateDeskRoster({
        desk_id,
        account_id,
        action,
        reason,
        expected_roster_rev: data.roster.rosterRev,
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
    if (!reason || !desk_id || !app_id || approved_version < 1) return;
    if (!Number.isSafeInteger(approved_version) || (status !== "active" && status !== "withdrawn"))
      return;
    void refresh(async () => {
      await setDeskDefault({ desk_id, app_id, approved_version, status, reason });
      element.reset();
      return status === "active" ? "Desk default approved." : "Desk default withdrawn.";
    });
  }

  const names = new Map(accounts.map((a) => [a.id, a.display_name + " (" + a.email + ")"]));
  const button = { size: "sm" as const, isDisabled: busy };
  const rowAction = (label: string, onPress: () => void) => (
    <Button key={label} {...button} color="secondary" onPress={onPress}>
      {label}
    </Button>
  );
  return (
    <>
      <div className="flex items-center gap-3">
        {data && <Badge className="tabular-nums">Roster rev {data.roster.rosterRev}</Badge>}
        <Button {...button} color="secondary" onPress={() => void refresh()}>
          Refresh roster
        </Button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p role="alert" className="text-small text-error-text">
          {error}
        </p>
      )}
      {busy && <p role="status">Contacting the server…</p>}
      {data && (
        <div className="grid min-w-0 gap-4">
          <Sheet
            title="Desk memberships"
            headers={["Desk ID", "Account", "Status", "Rev", "Updated", "Action"]}
            rows={data.roster.members.map((row) => ({
              key: JSON.stringify([row.desk_id, row.account_id]),
              cells: [
                row.desk_id,
                names.get(row.account_id) ?? "Account " + String(row.account_id),
                row.status === "active" ? "Active" : "Removed",
                row.roster_rev,
                stamp(row.updated_at),
                row.status === "active" &&
                  rowAction("Remove", () => {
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
            <Reason label="Roster reason" staged={Boolean(member)} />
            <Button {...button} type="submit">
              Save membership
            </Button>
          </form>
          <Sheet
            title="Desk defaults"
            headers={["Desk ID", "App ID", "Version", "Status", "Reason", "Action"]}
            rows={data.defaults.map((row) => ({
              key: JSON.stringify([row.desk_id, row.app_id]),
              cells: [
                row.desk_id,
                row.app_id,
                row.approved_version,
                row.status === "active" ? "Active" : "Withdrawn",
                row.reason,
                row.status === "active" &&
                  rowAction("Withdraw", () => {
                    setDefault((prior) => ({ ...row, key: (prior?.key ?? 0) + 1 }));
                  }),
              ],
            }))}
          />
          <form {...editor} key={deskDefault?.key} aria-label="Desk default" onSubmit={saveDefault}>
            <Input {...input} label="Desk ID" name="desk" defaultValue={deskDefault?.desk_id} />
            <Input {...input} label="App ID" name="app" defaultValue={deskDefault?.app_id} />
            <Input
              {...input}
              label="Version"
              name="version"
              inputMode="numeric"
              pattern="[1-9][0-9]*"
              defaultValue={deskDefault ? String(deskDefault.approved_version) : undefined}
            />
            <Picker label="Status" name="status" value={deskDefault ? "withdrawn" : "active"}>
              <option value="active">Approve</option>
              <option value="withdrawn">Withdraw</option>
            </Picker>
            <Reason label="Default reason" staged={Boolean(deskDefault)} />
            <Button {...button} type="submit">
              Save desk default
            </Button>
          </form>
          <Sheet
            title="Desk roster audit log"
            headers={["Audit ID", "Desk ID", "Account ID", "Action", "Rev", "Reason", "Recorded"]}
            rows={data.roster.audit.map((row) => ({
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
        </div>
      )}
    </>
  );
}
