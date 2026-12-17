// The run pages' slice: the types delivery (3B) and the service (5C) write to, and the reader
// that validates a whole slice by hand. The first failure wins and names its path.
import type { SliceResult } from "../route-table";
import { type ActivityRecord, activity } from "./slice-activity";
import { Invalid, fail, idOrNull, list, obj } from "./slice-read";
import { type StartDraft, draft } from "./slice-start";

export type { Readiness, Row, StartDraft } from "./slice-start";
export type RunSlice = { drafts: StartDraft[]; runs: ActivityRecord[]; current: string | null };

const AMOUNT = String.raw`(?:\b(?:USD|EUR|GBP|CAD|AUD|JPY)\s*|\p{Sc}\s*)\d+(?:,\d{3})*(?:\.\d+)?(?!\w|[.,]\d)`;
const RUN_PRICING = [
  /^(?:cap|budget|spend|costs?|cost estimate|prices?)[.:]?$/iu,
  /\b(?:spending cap|own cap|budget limit|spend(?:s|ing)? (?:money|nothing|stops|up to)|(?:nothing|anything) (?:has been|was|is) spent)\b/iu,
  /\b(?:(?:run|provider|model)(?: call)?(?:'s)? (?:costs?|pric(?:es?|ing))|(?:costs?|pric(?:es?|ing)) per (?:call|(?:million )?tokens?)|paid (?:run|model calls?))\b/iu,
  new RegExp(
    String.raw`^(?:(?:estimated )?(?:cost|price): )?${AMOUNT}(?: of ${AMOUNT})?[.!?]?$`,
    "iu",
  ),
  new RegExp(
    String.raw`\b(?:capped at|(?:this run|the run|it) (?:spent|costs?|used)|provider (?:charged|billed)|holds? up to) ${AMOUNT}|${AMOUNT} (?:spent|cap|per (?:call|(?:million )?tokens?))\b`,
    "iu",
  ),
];
const PRICE_SUFFIX = new RegExp(
  String.raw`, (?:cap ${AMOUNT}|${AMOUNT} spent)(?=[.!?](?:\s|$)|\s*$)`,
  "giu",
);
const PRICE_CLAUSE =
  / when the run reached its cap| at the cap| and nothing was spent|, not in the spend| or change what it spends; the cap still applies/gu;
/** Hide pricing in legacy saved prose while retaining module timings and reporting currencies. */
export function withoutRunPricing(text: string) {
  return text
    .replace(PRICE_SUFFIX, "")
    .replace(PRICE_CLAUSE, "")
    .split(/(?<=[.!?])\s+/u)
    .filter((sentence) => !RUN_PRICING.some((pattern) => pattern.test(sentence)))
    .join(" ");
}

function unique(ids: string[], path: string, what: string): Set<string> {
  const seen = new Set<string>();
  ids.forEach((id, i) => {
    if (seen.has(id)) fail(`${path}[${String(i)}].id`, `an id no other ${what} uses`);
    seen.add(id);
  });
  return seen;
}

function slice(source: unknown): RunSlice {
  const root = obj(source, "run");
  const drafts = list(root, "drafts", "run", draft);
  const ids = unique(
    drafts.map((d) => d.id),
    "run.drafts",
    "draft",
  );
  if (drafts[0] !== undefined && drafts[0].step !== "documents")
    fail("run.drafts[0].step", '"documents" (a new run starts from the first draft)');
  const byId = new Map(drafts.map((d) => [d.id, d]));
  drafts.forEach((d, i) => {
    const names = (key: string, id: string | null, nullable: boolean) => {
      if (id === null ? !nullable : !ids.has(id)) {
        const expected = "the id of a draft in this slice";
        fail(`run.drafts[${String(i)}].${key}`, nullable ? `null or ${expected}` : expected);
      }
    };
    names("previous", d.previous, true);
    names("next", d.next, true);
    if (d.step === "start") {
      names("confirm.started", d.confirm.started, false);
      if (byId.get(d.confirm.started)?.step !== "started")
        fail(`run.drafts[${String(i)}].confirm.started`, "the id of a started draft in this slice");
    }
  });
  const runs = list(root, "runs", "run", activity);
  const runIds = unique(
    runs.map((r) => r.id),
    "run.runs",
    "run",
  );
  const runKinds = new Set(runs.filter((r) => r.kind === "run").map((r) => r.id));
  const current = idOrNull(root, "current", "run");
  if (current !== null && !runIds.has(current))
    fail("run.current", "null or the id of a run in this slice");
  drafts.forEach((d, i) => {
    if (d.step === "started" && !runKinds.has(d.activity))
      fail(`run.drafts[${String(i)}].activity`, "the id of a run in this slice");
  });
  return { drafts, runs, current };
}

export function readSlice(source: unknown): SliceResult<RunSlice> {
  if (source === undefined) return { kind: "absent" };
  try {
    return { kind: "ok", data: slice(source) };
  } catch (e) {
    if (e instanceof Invalid) return { kind: "invalid", reason: e.message };
    throw e;
  }
}
