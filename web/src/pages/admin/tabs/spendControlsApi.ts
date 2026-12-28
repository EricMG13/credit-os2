import { compare, parseBigDecimal } from "../../../snapshot/engines/bigDecimal";
import { postJson, request, RequestError } from "../../connected/api";

const DECIMAL = /^-?\d+(?:\.\d+)?$/u;

type Amounts = { settled: string; held: string; unknown: string };
type AnalystSpend = Amounts & { id: string; name: string };
export type PathwayCap = { pathway: string; cap: string; ceiling: string };
type UnknownHold = { id: string; reserved: string; observed: string };
export type SpendProjection = {
  totals: Amounts;
  iqRemaining: string | null;
  signalRemaining: string | null;
  services?: { cpos: Amounts; iq: Amounts; signal: Amounts };
  analysts?: AnalystSpend[];
  caps?: PathwayCap[];
  holds?: UnknownHold[];
};

function unreadable(): never {
  throw new RequestError("The spend projection could not be read.", 502);
}

function record(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return unreadable();
  return value as Record<string, unknown>;
}

function label(value: unknown): string {
  return typeof value === "string" && value.trim() ? value : unreadable();
}

function amount(value: unknown): string {
  return typeof value === "string" && DECIMAL.test(value) ? value : unreadable();
}

function amounts(row: Record<string, unknown>): Amounts {
  return {
    settled: amount(row.settled_usd),
    held: amount(row.held_usd),
    unknown: amount(row.unknown_exposure_usd),
  };
}

function optionalRows<T>(value: unknown, read: (row: Record<string, unknown>) => T) {
  if (value === undefined) return undefined;
  if (!Array.isArray(value)) return unreadable();
  return value.map((row: unknown) => read(record(row)));
}

export async function loadSpend(): Promise<SpendProjection> {
  const body = record(await request<unknown>("/admin/api/spend"));
  // The current host exposes only totals. Missing detail is distinct from zero activity.
  const services = body.by_service === undefined ? undefined : record(body.by_service);
  const iqRemaining = body.iq_budget_remaining_usd;
  const signalRemaining = body.signal_budget_remaining_usd;
  return {
    totals: amounts(body),
    iqRemaining: iqRemaining === null ? null : amount(iqRemaining),
    signalRemaining: signalRemaining === null ? null : amount(signalRemaining),
    services: services && {
      cpos: amounts(record(services.cpos)),
      iq: amounts(record(services.iq)),
      signal: amounts(record(services.signal)),
    },
    analysts: optionalRows(body.by_analyst, (row) => ({
      id: label(row.analyst_id),
      name: label(row.analyst_name),
      ...amounts(row),
    })),
    caps: optionalRows(body.pathway_caps, (row) => ({
      pathway: label(row.pathway),
      cap: amount(row.cap_usd),
      ceiling: amount(row.ruled_ceiling_usd),
    })),
    holds: optionalRows(body.unknown_iq_holds, (row) => ({
      id: label(row.hold_id),
      reserved: amount(row.reserved_usd),
      observed: amount(row.observed_usd),
    })),
  };
}

export function capEditError(capUsd: string, reason: string, current: PathwayCap): string {
  const parse = (value: string) =>
    value.length <= 64 && DECIMAL.test(value) ? parseBigDecimal(value) : null;
  const cap = parse(capUsd);
  const ceiling = parse(current.ceiling);
  if (!cap || !ceiling || compare(cap, parseBigDecimal(1)) < 0 || compare(cap, ceiling) > 0) {
    return "Enter an amount between USD 1 and the ruled ceiling.";
  }
  const prior = parse(current.cap);
  if (prior && compare(cap, prior) === 0) return "Enter a different cap.";
  if (!reason || reason.includes("\0")) return "Enter a reason for this change.";
  return "";
}

export async function saveCap(pathway: string, capUsd: string, reason: string) {
  const body = await request<unknown>(`/admin/api/caps/${encodeURIComponent(pathway)}`, {
    ...postJson({ cap_usd: capUsd, reason }),
    method: "PUT",
  });
  if (record(body).updated !== true) throw new RequestError("Cap update was not confirmed.", 502);
}
