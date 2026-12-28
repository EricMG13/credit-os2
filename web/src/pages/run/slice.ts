// The run pages' slice: the types delivery (3B) and the service (5C) write to, and the reader
// that validates a whole slice by hand. The first failure wins and names its path.
import type { SliceResult } from "../route-table";
import { PRICE_CORE_WORDS_SOURCE, PRICE_CURRENCY_SOURCE } from "./pricePattern";
import { type ActivityRecord, activity } from "./slice-activity";
import { Invalid, fail, idOrNull, list, obj } from "./slice-read";
import { type StartDraft, draft } from "./slice-start";

export type { Readiness, Row, StartDraft } from "./slice-start";
export type RunSlice = { drafts: StartDraft[]; runs: ActivityRecord[]; current: string | null };

const PROVIDER_MODIFIER =
  "(?:(?:call(?:['\\u2019]s)?|current|live|estimated|actual|total|final)\\s+)*";
const PROVIDER_PRICE = new RegExp(
  `\\b(?:provider|run|model)(?:['\\u2019]s)?\\s+${PROVIDER_MODIFIER}pric(?:es?|ing)\\b`,
  "iu",
);
const ISSUER_PRICE = new RegExp(
  `(?<!\\b(?:provider|run)(?:['\\u2019]s)?\\s+${PROVIDER_MODIFIER})\\b(?:bond|share|equity|loan|note|debt|market|issue|oil|gas|commodity|spot|sale)\\s+pric(?:es?|ing)\\b`,
  "giu",
);
const PRICE = new RegExp(
  `\\b(?:${PRICE_CORE_WORDS_SOURCE}|spent(?! waiting\\b)|pric(?:es?|ing))\\b|${PRICE_CURRENCY_SOURCE}`,
  "iu",
);
const PRICE_SUFFIX =
  /, (?:cap )?(?:[A-Z]{3}\s+|\p{Sc}\s*)\d(?:[\d,]*\d)?(?:\.\d+)?(?: spent)?(?=[,.;]?\s|\.?$)/gu;
const PRICE_CLAUSE =
  / when the run reached its cap| at the cap| and nothing was spent|, not in the spend| or change what it spends; the cap still applies/gu;
/** Hide pricing in legacy saved prose while retaining module timings. */
export function withoutRunPricing(text: string): string {
  return text
    .replace(PRICE_SUFFIX, "")
    .replace(PRICE_CLAUSE, "")
    .split(/(?<=[.!?])\s+/u)
    .filter(
      (sentence) =>
        !PROVIDER_PRICE.test(sentence) && !PRICE.test(sentence.replace(ISSUER_PRICE, "")),
    )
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
