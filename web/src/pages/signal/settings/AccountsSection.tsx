import { useEffect, useRef, useState } from "react";
import { DotsHorizontal } from "@untitledui/icons";
import { Menu, MenuItem, MenuTrigger, Popover } from "react-aria-components";
import { RequestError, postJson, request } from "@/pages/connected/api";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Table } from "@/components/application/table/table";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Select } from "@/components/base/select/select";
import { FormDialog, type FormField } from "../parts/FormDialog";
import { useOnGone, useOpener } from "../parts/focus";
import { Section } from "./Section";

type ProfileType = "reader" | "analyst" | "admin";
const statusLabel = {
  active: "Active",
  invited: "Invited",
  needs_invite: "Needs a new invite",
  disabled: "Disabled",
};
type AdminDetails = {
  email: string;
  state: keyof typeof statusLabel;
  expiry: { source: string; label: string | null } | null;
};
type Invite = { name: string; code: string; expires: string | null };
type Account = {
  id: number;
  display_name: string;
  profile_type: ProfileType;
  disabled: boolean;
  signed_in_at: string | null;
  details: AdminDetails | null;
};
type Directory = { accounts: Account[] };
type SignedIn =
  | { account: null }
  | { account: { id: number; local: false } }
  | { account: { id: number; local: true; displayName: string; profileType: ProfileType } };
type AccountsResult =
  | { kind: "directory"; accounts: Account[]; self: number }
  | { kind: "local"; displayName: string; profileType: ProfileType };

const nameFormat = "Use a first name and one or two capital initials, for example Ana R or Ana MR.";
const invalidName = "Enter the person's name, at most 60 characters.";
const invalidEmail = "Enter a work email such as name@company.com.";
const saveFailed = "The change could not be saved. Try again.";
const refusals = new Map([
  ["400 invalid name", invalidName],
  ["400 invalid email", invalidEmail],
  ["409 email in use", "An account already uses that email."],
  ["409 name in use", "Too many accounts share that name. Add a middle name or initial."],
  ["409 keep at least one enabled Admin", "Keep at least one Admin who can sign in."],
  [
    "409 reset yourself",
    "You cannot reset your own passcode here. Ask another Admin, or use the host command.",
  ],
  ["409 account disabled", "Enable the account before resetting its passcode."],
  [
    "409 email unusable",
    "This account's email cannot be used to sign in. Disable it and invite the person again.",
  ],
]);
const profiles = (["reader", "analyst", "admin"] as const).map((id) => ({
  id,
  label: profileName(id),
}));
const inviteFields: readonly FormField[] = [
  { key: "name", kind: "text", label: "Full name", missing: invalidName, maxLength: 60 },
  { key: "email", kind: "text", label: "Work email", missing: invalidEmail },
  { key: "profile", kind: "choice", label: "Profile", options: profiles, value: "reader" },
];

class UnreadableAccounts extends Error {}

function profileName(profile: ProfileType): string {
  if (profile === "reader") return "Reader";
  if (profile === "analyst") return "Analyst";
  return "Admin";
}

function isProfileType(value: unknown): value is ProfileType {
  return value === "reader" || value === "analyst" || value === "admin";
}

const navigateTo = (path: string) => {
  window.location.assign(path);
};
const reloadPage = () => {
  window.location.reload();
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const dateInUTC = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
});
const clockInUTC = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  hourCycle: "h23",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const accountInstant =
  /^(\d{4}-\d{2}-\d{2})T((?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d)(\.\d+)?(Z|[+-]\d{2}:\d{2})$/u;

function formatAccountTime(value: string): string | null {
  const match = accountInstant.exec(value);
  if (!match) return null;
  const [, day = "", clock = "", fraction = "", zone = ""] = match;
  const calendarDate = new Date(`${day}T00:00:00Z`);
  if (!Number.isFinite(calendarDate.getTime()) || calendarDate.toISOString().slice(0, 10) !== day)
    return null;
  // Convert the whole seconds with the stated offset and retain the source's fractional digits.
  const instant = Date.parse(`${day}T${clock}${zone}`);
  if (!Number.isFinite(instant)) return null;
  return `${dateInUTC.format(instant)}, ${clockInUTC.format(instant)}${fraction} UTC`;
}

function readDetails(value: Record<string, unknown>): AdminDetails | null {
  if (!Object.hasOwn(value, "state")) return null;
  const { email, state, invite_expires_at: expires } = value;
  if (
    typeof email !== "string" ||
    (state !== "active" && state !== "invited" && state !== "needs_invite" && state !== "disabled")
  )
    throw new UnreadableAccounts();
  if (state !== "invited") {
    if (expires !== null) throw new UnreadableAccounts();
    return { email, state, expiry: null };
  }
  if (typeof expires !== "string") throw new UnreadableAccounts();
  const trimmed = expires.trim();
  // An expiry the strict format rejects shows as the service sent it; one row must not hide the directory.
  const label = trimmed === "" ? null : (formatAccountTime(trimmed) ?? trimmed);
  return { email, state, expiry: { source: expires, label } };
}

function LastSignIn({ at }: { at: string | null }) {
  if (at === null) return <span className="text-text-tertiary">No recorded sign-in</span>;
  const display = formatAccountTime(at);
  return display === null ? (
    <span className="text-text-secondary">Sign-in time unavailable</span>
  ) : (
    <time className="tabular-nums" dateTime={at}>
      {display}
    </time>
  );
}

const actionItem =
  "flex min-h-8 cursor-pointer items-center rounded-ds-sm px-3 text-small outline-hidden data-focused:bg-surface-subtle data-hovered:bg-surface-subtle";

function AccountActions({
  account,
  disabled,
  onAccessChange,
  onEditName,
  onReset,
}: {
  account: Account;
  disabled: boolean;
  onAccessChange: () => void;
  onEditName: (trigger: HTMLButtonElement | null) => void;
  onReset?: (trigger: HTMLButtonElement | null) => void;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const label = `Actions for ${account.display_name}`;
  return (
    <MenuTrigger>
      <Button
        ref={trigger}
        aria-label={label}
        color="secondary"
        size="sm"
        iconLeading={DotsHorizontal}
        isDisabled={disabled}
      />
      <Popover
        placement="bottom end"
        className="min-w-40 rounded-ds-md border border-border-subtle bg-surface-card p-1"
      >
        <Menu aria-label={label} className="text-text-primary outline-hidden">
          <MenuItem
            className={actionItem}
            onAction={() => {
              onEditName(trigger.current);
            }}
          >
            Set analyst name
          </MenuItem>
          <MenuItem className={actionItem} onAction={onAccessChange}>
            {account.disabled ? "Re-enable" : "Disable"}
          </MenuItem>
          {onReset && (
            <MenuItem
              className={actionItem}
              onAction={() => {
                onReset(trigger.current);
              }}
            >
              Reset passcode
            </MenuItem>
          )}
        </Menu>
      </Popover>
    </MenuTrigger>
  );
}

function InviteCode({
  invite,
  onDone,
  onGone,
}: {
  invite: Invite;
  onDone: () => void;
  onGone: () => void;
}) {
  useOnGone(onGone);
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(invite.code);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <ModalOverlay
      isOpen
      isDismissable={false}
      isKeyboardDismissDisabled
      onOpenChange={(open) => {
        if (!open) onDone();
      }}
    >
      <Modal className="sm:max-w-120">
        <Dialog aria-labelledby="invite-code-title" className="flex flex-col gap-4 p-5 sm:p-6">
          <h2 id="invite-code-title" className="font-display text-h3 text-text-primary">
            Invite code for {invite.name}
          </h2>
          <p className="select-all rounded-ds-md bg-surface-subtle p-3 font-mono text-h3 text-text-primary">
            {invite.code}
          </p>
          <p className="text-small text-text-secondary">
            {invite.expires === null
              ? "Invite expiry unavailable."
              : `Valid until ${invite.expires}.`}{" "}
            It works once and cannot be shown again. Pass it to {invite.name} yourself: Credit OS
            sends no email.
          </p>
          {copied !== null && (
            <p role="status" className="text-small">
              {copied
                ? "Code copied."
                : "The code could not be copied. Select and copy it manually."}
            </p>
          )}
          <div className="flex justify-end gap-3">
            <Button color="secondary" onPress={() => void copy()}>
              Copy code
            </Button>
            <Button onPress={onDone}>Done</Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

function readAccount(value: unknown): Account {
  if (!isRecord(value)) throw new UnreadableAccounts();
  const { id, display_name, profile_type, disabled, signed_in_at } = value;
  if (
    typeof id !== "number" ||
    !Number.isSafeInteger(id) ||
    id < 1 ||
    typeof display_name !== "string" ||
    !isProfileType(profile_type) ||
    typeof disabled !== "boolean" ||
    !(typeof signed_in_at === "string" || signed_in_at === null)
  ) {
    throw new UnreadableAccounts();
  }
  return {
    id,
    display_name,
    profile_type,
    disabled,
    signed_in_at,
    details: readDetails(value),
  };
}

export function readDirectory(value: unknown): Directory {
  if (!isRecord(value) || !Array.isArray(value.accounts)) throw new UnreadableAccounts();
  const accounts = value.accounts.map(readAccount);
  if (new Set(accounts.map((account) => account.id)).size !== accounts.length) {
    throw new UnreadableAccounts();
  }
  return { accounts };
}

function readSignedIn(value: unknown): SignedIn {
  if (!isRecord(value) || !Object.hasOwn(value, "account")) throw new UnreadableAccounts();
  if (value.account === null) return { account: null };
  if (
    !isRecord(value.account) ||
    typeof value.account.id !== "number" ||
    !Number.isSafeInteger(value.account.id) ||
    value.account.id < 1
  ) {
    throw new UnreadableAccounts();
  }
  if (Object.hasOwn(value.account, "local") && value.account.local === true) {
    if (
      typeof value.account.display_name !== "string" ||
      !isProfileType(value.account.profile_type)
    ) {
      throw new UnreadableAccounts();
    }
    return {
      account: {
        id: value.account.id,
        local: true,
        displayName: value.account.display_name,
        profileType: value.account.profile_type,
      },
    };
  }
  return { account: { id: value.account.id, local: false } };
}

async function readAccounts(signal: AbortSignal): Promise<AccountsResult> {
  const selfReply = await request<unknown>("/auth/me", { signal });
  const signedIn = readSignedIn(selfReply);
  if (signedIn.account === null) throw new RequestError("sign in first", 401);
  if (signedIn.account.local) {
    return {
      kind: "local",
      displayName: signedIn.account.displayName,
      profileType: signedIn.account.profileType,
    };
  }
  const selfId = signedIn.account.id;
  const directoryReply = await request<unknown>("/auth/accounts", { signal });
  const directory = readDirectory(directoryReply);
  const viewer = directory.accounts.find((account) => account.id === selfId);
  if (
    !viewer ||
    (viewer.profile_type === "admin" && directory.accounts.some((account) => !account.details))
  ) {
    throw new UnreadableAccounts();
  }
  return { kind: "directory", accounts: directory.accounts, self: selfId };
}

function requestFailure(error: unknown): { status: number | null; message: string } {
  if (error instanceof RequestError) {
    if (error.status === 401) return { status: 401, message: "Your sign-in has ended." };
    if (error.status === 403) return { status: 403, message: "Your account permissions changed." };
    if (error.status === 404)
      return { status: 404, message: "That account is no longer available." };
    return {
      status: error.status,
      message: refusals.get(`${String(error.status)} ${error.message}`) ?? saveFailed,
    };
  }
  if (error instanceof UnreadableAccounts) {
    return { status: null, message: "The account service returned unreadable account data." };
  }
  if (error instanceof TypeError) {
    return { status: null, message: "The account service could not be reached." };
  }
  throw error;
}

export function AccountsSection({
  profileType,
  onPermissionsChanged,
  navigate = navigateTo,
  reload = reloadPage,
}: {
  profileType: ProfileType;
  onPermissionsChanged?: () => void;
  navigate?: (path: string) => void;
  reload?: () => void;
}) {
  const [refreshKey, setRefreshKey] = useState(0);
  const [directory, setDirectory] = useState<{
    key: number;
    data: AccountsResult;
  } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const [notice, setNotice] = useState<string | null>(null);
  const [editingName, setEditingName] = useState<Account | null>(null);
  const [inviting, setInviting] = useState(false);
  const [resetting, setResetting] = useState<Account | null>(null);
  const [issued, setIssued] = useState<Invite | null>(null);
  const inviteButton = useRef<HTMLButtonElement>(null);
  const rowActionButton = useRef<HTMLButtonElement | null>(null);
  const opener = useOpener(() =>
    rowActionButton.current?.isConnected ? rowActionButton.current : inviteButton.current,
  );

  useEffect(() => {
    const controller = new AbortController();
    void readAccounts(controller.signal)
      .then((next) => {
        if (!controller.signal.aborted) setDirectory({ key: refreshKey, data: next });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const failure = requestFailure(error);
        setMessage(failure.message);
        if (failure.status === 401) navigate("/sign-in");
      });
    return () => {
      controller.abort();
    };
  }, [navigate, refreshKey]);

  const mutationFailure = (error: unknown) => {
    const failure = requestFailure(error);
    if (failure.status === 401) navigate("/sign-in");
    if (failure.status === 403 || failure.status === 404) {
      setEditingName(null);
      setInviting(false);
      setResetting(null);
      setMessage(failure.message);
      setRefreshKey((key) => key + 1);
      if (failure.status === 403) onPermissionsChanged?.();
    }
    return failure;
  };

  const issue = async (path: string, options: RequestInit, target?: number) => {
    setMessage(null);
    setNotice(null);
    try {
      const reply = await request<unknown>(path, options);
      if (!isRecord(reply) || !isRecord(reply.invite)) throw new UnreadableAccounts();
      const account = readAccount(reply.account);
      const { code, expires_at: expires } = reply.invite;
      const expiry = account.details?.expiry;
      if (
        (target !== undefined && account.id !== target) ||
        account.details?.state !== "invited" ||
        !expiry ||
        expiry.source !== expires ||
        typeof code !== "string" ||
        code.length === 0
      )
        throw new UnreadableAccounts();
      setInviting(false);
      setResetting(null);
      setIssued({ name: account.display_name, code, expires: expiry.label });
      setRefreshKey((key) => key + 1);
      return null;
    } catch (error) {
      const failure = mutationFailure(error);
      return failure.status === null ? saveFailed : failure.message;
    }
  };

  const saveName = async (account: Account, name: string) => {
    setBusy(account.id);
    setMessage(null);
    setNotice(null);
    try {
      const result = await request<unknown>(
        `/auth/accounts/${String(account.id)}/analyst-name`,
        postJson({ analyst_name: name }),
      );
      if (
        !isRecord(result) ||
        !isRecord(result.account) ||
        result.account.id !== account.id ||
        result.account.analyst_name_override !== name
      )
        throw new UnreadableAccounts();
      setNotice(`Run preparation will use ${name} for ${account.display_name}.`);
      return null;
    } catch (error) {
      const failure = mutationFailure(error);
      return failure.status === 400 ? nameFormat : failure.message;
    } finally {
      setBusy(null);
    }
  };

  const mutate = async (
    account: Account,
    change: "enable" | "disable" | { profile_type: ProfileType },
  ) => {
    setBusy(account.id);
    setMessage(null);
    setNotice(null);
    try {
      const result = await request<unknown>(
        `/auth/accounts/${String(account.id)}/${typeof change === "string" ? change : "profile-type"}`,
        typeof change === "string" ? { method: "POST" } : postJson(change),
      );
      if (!isRecord(result) || !Object.hasOwn(result, "account")) throw new UnreadableAccounts();
      const updated = readAccount(result.account);
      if (updated.id !== account.id || (change === "enable" && updated.disabled)) {
        throw new UnreadableAccounts();
      }
      const selfId = directory?.data.kind === "directory" ? directory.data.self : undefined;
      if (account.id === selfId) {
        if (updated.disabled) {
          navigate("/sign-in");
        } else {
          reload();
        }
        return;
      }
      if (change === "enable") {
        setNotice(
          updated.details?.state === "active"
            ? `${account.display_name} can sign in again with their ${profileName(updated.profile_type)} profile.`
            : `${account.display_name}'s account was re-enabled.`,
        );
      }
      setRefreshKey((key) => key + 1);
    } catch (error) {
      setMessage(mutationFailure(error).message);
    } finally {
      setBusy(null);
    }
  };

  const currentDirectory = directory?.key === refreshKey ? directory.data : null;
  const admin =
    profileType === "admin" &&
    currentDirectory?.kind === "directory" &&
    currentDirectory.accounts.some(
      (account) =>
        account.id === currentDirectory.self &&
        account.profile_type === "admin" &&
        !account.disabled,
    );
  return (
    <Section
      title="Accounts"
      wide={currentDirectory?.kind === "directory"}
      hint={admin ? undefined : "Account access and profile are controlled by an Admin."}
      action={
        admin && (
          <Button
            ref={inviteButton}
            size="sm"
            isDisabled={busy !== null}
            onPress={() => {
              rowActionButton.current = null;
              opener.remember();
              setInviting(true);
            }}
          >
            Invite someone
          </Button>
        )
      }
    >
      {issued !== null ? (
        <InviteCode
          invite={issued}
          onDone={() => {
            setIssued(null);
          }}
          onGone={opener.restore}
        />
      ) : admin && inviting ? (
        <FormDialog
          open
          lockWhileSending
          title="Invite someone"
          fields={inviteFields}
          action="Create invite"
          onSend={({ text }) =>
            issue(
              "/auth/accounts",
              postJson({ name: text.name, email: text.email, profile_type: text.profile }),
            )
          }
          onClose={() => {
            setInviting(false);
          }}
          onGone={opener.restore}
        />
      ) : admin && resetting !== null ? (
        <FormDialog
          open
          lockWhileSending
          title={`Reset ${resetting.display_name}'s passcode?`}
          intro="Their passcode and sessions stop working now. You will get a new invite code to pass on."
          fields={[]}
          action="Reset passcode"
          destructive
          onSend={() =>
            issue(`/auth/accounts/${String(resetting.id)}/reset`, { method: "POST" }, resetting.id)
          }
          onClose={() => {
            setResetting(null);
          }}
          onGone={opener.restore}
        />
      ) : null}
      {notice !== null && message === null ? (
        <p role="status" className="mb-3 text-small">
          {notice}
        </p>
      ) : null}
      {admin && editingName !== null ? (
        <FormDialog
          key={editingName.id}
          open
          title={`Set analyst name for ${editingName.display_name}`}
          intro="This name appears in run preparation."
          fields={[
            {
              key: "name",
              kind: "text",
              label: "Analyst name",
              hint: nameFormat,
              missing: nameFormat,
              maxLength: 80,
            },
          ]}
          action="Save name"
          onSend={({ text }) => saveName(editingName, text.name ?? "")}
          onClose={() => {
            setEditingName(null);
          }}
          onGone={opener.restore}
        />
      ) : null}
      {message === null ? null : (
        <p role="alert" className="mb-3 text-small text-text-secondary">
          {message}
        </p>
      )}
      {admin && currentDirectory.accounts.length === 1 && (
        <p className="mb-3 text-small text-text-secondary">No one else has been invited yet.</p>
      )}
      {currentDirectory === null ? (
        message === null ? (
          <p role="status">Loading accounts…</p>
        ) : null
      ) : currentDirectory.kind === "local" ? (
        <div className="rounded-ds-md border border-border-subtle bg-surface-subtle p-4 text-small text-text-secondary">
          <p className="font-medium text-text-primary">
            {`Local work-PC mode: signed in on this device as ${currentDirectory.displayName} (${profileName(currentDirectory.profileType)}).`}
          </p>
          <p className="mt-1">Accounts are managed here only when sign-in is on.</p>
        </div>
      ) : (
        <div
          role="region"
          aria-label="Accounts table"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="max-w-full overflow-x-auto rounded-ds-lg border border-border-subtle bg-surface-card outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2 [&>div]:overflow-x-visible"
        >
          <Table
            aria-label="Accounts"
            size="sm"
            className={admin ? "min-w-156 table-fixed [&_td]:px-2 [&_th]:px-2" : "min-w-120"}
          >
            <Table.Header>
              <Table.Head
                id="account"
                isRowHeader
                label="Account"
                className={admin ? "w-[17%]" : undefined}
              />
              <Table.Head id="profile" label="Profile" className={admin ? "w-[20%]" : undefined} />
              {admin ? <Table.Head id="email" label="Email" className="w-[21%]" /> : null}
              <Table.Head
                id="status"
                label={admin ? "Status" : "Access"}
                className={admin ? "w-[12%]" : undefined}
              />
              <Table.Head
                id="signed-in"
                label="Last recorded sign-in"
                className={admin ? "w-[22%]" : undefined}
              />
              {admin ? <Table.Head id="actions" label="Actions" className="w-[8%]" /> : null}
            </Table.Header>
            <Table.Body items={currentDirectory.accounts} dependencies={[admin, busy]}>
              {(account) => (
                <Table.Row id={String(account.id)}>
                  <Table.Cell>
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span className="min-w-0 font-medium wrap-anywhere text-text-primary">
                        {account.display_name}
                      </span>
                      {account.id === currentDirectory.self ? (
                        <span className="text-caption whitespace-nowrap text-text-tertiary">
                          You
                        </span>
                      ) : null}
                    </span>
                  </Table.Cell>
                  <Table.Cell>
                    {admin ? (
                      <Select
                        aria-label={`Profile: ${account.display_name}`}
                        isDisabled={busy !== null}
                        items={profiles}
                        value={account.profile_type}
                        onChange={(key) => {
                          const profile = String(key);
                          if (isProfileType(profile))
                            void mutate(account, { profile_type: profile });
                        }}
                      >
                        {(item) => <Select.Item id={item.id} label={item.label} />}
                      </Select>
                    ) : (
                      profileName(account.profile_type)
                    )}
                  </Table.Cell>
                  {admin ? (
                    <Table.Cell className="wrap-anywhere">
                      {account.details?.email || (
                        <span className="text-text-tertiary">Email unavailable</span>
                      )}
                    </Table.Cell>
                  ) : null}
                  <Table.Cell>
                    {admin && account.details ? (
                      <Badge
                        size="sm"
                        color={
                          account.details.state === "active"
                            ? "brand"
                            : account.details.state === "needs_invite"
                              ? "warning"
                              : "gray"
                        }
                        className="max-w-full rounded-ds-sm wrap-anywhere whitespace-normal"
                      >
                        {account.details.expiry === null ? (
                          statusLabel[account.details.state]
                        ) : account.details.expiry.label === null ? (
                          <>
                            Invited · <span>Invite expiry unavailable</span>
                          </>
                        ) : (
                          `Invited · until ${account.details.expiry.label}`
                        )}
                      </Badge>
                    ) : account.disabled ? (
                      "Disabled"
                    ) : (
                      "Enabled"
                    )}
                  </Table.Cell>
                  <Table.Cell>
                    <LastSignIn at={account.signed_in_at} />
                  </Table.Cell>
                  {admin ? (
                    <Table.Cell>
                      <AccountActions
                        account={account}
                        disabled={busy !== null}
                        onAccessChange={() => {
                          void mutate(account, account.disabled ? "enable" : "disable");
                        }}
                        onEditName={(trigger) => {
                          opener.forget();
                          rowActionButton.current = trigger;
                          setEditingName(account);
                        }}
                        onReset={
                          account.id === currentDirectory.self
                            ? undefined
                            : (trigger) => {
                                opener.forget();
                                rowActionButton.current = trigger;
                                setResetting(account);
                              }
                        }
                      />
                    </Table.Cell>
                  ) : null}
                </Table.Row>
              )}
            </Table.Body>
          </Table>
        </div>
      )}
    </Section>
  );
}
