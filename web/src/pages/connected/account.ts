type ProfileType = "reader" | "analyst" | "admin";
export type Account = {
  id: number;
  display_name: string;
  profile_type: ProfileType;
  local?: boolean;
};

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
  return {
    id: account.id,
    display_name: account.display_name,
    profile_type: account.profile_type,
    ...(Object.hasOwn(account, "local") && "local" in account && account.local === true
      ? { local: true }
      : {}),
  };
}

export function profileName(profile: ProfileType) {
  if (profile === "reader") return "Reader";
  if (profile === "analyst") return "Analyst";
  return "Admin";
}

export async function readAccount(signal?: AbortSignal): Promise<Account | null> {
  const response = await fetch("/auth/me", { cache: "no-store", signal });
  if (!response.ok) return null;
  return accountFrom(await response.json());
}
