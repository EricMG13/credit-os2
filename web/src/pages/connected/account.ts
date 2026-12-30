type ProfileType = "reader" | "analyst" | "admin";
export type AdminAccess = "off" | "loading" | "admin" | "other";
export type Account = {
  id: number;
  display_name: string;
  profile_type: ProfileType;
  local?: boolean;
  capabilities?: { iq_access?: boolean };
};
export type AccountReadResult =
  | { kind: "authenticated"; account: Account }
  | { kind: "unauthenticated" }
  | { kind: "unavailable" };

export function hasIqAccess(account: Account | null, mode: AdminAccess): boolean {
  return (
    mode === "off" ||
    mode === "admin" ||
    (mode === "other" && account?.capabilities?.iq_access === true)
  );
}

function accountFrom(value: unknown): Account | null {
  if (typeof value !== "object" || value === null || !("account" in value)) return null;
  const account = value.account;
  if (typeof account !== "object" || account === null) return null;
  if (
    !("id" in account) ||
    typeof account.id !== "number" ||
    !Number.isSafeInteger(account.id) ||
    account.id < 1 ||
    !("display_name" in account) ||
    typeof account.display_name !== "string" ||
    !("profile_type" in account) ||
    (account.profile_type !== "reader" &&
      account.profile_type !== "analyst" &&
      account.profile_type !== "admin")
  )
    return null;
  const capabilities =
    Object.hasOwn(account, "capabilities") && "capabilities" in account
      ? account.capabilities
      : undefined;
  const iqAccess =
    typeof capabilities === "object" &&
    capabilities !== null &&
    Object.hasOwn(capabilities, "iq_access") &&
    "iq_access" in capabilities
      ? capabilities.iq_access
      : undefined;
  return {
    id: account.id,
    display_name: account.display_name,
    profile_type: account.profile_type,
    ...(Object.hasOwn(account, "local") && "local" in account && account.local === true
      ? { local: true }
      : {}),
    ...(typeof iqAccess === "boolean" ? { capabilities: { iq_access: iqAccess } } : {}),
  };
}

export function profileName(profile: ProfileType) {
  if (profile === "reader") return "Reader";
  if (profile === "analyst") return "Analyst";
  return "Admin";
}

export async function readAccountState(signal?: AbortSignal): Promise<AccountReadResult> {
  const response = await fetch("/auth/me", { cache: "no-store", signal });
  if (response.status === 401 || response.status === 403) return { kind: "unauthenticated" };
  if (!response.ok) return { kind: "unavailable" };
  try {
    const account = accountFrom(await response.json());
    return account ? { kind: "authenticated", account } : { kind: "unauthenticated" };
  } catch {
    return { kind: "unavailable" };
  }
}

export async function readAccount(signal?: AbortSignal): Promise<Account | null> {
  const result = await readAccountState(signal);
  return result.kind === "authenticated" ? result.account : null;
}
