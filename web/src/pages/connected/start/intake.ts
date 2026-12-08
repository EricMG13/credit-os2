import { displayDocuments } from "./documentFamilies";
import {
  getLatestIssuerRun,
  getPriorInputs,
  PATHWAYS,
  pathwayModules,
  issuerSlug,
  RequestError,
  drawnModules,
  FORECAST_CODE,
  type Answers,
  type BicsList,
  type Context,
  type DocumentRecord,
  type LoanId,
  type PathwayProfile,
  type PriorInputs,
  type ReadinessItem,
  type Reading,
  type Summary,
} from "../api";
import type { LoanRow, SectorPair } from "./sector";
import type { ComparisonView } from "./referencePortfolio";
import type { StandingView } from "./standingPortfoliosModel";
import type { PublicFilingsView } from "./publicFilingsModel";
import type { NewsPackView } from "./newsPackModel";
import { readAssumptions, type AssumptionsForm, type PinKey } from "./assumptions";
import { CONTEXT_ROW_KINDS, type Row, type RowKind } from "./rows";
import {
  readModuleOptions,
  readValuation,
  type ModuleOptionsForm,
  type ValuationForm,
} from "./valuation";
import { decided, groupLimits, needsCheck, type LimitGroup } from "./limits";
import {
  ATTACHMENTS,
  documentDescription,
  LEGAL_CHOICES,
  nameKey,
  PURPOSE_STEP,
  storedName,
} from "./plain";
import {
  CUSTOM,
  OFFERED,
  PHASES,
  complete,
  customEffort,
  estimate as customEstimate,
} from "./customSelection";
import { asSentence, errorText, isUnreachable } from "../useResource";
import type { FieldKey, FieldProblem } from "./fields";

export const FORM_STEPS = {
  documents: { title: "Documents", next: "Continue to purpose", previous: null },
  purpose: { title: PURPOSE_STEP, next: "Continue to context", previous: "documents" },
  context: { title: "More context", next: "Review run", previous: "purpose" },
} as const;

export type FormStep = keyof typeof FORM_STEPS;

export const STEPPER_STEPS = [
  { key: "documents", title: "Documents", note: "Add files" },
  { key: "purpose", title: PURPOSE_STEP, note: "Choose one" },
  { key: "context", title: "More context", note: "Optional" },
  { key: "start", title: "Review and start", note: "Paid run" },
] as const;

export const STEP_TOTAL = STEPPER_STEPS.length;

export const FORM_STEP_KEYS = Object.keys(FORM_STEPS) as FormStep[];

/** Where the analyst is: one of the three form steps, or the review sheet after them. */
export type Place = FormStep | "review";

const PLACES: readonly Place[] = [...FORM_STEP_KEYS, "review"];

export const STEP_GUIDANCE: Record<FormStep, string> = {
  documents:
    "Add annual and interim reports, the credit agreement and any other material the analysis should read.",
  purpose:
    "The purpose determines which modules run and sets the maximum spend (USD cap) for the entire run.",
  context: "Optional. You can continue if the documents provide all the context.",
};

/** The purpose guidance for an account that may not see costs: no spend or cap is named. */
export const PURPOSE_GUIDANCE_NO_COSTS = "The purpose determines which modules run.";

export const EARNINGS_CONTEXT_GUIDANCE =
  "Current period and Prior period are required for Earnings Update. Everything else here is optional: you can continue if the documents provide all the context.";

export const FILE_SIZE_LIMIT = 50 * 1024 * 1024;

export const SOURCE_TYPES = /\.(?:pdf|htm|html|docx|pptx|txt|md|xlsx|csv|json|jsonl)$/i;

export const SOURCE_TYPE_HINT = "PDF, HTML, DOCX, PPTX, TXT, Markdown, XLSX, CSV, JSON and JSONL";

export const SYNTHETIC_LIMITS =
  "A no-cost test can complete a first Full credit assessment with northbridge-filing.txt, optionally with northbridge-portfolio.xlsx and northbridge-credit-agreement.txt. The Custom selection walkthroughs cover four documented first runs, each with its own issuer, as-of date and files. Only the listed files are accepted for each walkthrough.";

/** The refusal of a `?from=` ID the service holds no run for; the Documents step draws it at its top. */
export const FROM_REFUSAL = "No earlier run was found with that ID. The form is empty.";

export type EditedSections = {
  valuation?: boolean;
  module_options?: boolean;
  assumptions?: boolean;
};

export type Review = {
  id: string;
  answers: Answers;
  summary: Summary;
  cap: string;
  attachmentNames: Partial<Record<Attachment, string>>;
  edited?: EditedSections;
};

export type Draft = {
  id: string;
  uploaded: Map<File, string>;
  copied: boolean;
  /** The stored names of the documents fetched from the SEC into this draft. */
  fetched: Set<string>;
};

export type Reviewed = {
  pathway: string;
  issuerId: string;
  items: ReadinessItem[];
  accepted: Set<string>;
};

export function capForPathway(caps: Record<string, string>, pathway: string) {
  const cap = caps[pathway];
  if (!cap) throw new Error("The cap for this pathway is unavailable. Reload the form.");
  return cap;
}

/**
 * The summary's cap must be the one shown. A custom run's cap is the launcher's own, computed for
 * the chosen modules, so it is never the table's: it must be a whole number of USD within the
 * table's ceiling (`shownCap`) and equal to the cap of the estimate the summary carries.
 */
export function requireSummaryCap(summary: Summary, shownCap: string, custom = false) {
  if (custom) {
    const issued = Number(summary.cap);
    if (
      !/^[1-9]\d{0,5}$/.test(summary.cap ?? "") ||
      issued > Number(shownCap) ||
      summary.estimate?.cap !== summary.cap
    )
      throw new Error(
        "The summary's cap is not one this page can show. Review the run again before submitting.",
      );
    return;
  }
  if (summary.cap !== shownCap)
    throw new Error("The pathway cap changed while preparing this summary. Review the run again.");
}

/** The cap a review is submitted with: a preset's table cap, a custom run's issued cap. */
export const reviewedCap = (summary: Summary, shownCap: string, custom: boolean) =>
  custom ? (summary.cap ?? "") : shownCap;

/**
 * Whether the reviewed cap still stands for the pathway now chosen: a preset's is the table's
 * figure; a custom run's is the one its summary issued, which the table's ceiling bounds.
 */
export function reviewCapStands(
  review: Pick<Review, "answers" | "cap" | "summary">,
  caps: Record<string, string>,
  pathway: string,
) {
  if (review.answers.context.run.pathway !== pathway || review.summary.cap !== review.cap)
    return false;
  if (pathway !== CUSTOM) return review.cap === caps[pathway];
  try {
    requireSummaryCap(review.summary, caps[pathway] ?? "0", true);
    return true;
  } catch {
    return false;
  }
}

/** The page's own estimate of a custom run from the chosen modules; null without the table's cap. */
export function pageEstimate(
  chosen: readonly string[],
  effort: string,
  caps: Record<string, string>,
) {
  const ceiling = Number(caps[CUSTOM]);
  return Number.isFinite(ceiling) && ceiling > 0
    ? customEstimate(complete(chosen), {
        compared: false,
        effort: customEffort(effort),
        ceiling,
      })
    : null;
}

/** The row editors of the Context step: each carries a `data-field` a refusal can name. */
export const isFieldRow = (kind: RowKind): kind is (typeof CONTEXT_ROW_KINDS)[number] =>
  (CONTEXT_ROW_KINDS as readonly RowKind[]).includes(kind);

export type Forms = {
  valuation?: ValuationForm;
  module_options?: ModuleOptionsForm;
  assumptions?: AssumptionsForm;
};

type LatestIssuerInputs = { run: string; prior: PriorInputs };

/** The ID the review settled for a typed name, and the issuer that holds the name's usual ID. */
export type SettledSlug = { name: string; id: string; holder?: string };

/**
 * The name an ID is filed under (the latest run's), or undefined when no run holds it or the
 * lookup failed: the service refuses an ID filed under another issuer at the summary and at Submit,
 * so a failed lookup cannot merge two issuers.
 */
export async function holderOf(issuerId: string): Promise<string | undefined> {
  try {
    const latest: { latest_run: string; issuer_name?: string } = await getLatestIssuerRun(issuerId);
    return latest.latest_run ? (latest.issuer_name ?? "") : undefined;
  } catch {
    return undefined;
  }
}

export async function latestIssuerInputs(issuer: string): Promise<LatestIssuerInputs | null> {
  const latest = await getLatestIssuerRun(issuer);
  if (!latest.latest_run) return null;
  return { run: latest.latest_run, prior: await getPriorInputs(latest.latest_run) };
}

export type Attachment = keyof typeof ATTACHMENTS | "agreement";

export type DocumentRow = {
  name: string;
  stored?: string;
  file?: File;
  pendingCopy?: boolean;
  copied?: boolean;
  /** The upload with this earlier file's bytes: the carry did not copy the earlier file. */
  sameAs?: string;
};

/**
 * The last summary the form received, kept after the analyst leaves the review so every step can
 * draw what the service said then. It is drawn only for the same pathway and Issuer ID, and is
 * presentation only: nothing sent depends on it.
 */
export type LastReview = {
  pathway: string;
  issuerId: string;
  modules: readonly string[];
  items: readonly ReadinessItem[];
};

/** The last review's limit groups for the pathway and Issuer ID now shown; undefined when none. */
export function missingAtLastReview(
  last: LastReview | undefined,
  pathway: string,
  issuerId: string,
): LimitGroup[] | undefined {
  if (!last || last.pathway !== pathway || last.issuerId !== issuerId) return undefined;
  return groupLimits(last.items).groups;
}

export type RvMatchView = {
  matchState: "unique" | "stale" | "ambiguous" | "unmatched" | "unavailable";
  /** The RV Book's own sector pair for the match (BICS columns, else its taxonomy), as written. */
  rvPair?: SectorPair;
  /** `rvPair` as the BICS list spells it; undefined when the list does not hold it. */
  suggested?: SectorPair;
  overridden: boolean;
  loans: LoanRow[];
};

export type IntakeView = {
  step: FormStep;
  /**
   * What the last review of this pathway and Issuer ID said would limit the run, as decision
   * groups (`groupLimits`); undefined before any such review. Drawn on Documents as what is
   * missing for the modules.
   */
  missing?: readonly LimitGroup[];
  /** Files refused when chosen (type, size, a name already chosen), said at the drop zone. */
  selectionProblem: string;
  /** The last review's modules and items for this pathway and Issuer ID; undefined when none. */
  checked?: Pick<LastReview, "modules" | "items">;
  busy?: "review" | "submit" | "documents" | "copy";
  canRead: boolean;
  copy?: { run: string; prior: PriorInputs };
  priorNote: string;
  issuerNotice: string;
  changeNotice: string;
  repeatedContent: ReadonlyMap<File, string>;
  copilotModels?: Record<string, string[]>;
  identity: Context["identity"];
  issuerId: string;
  submittedBy: string;
  signedIn?: boolean;
  run: Context["run"];
  documentRows: DocumentRow[];
  inspected: Map<string, string>;
  ignored: Map<string, string>;
  shownDocs: DocumentRecord[];
  sectorRv?: Reading["sector_rv"];
  /** Sources the service read no text from; a row for one is not shown as inspected. */
  unread?: readonly string[];
  read: boolean;
  inspections: number;
  attachments: Partial<Record<Attachment, string>>;
  fileChoices: Record<string, string>;
  legal: string;
  earnings: boolean;
  level: string;
  analystNote: string;
  newest: string;
  forms: Forms;
  rawModuleOptions: unknown;
  carriedAssumptionPins: readonly PinKey[];
  valuation: ValuationForm;
  moduleOptions: ModuleOptionsForm;
  assumptions: AssumptionsForm;
  changeAssumptions: (next: AssumptionsForm) => void;
  changeValuation: (next: ValuationForm) => void;
  changeModuleOptions: (next: ModuleOptionsForm) => void;
  modules: string[];
  requested: string[];
  turns: string;
  model: string;
  effort: string;
  caps: Record<string, string>;
  /** False for an account that may not see costs: the page draws and sends no cap. */
  showCosts?: boolean;
  /** Typical run time and depth of each pathway; the card says which when it has them. */
  profiles?: Record<string, PathwayProfile>;
  synthetic: boolean;
  rvMatch?: RvMatchView;
  addFiles: (selected: Iterable<File> | null) => void;
  /** The optional comparison portfolio: not a document of the run, and not in the answers. */
  comparison: ComparisonView;
  /** The standing reference portfolios: kept by the service, never part of a run's requests. */
  standing: StandingView;
  /** SEC filings fetched into the draft as documents, before Submit. */
  publicFilings: PublicFilingsView;
  /** Pre-submit News Pack state and callbacks when the run includes Issuer news. */
  newsPack?: NewsPackView;
  inspectDocuments: () => void;
  discardDocument: (name: string, file?: File) => void;
  changeIdentity: (
    key: keyof Context["identity"],
    value: Context["identity"][keyof Context["identity"]],
  ) => void;
  /** Level 1 and 2 of the BICS list, as the service serves them. */
  bics: BicsList;
  changeSector: (pair: SectorPair) => void;
  /** The loans ticked in the checklist, in the order the RV Book lists them. */
  changeLoanIds: (ids: LoanId[]) => void;
  changeRun: (key: keyof Context["run"], value: string) => void;
  changeIssuerId: (value: string) => void;
  changeSubmittedBy: (value: string) => void;
  carryLatest: () => void;
  resetIssuer: () => void;
  changePathway: (value: string) => void;
  changePurpose: (value: string) => void;
  changeLevel: (value: string) => void;
  changeAnalystNote: (value: string) => void;
  changeNewestOverride: (value: string) => void;
  changeLegal: (value: string) => void;
  changeAttachment: (key: Attachment, value: string) => void;
  rowsOf: (kind: RowKind) => Row[];
  changeRows: (kind: RowKind, rows: Row[]) => void;
  problem?: FieldProblem;
  /** On the review sheet: why the Issuer ID is not the usual one for the name; "" when it is. */
  idNote: string;
  useIssuerId: (id: string) => void;
  focusProblem: () => void;
  /** The controls the browser found invalid when the step was sent, in order, with their words. */
  markInvalid: (marks: readonly (readonly [FieldKey, string])[]) => void;
  changeModel: (value: string) => void;
  changeEffort: (value: string) => void;
  changeTurns: (value: string) => void;
  toggleModule: (code: string, checked: boolean) => void;
  /** A custom selection's chosen modules, set whole (a preset); the rules complete them. */
  chooseModules: (modules: string[]) => void;
};

export function intakeDocuments(
  reading: Reading | undefined,
  files: File[],
  uploaded: Map<File, string>,
  copy: { prior: PriorInputs } | undefined,
  ignoredCopies: string[],
  copied: boolean,
  sameContent: Record<string, string> = {},
  /** Files the draft holds because they were fetched from the SEC: listed whatever the reading. */
  fetched: readonly string[] = [],
) {
  const shownDocs = displayDocuments(reading);
  const inspected = new Map(shownDocs.map((doc) => [storedName(doc), documentDescription(doc)]));
  const ignored = new Map(
    (reading?.ignored ?? []).map((item) =>
      typeof item === "string"
        ? [
            item,
            SOURCE_TYPES.test(item)
              ? "Not read; reason not recorded."
              : "Not a document type the run reads.",
          ]
        : [item.source, item.reason],
    ),
  );
  const localNames = new Set(uploaded.values());
  // The carry keeps an upload whose folded name matches an earlier file, so that file is not the
  // draft's. Before the carry a selected file counts too: it is uploaded before the carry runs.
  const localKeys = new Set(
    [...uploaded.values(), ...(copied ? [] : files.map(storedForm))].map(nameKey),
  );
  const documentRows: DocumentRow[] = [
    ...files.map((file) => ({ name: fileName(file), stored: uploaded.get(file), file })),
    ...[...new Set([...inspected.keys(), ...ignored.keys(), ...fetched])]
      .filter((name) => !localNames.has(name))
      .map((name) => ({ name, stored: name, file: undefined })),
    // A file the reading already names is drawn from the reading; every other earlier file is the
    // draft's (or will be), whatever the reading or the copy state (a refused reading lists only
    // the refused file; a carry that ran without being marked lists all).
    ...(!copy?.prior.error
      ? (copy?.prior.files ?? [])
          .filter(
            ({ name }) =>
              !ignoredCopies.includes(name) &&
              !localKeys.has(nameKey(name)) &&
              !inspected.has(name) &&
              !ignored.has(name),
          )
          .map(({ name }) =>
            name in sameContent
              ? { name, copied, sameAs: sameContent[name] }
              : { name, pendingCopy: !copied, copied },
          )
      : []),
  ];
  const fileChoices: Record<string, string> = Object.fromEntries([
    ["", "None"] as const,
    ...Array.from(inspected.keys(), (name) => [name, name] as const),
  ]);
  return { shownDocs, inspected, ignored, documentRows, fileChoices };
}

export const PREFLIGHT_GUIDANCE =
  "You can prepare and review this run. Paid Submit needs a verified model and effort. Ask the person running Credit OS to start the service with --copilot-preflight. Refreshing or leaving Start a run discards your browser draft.";

export type ReadinessRow = { label: string; met: boolean; detail?: string };

export function readinessRows(
  shownDocs: DocumentRecord[],
  purposeChosen: boolean,
  review: Review | undefined,
  accepted: Set<string>,
  approved: boolean,
): ReadinessRow[] {
  const groups = review ? groupLimits(review.summary.items).groups : [];
  const decidedCount = groups.filter((group) => decided(group, accepted)).length;
  return [
    { label: "Documents inspected", met: shownDocs.length > 0 },
    { label: "Purpose chosen", met: purposeChosen },
    {
      label: "Decisions made",
      met: review !== undefined && decidedCount === groups.length,
      ...(review
        ? {
            detail: groups.length
              ? `${String(decidedCount)} of ${String(groups.length)}`
              : "None needed",
          }
        : {}),
    },
    { label: "Summary approved", met: review !== undefined && approved },
  ];
}

/** What the analyst reads or hears for a control, to tell whether it is still the same one. */
export function accessibleText(node: HTMLElement) {
  return node.getAttribute("aria-label") ?? node.textContent.trim();
}

export function shownCapText(cap: number | null) {
  return cap === null || !Number.isFinite(cap) ? null : `USD ${cap.toFixed(2)}`;
}

export function intakeRunDetails({
  context,
  customSlug,
  settledSlug,
  caps,
  files,
  copy,
  review,
  accepted,
  newestOverride,
  reading,
  fetched = [],
  ignoredCopies,
  chosen,
  effort,
}: {
  context: Context;
  customSlug?: string;
  settledSlug?: SettledSlug;
  caps: Record<string, string>;
  files: File[];
  copy?: { prior: PriorInputs };
  review?: Review;
  accepted: Set<string>;
  newestOverride?: string;
  reading?: Reading;
  /** The files fetched from the SEC into the draft. */
  fetched?: readonly { name: string }[];
  ignoredCopies: readonly string[];
  /** The modules the analyst chose and the effort: what a custom run is estimated from. */
  chosen: readonly string[];
  effort: string;
}) {
  const { run, identity } = context;
  const selectedCap = caps[run.pathway];
  const custom = run.pathway === CUSTOM;
  return {
    run,
    identity,
    issuerId:
      customSlug ??
      (settledSlug?.name === identity.issuer_name.trim() ? settledSlug.id : undefined) ??
      issuerSlug(identity.issuer_name),
    // A custom run runs the chosen modules and what the rules add, never the preset's two.
    requested: custom ? [...complete(chosen).modules] : pathwayModules(run.pathway),
    // A custom run's cap is the summary's once there is one, else the page's estimate.
    cap: custom
      ? review
        ? review.summary.cap === undefined
          ? null
          : Number(review.summary.cap)
        : (pageEstimate(chosen, effort, caps)?.cap ?? null)
      : selectedCap
        ? Number(selectedCap)
        : null,
    earnings: run.pathway === "earnings_update",
    canRead:
      files.length > 0 ||
      // A filing fetched from the SEC is a document of the draft, whatever the reading says.
      fetched.length > 0 ||
      (copy?.prior.files.some(({ name }) => !ignoredCopies.includes(name)) === true &&
        !copy.prior.error),
    checksComplete: review?.summary.items.every(
      (item) => !needsCheck(item) || accepted.has(item.id),
    ),
    newest: newestOverride ?? newestPeriod(reading),
  };
}

/** The place a history entry of this form stands for; `undefined` for any other entry. */
export function placeOf(state: unknown): Place | undefined {
  if (typeof state !== "object" || state === null || !("startRun" in state)) return undefined;
  return PLACES.find((place) => place === state.startRun);
}

export function documentsRead(inspected: number, ignored: number, unread = 0) {
  const read = inspected - unread;
  const noun = read === 1 ? "document" : "documents";
  const gap = unread > 0 ? `${String(unread)} could not be read, ` : "";
  return `${String(read)} ${noun} inspected, ${gap}${String(ignored)} ignored.`;
}

/** One file's bytes, read on their own so no two reads overlap. */
async function documentBytes(file: File) {
  const bytes = await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (reader.result !== null && typeof reader.result !== "string") resolve(reader.result);
      else reject(new Error(`${fileName(file)} could not be compared with the other documents.`));
    };
    reader.onerror = () => {
      reject(new Error(`${fileName(file)} could not be compared with the other documents.`));
    };
    reader.readAsArrayBuffer(file);
  });
  return new Uint8Array(bytes);
}

function sameBytes(left: Uint8Array, right: Uint8Array) {
  return left.length === right.length && left.every((byte, index) => byte === right[index]);
}

/**
 * Compare equal-size candidates one pair at a time (two files in memory at once, no Web Crypto,
 * which a page served over plain http does not have), stopping when a newer selection replaces them.
 */
export async function repeatedDocuments(files: readonly File[], current: () => boolean) {
  const counts = new Map<number, number>();
  for (const file of files) counts.set(file.size, (counts.get(file.size) ?? 0) + 1);
  const repeated = new Map<File, string>();
  const kept: File[] = [];
  for (const file of files) {
    if (!current()) return repeated;
    if ((counts.get(file.size) ?? 0) < 2) continue;
    let content: Uint8Array | undefined;
    for (const earlier of kept) {
      if (earlier.size !== file.size) continue;
      content ??= await documentBytes(file);
      if (!current()) return repeated;
      if (sameBytes(content, await documentBytes(earlier))) {
        repeated.set(
          file,
          `Same content as ${fileName(earlier)}. Remove one copy before inspection.`,
        );
        break;
      }
    }
    if (!repeated.has(file)) kept.push(file);
  }
  return repeated;
}

/**
 * The name the service stores an upload under, per path part: a mirror of `filing.safe_name`
 * (the source of truth: control characters and `\ / : * ? " < > |` become a space, runs of white
 * space collapse, trailing dots and spaces go). The 80-character limit is not mirrored.
 */
export function storedForm(file: File) {
  return fileName(file)
    .split(/[/\\]/u)
    .map((part) =>
      part
        .replace(/[\p{Cc}:*?"<>|]/gu, " ")
        .split(/\s+/u)
        .filter(Boolean)
        .join(" ")
        .replace(/[. ]+$/u, ""),
    )
    .join("/");
}

export function fileName(file: File) {
  return (file.webkitRelativePath || "").split("/").slice(1).join("/") || file.name;
}

export function isRecord(item: unknown): item is Row {
  return item !== null && typeof item === "object" && !Array.isArray(item);
}

export function issuerFieldsEdited(
  identity: Context["identity"],
  customSlug: string | undefined,
  prior: PriorInputs | undefined,
  initial: Context["identity"],
) {
  return (
    (customSlug !== undefined && customSlug !== (prior?.issuer_id ?? initial.issuer_id)) ||
    identity.issue_classification !==
      (prior?.context?.identity.issue_classification ?? initial.issue_classification) ||
    identity.issuer_name !== (prior?.issuer_name ?? initial.issuer_name)
  );
}

export function reviewIssuerNote(review: Review | undefined, settledSlug: SettledSlug | undefined) {
  return review &&
    settledSlug?.holder &&
    review.answers.context.identity.issuer_id === settledSlug.id
    ? `Issuer ID ${settledSlug.id} was used for this run because ${issuerSlug(settledSlug.name)} is filed under the name "${settledSlug.holder}". If that is this issuer under another name, type that name.`
    : "";
}

export function contextFormValues(forms: Forms, context: Context) {
  return {
    valuation: forms.valuation ?? readValuation(context.valuation),
    moduleOptions: forms.module_options ?? readModuleOptions(context.module_options),
    assumptions: forms.assumptions ?? readAssumptions(context.assumptions),
  };
}

/** The refusal of a draft the service lost: the files fetched from the SEC went with it. */
export const REFETCH = " Add the SEC filings again.";

/** Said when the analyst starts over (carry, or another issuer) from a draft with fetched filings. */
export const FILINGS_LEFT = `The SEC filings fetched for the previous draft were dropped.${REFETCH}`;

/** A draft refusal's words, and when it took fetched files with it, that they must be added again. */
export function lostDraftText(failure: unknown, heldFetched: boolean) {
  const lost =
    heldFetched &&
    failure instanceof RequestError &&
    failure.status === 404 &&
    failure.message === "unknown submission";
  return `${draftErrorText(failure)}${lost ? REFETCH : ""}`;
}

function draftErrorText(failure: unknown) {
  if (
    failure instanceof RequestError &&
    failure.status === 404 &&
    failure.message === "unknown submission"
  )
    return "This draft is unavailable and may have expired. Your answers and selected documents are still here. Continue the form or review the run again to create a new draft and re-upload the documents.";
  return errorText(failure);
}

/**
 * What the analyst reads when the Submit request got no answer. The service starts one run for a
 * submission and returns that run when the same submission arrives again (`scheduler.submit`), so a
 * repeat is safe; the page cannot know whether the first one arrived, and says so.
 */
export function lostSubmitText(failure: unknown) {
  const lead = isUnreachable(failure)
    ? "The page lost contact with the service, so it cannot tell whether the run started."
    : `${asSentence(errorText(failure))} The run may or may not have started.`;
  return `${lead} Submitting again is safe. The service starts one run for this approval and returns that run if it already exists.`;
}

/**
 * A sign-in (401) or permission (403) refusal of Submit is made before the service reads the
 * request, so that attempt started nothing. It says nothing about an earlier attempt whose reply
 * was lost: after one, the outcome stays unknown.
 */
export function refusedUnread(failure: unknown, earlierUnknown: boolean): failure is RequestError {
  return !earlierUnknown && failure instanceof RequestError && [401, 403].includes(failure.status);
}

function newestPeriod(reading?: Reading) {
  return (
    (reading?.documents ?? [])
      .flatMap(({ period_end }) => (period_end ? [period_end] : []))
      .sort()
      .at(-1) ?? ""
  );
}

export function startingContext(
  template: Context,
  prior?: PriorInputs,
  initialIssuer?: string,
): Context {
  const source = prior?.context ?? template;
  const safeSource = { ...source };
  delete safeSource.copilot_models;
  // The run's currency is the one CP-1's statements print, so a value the template or an earlier
  // run holds is neither shown nor sent (docs/rulings/2026-11-16-reporting-currency-from-sources.md).
  const heldRun = { ...safeSource.run };
  delete heldRun.reporting_currency;
  const pathway = Object.hasOwn(PATHWAYS, safeSource.run.pathway)
    ? safeSource.run.pathway
    : "credit_snapshot";
  const draftName = !prior && initialIssuer ? initialIssuer.trim() : "";
  return {
    ...safeSource,
    run: {
      ...heldRun,
      // The case date is the analyst's to enter: every entry path opens without one.
      as_of: "",
      pathway,
      ...(pathway === "earnings_update"
        ? { run_type: "earnings" }
        : safeSource.run.run_type === "earnings"
          ? { run_type: "research" }
          : {}),
    },
    identity: {
      ...safeSource.identity,
      issuer_name: prior?.issuer_name ?? (draftName || safeSource.identity.issuer_name),
      issuer_id: prior?.issuer_id ?? safeSource.identity.issuer_id,
    },
  };
}

/** The Legal documents choice an earlier run recorded, when the page still offers it. */
export function carriedLegal(prior?: PriorInputs) {
  const recorded = prior?.context?.attachments?.legal_documents ?? "none";
  return Object.hasOwn(LEGAL_CHOICES, recorded) ? recorded : "none";
}

/**
 * The page's own line when it starts from an earlier run. The run recorded an agreement choice and
 * a yes for each other file box it used, but not which file filled them: that is said, not guessed.
 */
export function carriedIntro(prior: PriorInputs) {
  const intro =
    "Using an earlier run as a starting point. Review the answers, enter the new dates, and inspect any documents available to reuse.";
  const recorded = prior.context?.attachments;
  const roles = [
    ...(carriedLegal(prior) === "none" ? [] : ["agreement"]),
    ...Object.entries(ATTACHMENTS)
      .filter(([key]) => recorded?.[key as keyof typeof ATTACHMENTS] === true)
      .map(([, title]) => title.charAt(0).toLowerCase() + title.slice(1)),
  ].map((role) => `the ${role}`);
  if (!roles.length || prior.error || !prior.files.length) return intro;
  const list = new Intl.ListFormat("en", { type: "conjunction" }).format(roles);
  return `${intro} The earlier run didn’t record the files chosen for ${list}. Choose them again in More context.`;
}

export function carriedModules(prior?: PriorInputs): string[] {
  // A custom run's modules are its own choice: parent modules in page order with scoped phases
  // immediately after their parent. Drop a phase whose parent is absent from an older record.
  if (prior?.context?.run.pathway === CUSTOM) {
    const selected = new Set(prior.modules);
    return OFFERED.flatMap(({ id }) => {
      if (!selected.has(id)) return [];
      return [
        id,
        ...(PHASES[id] ?? [])
          .filter(({ id: phase }) => selected.has(phase))
          .map(({ id: phase }) => phase),
      ];
    });
  }
  const available = pathwayModules(prior?.context?.run.pathway ?? "");
  const chosen = prior?.modules ?? [];
  if (!drawnModules(chosen).length || !chosen.every((code) => available.includes(code))) return [];
  // Runs recorded before the page listed the forecast kept none; the page offers no way to drop it.
  return chosen.length && available.includes(FORECAST_CODE) && !chosen.includes(FORECAST_CODE)
    ? available.filter((code) => chosen.includes(code) || code === FORECAST_CODE)
    : chosen;
}

/** How many question rows were sent before the note, which goes last (none when no note). */
export function noteIndex(details: Record<string, unknown>, note: string) {
  const sent = details.research_questions;
  return note.trim() && Array.isArray(sent) ? sent.length - 1 : Infinity;
}
