import { Badge } from "@/components/base/badges/badges";
import { Segmented } from "@/components/kit/Segmented";
import { cx } from "@/utils/cx";
import { Well } from "../report/overview/Tile";
import { PurposeCards } from "../../run/start/Purpose";
import { PATHWAYS, drawnModules, pathwayModules } from "../api";
import {
  CASE_KIND_LABEL,
  CASE_KINDS,
  LEVELS,
  PATHWAY_LABEL,
  PURPOSES,
  RUN_PURPOSE_LABEL,
} from "./plain";
import { SYNTHETIC_LIMITS, type IntakeView, shownCapText } from "./intake";
import { PATHWAY_QUESTIONS } from "./pathways";
import { CUSTOM, complete } from "./customSelection";
import { depthLevel, typicalTime } from "./pathwayProfile";

// A custom selection joins the cards at the Advanced level only (owner, 2026-11-26): its modules
// are the analyst's own, so its card counts none.
const PATHWAY_CARDS = Object.entries(PATHWAYS).map(([id, pathway]) => ({
  id,
  title: pathway.label,
  description: PATHWAY_QUESTIONS[id] ?? "",
  modules:
    id === CUSTOM
      ? "Your own modules"
      : `${String(drawnModules(pathway.modules).length)} base modules`,
}));

const WALKTHROUGHS: Record<string, string> = {
  credit_snapshot: "Full walkthrough · USD 0.00",
  [CUSTOM]: "Four documented walkthroughs · USD 0.00",
};

type Walkthrough = {
  name: string;
  issuer: string;
  asOf: string;
  files: readonly { name: string; executed?: boolean }[];
  note?: string;
};

const FILING = { name: "northbridge-filing.txt" };
const AGREEMENT = { name: "northbridge-credit-agreement.txt", executed: true };

/** The Custom cases `proof/admission.py` admits: issuer, as-of date and files for each. */
const CUSTOM_WALKTHROUGHS: readonly Walkthrough[] = [
  {
    name: "Structural priority",
    issuer: "Northbridge Synthetic Group",
    asOf: "2025-03-31",
    files: [FILING, AGREEMENT],
  },
  {
    name: "Ratings & triggers",
    issuer: "Example Synthetic Group",
    asOf: "2025-04-30",
    files: [FILING],
    note: "only, no legal documents",
  },
  {
    name: "Market-implied risk",
    issuer: "Example Synthetic Group",
    asOf: "2025-04-30",
    files: [FILING],
    note: "only, no legal documents",
  },
  {
    name: "Recovery & fulcrum",
    issuer: "Northbridge Synthetic Group",
    asOf: "2025-04-30",
    files: [FILING, AGREEMENT, { name: "northbridge-restructuring-notice.txt" }],
  },
];

const HEAD = "px-2 py-1 text-left text-caption font-medium text-text-tertiary";
const CELL = "px-2 py-1.5 align-top text-small text-text-secondary";

/** The four admitted Custom cases as a compact grid: file names as mono tags, executed as a badge. */
function CustomWalkthroughs() {
  return (
    <Well className="sm:col-span-2">
      <table aria-label="Custom selection walkthroughs" className="w-full border-collapse">
        <thead>
          <tr>
            <th scope="col" className={HEAD}>
              Walkthrough
            </th>
            <th scope="col" className={HEAD}>
              Issuer · as-of
            </th>
            <th scope="col" className={HEAD}>
              Files
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border-hairline">
          {CUSTOM_WALKTHROUGHS.map((walkthrough) => (
            <tr key={walkthrough.name}>
              <th scope="row" className={cx(CELL, "text-left font-medium text-text-primary")}>
                {walkthrough.name}
              </th>
              <td className={CELL}>
                {walkthrough.issuer}
                <span className="block font-mono text-caption tabular-nums text-text-tertiary">
                  {walkthrough.asOf}
                </span>
              </td>
              <td className={CELL}>
                <span className="flex flex-wrap items-center gap-1.5">
                  {walkthrough.files.map((file) => (
                    <span key={file.name} className="inline-flex items-center gap-1">
                      <code className="rounded-ds-xs bg-surface-card px-1.5 py-0.5 font-mono text-caption text-text-primary">
                        {file.name}
                      </code>
                      {file.executed && (
                        <Badge size="sm" color="brand">
                          executed
                        </Badge>
                      )}
                    </span>
                  ))}
                  {walkthrough.note && (
                    <span className="text-caption text-text-tertiary">{walkthrough.note}</span>
                  )}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Well>
  );
}

export function PurposeFields({ view }: { view: IntakeView }) {
  return (
    <>
      <div className="@container sm:col-span-2">
        <PurposeCards
          className="@[44rem]:grid-cols-2"
          label={PATHWAY_LABEL}
          value={view.run.pathway}
          purposes={PATHWAY_CARDS.filter(
            (pathway) => pathway.id !== CUSTOM || view.level === "advanced",
          ).map((pathway) => {
            const showCosts = view.showCosts !== false;
            const cap = showCosts ? view.caps[pathway.id] : undefined;
            const capText = cap && shownCapText(Number(cap));
            const custom = pathway.id === CUSTOM;
            const profile = view.profiles?.[pathway.id];
            const sizes = Object.keys(PATHWAYS)
              .filter((id) => id !== CUSTOM)
              .map((id) => pathwayModules(id).length);
            // Custom reads "time varies"; its depth is its selected modules against the presets'.
            const time = custom ? "time varies" : typicalTime(profile?.typical_minutes);
            const depth = custom
              ? depthLevel(complete(view.modules).modules.length, sizes)
              : profile?.depth;
            // A custom run's cap is computed from its modules: the table's figure is its ceiling.
            const word = pathway.id === CUSTOM ? "Cap from your modules, at most" : "Cap";
            const amount = Number(cap);
            return {
              ...pathway,
              eligibility: view.synthetic
                ? (WALKTHROUGHS[pathway.id] ?? "Explore only · Review available")
                : undefined,
              ...(time ? { time } : {}),
              ...(depth === undefined ? {} : { depth }),
              ...(showCosts
                ? {
                    cap: capText
                      ? `${view.synthetic ? "Paid run · " : ""}${word} ${capText}`
                      : "Cap unavailable",
                  }
                : {}),
              ...(cap !== undefined && Number.isFinite(amount) && amount >= 0
                ? { capAmount: amount }
                : {}),
            };
          })}
          onChange={view.changePathway}
        />
      </div>
      {view.synthetic && view.level === "advanced" && view.run.pathway === CUSTOM && (
        <CustomWalkthroughs />
      )}
      {view.synthetic && (
        <p className="text-small text-text-secondary sm:col-span-2">{SYNTHETIC_LIMITS}</p>
      )}
      <Well className="flex flex-col gap-4 p-4 sm:col-span-2">
        <h3 className="text-h4 font-medium text-text-primary">Options</h3>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <OptionControl
            wide
            label={RUN_PURPOSE_LABEL}
            value={view.run.run_type ?? "research"}
            choices={
              view.earnings
                ? { earnings: PURPOSES.earnings }
                : {
                    research: PURPOSES.research,
                    primary: PURPOSES.primary,
                    secondary: PURPOSES.secondary,
                  }
            }
            onChange={view.changePurpose}
          />
          <OptionControl
            label={CASE_KIND_LABEL}
            value={view.run.case_kind}
            help="Public cases can use approved lookups. Web search through Copilot is unavailable."
            choices={CASE_KINDS}
            onChange={(value) => {
              view.changeRun("case_kind", value);
            }}
          />
          <OptionControl
            label="Run form level"
            value={view.level}
            help="Advanced adds model, effort, turns per module, module selection and valuation and assumption fields."
            choices={LEVELS}
            onChange={view.changeLevel}
          />
        </div>
      </Well>
    </>
  );
}

function OptionControl({
  label,
  value,
  help,
  choices,
  onChange,
  wide = false,
}: {
  label: string;
  value: string;
  help?: string;
  choices: Readonly<Record<string, string>>;
  onChange: (value: string) => void;
  /** Across both columns, where its options would not fit on one line in one. */
  wide?: boolean;
}) {
  return (
    <div className={cx("flex min-w-0 flex-col gap-1.5", wide && "lg:col-span-2")}>
      <span aria-hidden="true" className="text-caption text-text-tertiary">
        {label}
      </span>
      <Segmented
        label={label}
        current={value}
        // As the select it replaces: choosing the option already chosen changes nothing.
        onSelect={(key) => {
          if (key !== value) onChange(key);
        }}
        segments={Object.entries(choices).map(([key, text]) => ({ key, label: text }))}
      />
      {help && <p className="text-small text-text-tertiary">{help}</p>}
    </div>
  );
}
