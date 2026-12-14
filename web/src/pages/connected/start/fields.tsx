import {
  createContext,
  useContext,
  useEffect,
  useEffectEvent,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { flushSync } from "react-dom";
import { RequestError } from "../api";
import { readAccount } from "../account";
import { field, label } from "../layout";
import { refusalProblems } from "./plain";
import { ANALYST_NAME_RULE } from "./analystName";
import type { FormStep } from "./intake";

export type FieldKey =
  | "issuer_name"
  | "issuer_id"
  | "as_of"
  | "submitted_by"
  | "reference_portfolio"
  | "cutoff"
  | "current_period"
  | "prior_period"
  | "legal_documents"
  | "agreement"
  | "deal_terms"
  | "quotes"
  | "ratings"
  | "research_questions"
  | "analyst_note"
  | "turns"
  | "valuation"
  | "assumptions"
  | "module_options";

/**
 * A problem that belongs to one control: shown on it, not in the general notice. A service refusal
 * that names several problems carries the others, in their labelled lines, as `others`.
 */
export class FieldProblem extends Error {
  constructor(
    readonly field: FieldKey,
    message: string,
    readonly others?: readonly string[],
    /** For `issuer_id`: the free Issuer ID the page offers in its place. */
    readonly offer?: string,
    /** Further fields the browser found invalid in the same check, each with its words. */
    readonly also: ReadonlyMap<FieldKey, string> = new Map(),
    /** Whether the field takes the focus: a new problem does, what is left after a fix does not. */
    readonly focus = true,
  ) {
    super(message);
  }
}

/** What is left once `fields` are edited: their marks go; the rest stay, without the focus. */
export function withoutFields(
  problem: FieldProblem | undefined,
  fields: readonly FieldKey[],
): FieldProblem | undefined {
  if (!problem) return undefined;
  const also = [...problem.also].filter(([field]) => !fields.includes(field));
  if (!fields.includes(problem.field))
    return also.length === problem.also.size
      ? problem
      : new FieldProblem(
          problem.field,
          problem.message,
          problem.others,
          problem.offer,
          new Map(also),
          false,
        );
  const [next, ...rest] = also;
  return next && new FieldProblem(next[0], next[1], undefined, undefined, new Map(rest), false);
}

/** What a field needs of a problem to show it: its field, its words, and any others it marks. */
export type ShownProblem = Pick<FieldProblem, "field" | "message" | "name"> & {
  readonly also?: ReadonlyMap<FieldKey, string>;
};

/** The words a problem puts on `field`, if it marks it. */
export function problemOn(problem: ShownProblem | undefined, field: FieldKey) {
  return problem?.field === field ? problem.message : problem?.also?.get(field);
}

/**
 * The first problem of a summary refusal whose control is drawn becomes a FieldProblem and the rest
 * its `others`; a failure that is not a refusal, or names no drawn control, is `undefined` (the
 * general notice shows it as it is).
 */
export function refusedField(
  failure: unknown,
  requested: readonly string[],
  noteAt: number,
): FieldProblem | undefined {
  if (!(failure instanceof RequestError) || failure.status === 404) return undefined;
  const problems = refusalProblems(failure.message, requested, noteAt);
  const at = problems.findIndex(({ field }) => field !== undefined);
  const first = problems[at];
  if (!first?.field) return undefined;
  return new FieldProblem(
    first.field,
    first.line,
    problems.filter((_, position) => position !== at).map(({ line }) => line),
  );
}

/** The step a control is drawn on: the issuer name, analyst name and comparison portfolio on Documents, the rest on Context. */
export function stepOfField(field: FieldKey): FormStep {
  return field === "issuer_name" ||
    field === "issuer_id" ||
    field === "as_of" ||
    field === "submitted_by" ||
    field === "reference_portfolio"
    ? "documents"
    : "context";
}

export function problemAttrs(problem: ShownProblem | undefined, field: FieldKey) {
  return problemOn(problem, field) !== undefined
    ? { "data-field": field, "aria-invalid": "true" as const, "aria-describedby": `error-${field}` }
    : { "data-field": field };
}

export function FieldMessage({ problem, field }: { problem?: ShownProblem; field: FieldKey }) {
  const message = problemOn(problem, field);
  if (message === undefined) return null;
  return (
    <p id={`error-${field}`} role="alert" className="text-small text-error-primary">
      {message}
    </p>
  );
}

const OPEN_DISCLOSURE = "cs-disclosure-open";
const CLOSED_PANEL =
  '[hidden="until-found"], [data-expanding-panel][aria-hidden="true"], [data-motion][aria-hidden="true"]';

/** Attach to the body inside an Expanding panel in either motion mode. */
export function useDisclosureReveal(onOpenChange: (open: boolean) => void) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const open = useEffectEvent(() => {
    onOpenChange(true);
  });
  useLayoutEffect(() => {
    const body = bodyRef.current;
    const panel = body?.closest("[data-motion]");
    if (!body || !panel) return;

    const reveal = () => {
      if (!panel.matches(CLOSED_PANEL)) return;
      flushSync(() => {
        open();
      });
    };
    const guardOpenMatch = (event: Event) => {
      // React Aria toggles on beforematch, even when the panel is already open.
      if (event.target === panel && !panel.matches(CLOSED_PANEL)) event.stopImmediatePropagation();
    };
    function revealNestedMatch(event: Event) {
      // The inner panel can remove its hidden attribute before Chromium visits the outer one.
      // Open this panel here and keep the nested event away from React Aria's toggle.
      event.stopPropagation();
      reveal();
    }

    panel.addEventListener(OPEN_DISCLOSURE, reveal);
    panel.addEventListener("beforematch", guardOpenMatch, true);
    body.addEventListener("beforematch", revealNestedMatch);
    return () => {
      panel.removeEventListener(OPEN_DISCLOSURE, reveal);
      panel.removeEventListener("beforematch", guardOpenMatch, true);
      body.removeEventListener("beforematch", revealNestedMatch);
    };
  }, []);
  return bodyRef;
}

/** Opens every closed disclosure that holds `element`, outermost first. */
export function openHolders(element: Element) {
  const holders: Element[] = [];
  for (
    let holder = element.closest(CLOSED_PANEL);
    holder;
    holder = holder.parentElement?.closest(CLOSED_PANEL) ?? null
  )
    holders.push(holder);
  for (const holder of holders.reverse())
    holder.dispatchEvent(new CustomEvent(OPEN_DISCLOSURE, { bubbles: false }));
}

/** Opens what holds the control, then focuses and scrolls to it. */
export function focusField(field: FieldKey) {
  const control = document.querySelector<HTMLElement>(`[data-field="${field}"]`);
  if (!control) return;
  const focus = () => {
    control.focus();
    control.scrollIntoView({ block: "center" });
  };
  if (control.closest(CLOSED_PANEL)) {
    // This can run in a useEffect. Reveal after React finishes that commit so flushSync can run.
    queueMicrotask(() => {
      if (!control.isConnected) return;
      openHolders(control);
      focus();
    });
  } else focus();
}

export function SelectField({
  title,
  value,
  choices,
  onChange,
  disabled = false,
  problem,
  problemField,
  help,
}: {
  title: string;
  value: string;
  choices: Readonly<Record<string, string>>;
  onChange: (value: string) => void;
  disabled?: boolean;
  problem?: ShownProblem;
  problemField?: FieldKey;
  help?: string;
}) {
  const helpId = useId();
  const failing = problemField !== undefined && problemOn(problem, problemField) !== undefined;
  const describedBy =
    [help ? helpId : "", failing ? `error-${problemField}` : ""].filter(Boolean).join(" ") ||
    undefined;
  const select = (
    <label className={label}>
      {title}
      <select
        className={field}
        disabled={disabled}
        {...(problemField ? problemAttrs(problem, problemField) : {})}
        aria-describedby={describedBy}
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      >
        {Object.entries(choices).map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
  if (!help && !problemField) return select;
  return (
    <div className="grid content-start gap-1">
      {select}
      {help && (
        <p id={helpId} className="text-small text-text-tertiary">
          {help}
        </p>
      )}
      {problemField && <FieldMessage problem={problem} field={problemField} />}
    </div>
  );
}

export const HEADING_FOCUS =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

export function focusStep(node: HTMLElement | null) {
  node?.focus();
}

/** What a blank required field asks for, in the page's words. */
const MISSING: Partial<Record<FieldKey, string>> = {
  issuer_name: "Enter the issuer's name.",
  issuer_id: "Enter an Issuer ID.",
  as_of: "Enter the as-of date.",
  submitted_by: ANALYST_NAME_RULE,
  turns: "Enter the turns per module.",
};

/**
 * The page's own words for a control the browser found invalid, in place of the browser's bubble;
 * undefined for a control the page has no words for (the browser's bubble then stands).
 */
export function invalidMessage(
  field: FieldKey,
  control: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement,
): string | undefined {
  const { validity } = control;
  if (validity.valueMissing) return MISSING[field];
  if (validity.patternMismatch && field === "issuer_id")
    return "Use letters a–z, digits and hyphens, starting with a letter or digit, up to 40 characters.";
  if (validity.badInput || validity.typeMismatch)
    return control instanceof HTMLInputElement && control.type === "date"
      ? "Enter a whole date: day, month and year."
      : "Enter a number.";
  if (control instanceof HTMLInputElement) {
    if (validity.rangeUnderflow || validity.rangeOverflow || validity.stepMismatch)
      return control.type === "date"
        ? field === "cutoff"
          ? cutoffAfterAsOf(control.max)
          : `Enter a date on or before ${control.max}.`
        : `Enter a whole number from ${control.min} to ${control.max}.`;
  }
  return undefined;
}

/** The one wording of a research cutoff after the as-of date, whichever check finds it. */
export const cutoffAfterAsOf = (asOf: string) =>
  `Research cutoff must be on or before the as-of date (${asOf}).`;

/** Said in the name slot when Review run is pressed before `/auth/me` has answered. */
const NAME_PENDING = "Checking your analyst name.";
const ADMIN_SETS_NAME = "An Admin must set your analyst name before you can review a run.";
const LOCAL_NAME_MISSING =
  'No analyst name is set for this device. Restart the service with --local-user "First Last" to prepare runs.';

/** What the analyst-name slot says when a signed-in profile has no analyst name; empty until known. */
const AnalystNameGap = createContext("");
export const AnalystNameGapProvider = AnalystNameGap.Provider;
export const useAnalystNameGap = () => useContext(AnalystNameGap);
export { NAME_PENDING };

/**
 * The sentence for a missing analyst name, empty until `/auth/me` has answered so that no wrong
 * sentence is drawn or announced meanwhile. On a local work-PC session (`local`) no Admin can set a
 * name, so it says how to restart the service. If the session cannot be read (a refusal, a failed
 * request) the Admin sentence stands (fail-open): it is the wording for every signed-in session,
 * and the failure is logged with console.warn.
 */
export function useAnalystNameGapSentence(missing: boolean) {
  const [sentence, setSentence] = useState("");
  useEffect(() => {
    if (!missing) return;
    const abort = new AbortController();
    const unreadable = (detail: unknown) => {
      console.warn("Local work-PC mode could not be read; the Admin wording stands.", detail);
      setSentence(ADMIN_SETS_NAME);
    };
    readAccount(abort.signal).then(
      (account) => {
        if (account === null) unreadable("no account in the /auth/me answer");
        else setSentence(account.local === true ? LOCAL_NAME_MISSING : ADMIN_SETS_NAME);
      },
      (failure: unknown) => {
        if (!abort.signal.aborted) unreadable(failure);
      },
    );
    return () => {
      abort.abort();
    };
  }, [missing]);
  return missing ? sentence : "";
}
