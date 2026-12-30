import { RequestError, postJson, request } from "../../connected/api";

const accountsPath = "/auth/accounts";
const sessionsPath = "/auth/sessions";
const usersPath = "/admin/api/users";
const rosterPath = "/admin/api/desk-roster";
const defaultsPath = "/admin/api/desk-defaults";
const governancePaths = {
  grant: `${usersPath}/feature-grants`,
  owner: `${usersPath}/coverage-owners`,
  entitlement: `${usersPath}/deal-entitlements`,
};
const researchNotes = "iq_research_notes";
type Check<T> = (value: unknown) => value is T;
type Checked<T> = T extends Check<infer Value> ? Value : never;
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isId = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value > 0;
const isCount = (value: unknown): value is number => value === 0 || isId(value);
const isText = (value: unknown) => typeof value === "string";
const isNonemptyText = (value: unknown): value is string => isText(value) && value.length > 0;
const isBoolean = (value: unknown) => typeof value === "boolean";

function oneOf<T extends string>(...options: T[]): Check<T> {
  return (value): value is T => options.some((option) => option === value);
}
function record<T>(fields: { [Key in keyof T]: Check<T[Key]> }): Check<T> {
  const checks = Object.entries<Check<unknown>>(fields);
  return (value): value is T =>
    isRecord(value) && checks.every(([key, check]) => check(value[key]));
}
function list<T>(check: Check<T>): Check<T[]> {
  return (value): value is T[] => Array.isArray(value) && value.every(check);
}

const isRosterAction = oneOf("add", "remove");
const isMemberStatus = oneOf("active", "removed");
const isDefaultStatus = oneOf("active", "withdrawn");
const memberKey = { desk_id: isNonemptyText, account_id: isId };
const defaultKey = { desk_id: isNonemptyText, app_id: isNonemptyText, approved_version: isId };
const isMember = record({
  ...memberKey,
  status: isMemberStatus,
  roster_rev: isCount,
  updated_by: isId,
  updated_at: isText,
});
const isRosterAudit = record({
  ...memberKey,
  audit_id: isId,
  action: isRosterAction,
  roster_rev: isCount,
  reason: isText,
  actor_id: isId,
  recorded_at: isText,
});
const isDeskDefault = record({
  ...defaultKey,
  status: isDefaultStatus,
  approved_by: isId,
  reason: isText,
  updated_at: isText,
});
const isRoster = record({
  rosterRev: isCount,
  members: list(isMember),
  audit: list(isRosterAudit),
});
const isDeskDefaults = record({ rosterRev: isCount, defaults: list(isDeskDefault) });
type RosterUpdate = Pick<Checked<typeof isMember>, "desk_id" | "account_id"> & {
  action: Checked<typeof isRosterAction>;
  expected_roster_rev: number;
  reason: string;
};
type DefaultUpdate = Omit<Checked<typeof isDeskDefault>, "approved_by" | "updated_at">;
const isRosterReceipt = record({
  status: isMemberStatus,
  rosterRev: isCount,
  revokedShares: isCount,
});
const isDefaultReceipt = record({ status: isDefaultStatus, rosterRev: isCount });

async function checkedDeskReply<T>(path: string, check: Check<T>, init?: RequestInit) {
  const reply = await request<unknown>(path, init);
  if (!check(reply)) throw new Error("Invalid desk governance response");
  return reply;
}
export const loadDeskRoster = () => checkedDeskReply(rosterPath, isRoster);
export const loadDeskDefaults = () => checkedDeskReply(defaultsPath, isDeskDefaults);
export const updateDeskRoster = (payload: RosterUpdate) =>
  checkedDeskReply(rosterPath, isRosterReceipt, postJson(payload));
export const setDeskDefault = (payload: DefaultUpdate) =>
  checkedDeskReply(defaultsPath, isDefaultReceipt, postJson(payload));

function deskConflict(error: unknown, code: string) {
  return error instanceof RequestError && error.status === 409 && error.message === code;
}

const isProfile = oneOf("reader", "analyst", "admin");
const isClearance = oneOf("private_read", "private_write", "owner");
const isAccount = record({
  id: isId,
  display_name: isNonemptyText,
  profile_type: isProfile,
  email: isText,
  disabled: isBoolean,
  state: oneOf("active", "invited", "needs_invite", "disabled"),
});
const isSession = record({ id: isText, user_id: isId, created_at: isText, expires_at: isText });
const isGrant = record({ user_id: isId, feature: isText, enabled: isBoolean });
const isOwner = record({ issuer_id: isText, owner_user_id: isId });
const isEntitlement = record({ issuer_id: isText, user_id: isId, clearance: isClearance });
const isAudit = record({
  id: isId,
  source: oneOf("d1019", "adm_audit_log"),
  actor_id: (value: unknown): value is number | null => value === null || isId(value),
  action: isText,
  target: isText,
  reason: isText,
  created_at: isText,
});
const isIssuedInvite = record({
  account: isAccount,
  invite: record({ code: isNonemptyText, expires_at: isNonemptyText }),
});
export type Profile = Checked<typeof isProfile>;
export type Clearance = Checked<typeof isClearance>;
export type Account = Checked<typeof isAccount>;
export type IssuedInvite = Checked<typeof isIssuedInvite>;
export type Change =
  | { kind: "grant"; user_id: number; before: boolean; enabled: boolean }
  | { kind: "owner"; issuer_id: string; before: number | null; owner_user_id: number | null }
  | {
      kind: "entitlement";
      issuer_id: string;
      user_id: number;
      before: Clearance | null;
      clearance: Clearance | null;
    };

export function permissionDenied(error: unknown): boolean {
  return error instanceof RequestError && (error.status === 401 || error.status === 403);
}
export function failureMessage(error: unknown): string {
  if (permissionDenied(error)) return "Permission denied. Sign in with an Admin account.";
  if (deskConflict(error, "stale_roster_rev"))
    return "The roster revision changed. Refresh roster before trying again.";
  if (deskConflict(error, "sharing_held_pending_d04a"))
    return "Activating desk defaults is held pending D04a approval. You can still withdraw existing defaults and view the roster.";
  if (error instanceof RequestError && [400, 409, 422].includes(error.status))
    return `The server refused this change: ${error.message}.`;
  if (error instanceof RequestError && error.status === 503)
    return "The service is currently unavailable. Try again.";
  if (error instanceof RequestError && error.message === "account not found")
    return "That account is no longer available. Refresh the directory.";
  if (error instanceof RequestError && (error.status === 404 || error.status === 501))
    return "Not available on this server";
  return "The request could not be completed. Try again.";
}

async function readRows(path: string, key: string) {
  const response = await request<unknown>(path);
  const rows = isRecord(response) ? response[key] : null;
  if (!Array.isArray(rows)) throw new Error("Invalid directory response");
  return rows as unknown[];
}
async function readOptional<T>(path: string, key: string, check: Check<T>): Promise<T[] | string> {
  try {
    const rows = await readRows(path, key);
    if (!rows.every(check)) throw new Error("Invalid directory response");
    return rows;
  } catch (error) {
    if (permissionDenied(error)) throw error;
    return failureMessage(error);
  }
}

export async function loadDirectory() {
  const identity = await request<unknown>("/auth/me");
  const account = isRecord(identity) ? identity.account : null;
  if (
    !isRecord(account) ||
    !isId(account.id) ||
    account.profile_type !== "admin" ||
    (account.local !== undefined && account.local !== false)
  )
    throw new RequestError("forbidden", 403);
  const accounts = await readRows(accountsPath, "accounts");
  const viewer = accounts.find((row) => isRecord(row) && row.id === account.id);
  if (!isAccount(viewer) || viewer.profile_type !== "admin" || viewer.disabled || !viewer.email)
    throw new RequestError("forbidden", 403);
  if (!accounts.every(isAccount)) throw new Error("Invalid directory response");
  const [sessions, grants, owners, entitlements, audit] = await Promise.all([
    readOptional(sessionsPath, "sessions", isSession),
    readOptional(governancePaths.grant, "grants", isGrant),
    readOptional(governancePaths.owner, "coverage_owners", isOwner),
    readOptional(governancePaths.entitlement, "deal_entitlements", isEntitlement),
    readOptional(`${usersPath}/audit-log`, "entries", isAudit),
  ]);
  const notes =
    typeof grants === "string" ? grants : grants.filter((g) => g.feature === researchNotes);
  return { self: viewer.id, accounts, sessions, grants: notes, owners, entitlements, audit };
}

async function checkedInvite(path: string, init: RequestInit): Promise<IssuedInvite> {
  const reply = await request<unknown>(path, init);
  if (!isIssuedInvite(reply)) throw new Error("Invalid invite response");
  return reply;
}
async function commit(path: string, payload: object) {
  const reply = await request<{ ok?: boolean }>(path, postJson(payload));
  if (reply.ok !== true) throw new Error("The server did not acknowledge the change");
  return null;
}

export const accountActions = {
  invite: (name: string, email: string, profile_type: Profile) =>
    checkedInvite(accountsPath, postJson({ name, email, profile_type })),
  reset: (id: number) => checkedInvite(`${accountsPath}/${String(id)}/reset`, { method: "POST" }),
  revoke: (session_id: string) => commit(`${sessionsPath}/revoke`, { session_id }),
};
export function saveChange({ kind, ...change }: Change, reason: string) {
  const payload = kind === "grant" ? { ...change, feature: researchNotes } : change;
  return commit(governancePaths[kind], { ...payload, reason });
}
