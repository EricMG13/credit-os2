import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { ExpandingPanel } from "@/components/kit/Expanding";
import { cx } from "@/utils/cx";
import { moduleName, drawnModules } from "../api";
import { focusChoices as focusChoicesFor, runModules } from "./focus";
import { field, label } from "../layout";
import { AssumptionFields } from "./AssumptionFields";
import { hasPinnedAssumptions } from "./assumptions";
import { hasModuleOptions, hasNonDefaultValuation } from "./valuation";
import {
  assumptionsSummary,
  datesSummary,
  dealSummary,
  filesSummary,
  fileRoles,
  issuerSummary,
  legalSummary,
  modelChoices,
  modelSummary,
  moduleOptionsSummary,
  researchSummary,
  SECTION_TITLES,
  sectionOfField,
  valuationSummary,
  type FileRole,
  type SectionKey,
} from "./contextSummary";
import { CustomPicker } from "./CustomPicker";
import { CUSTOM } from "./customSelection";
import { ModuleOptionsFields } from "./ModuleOptionsFields";
import { requiresDealTerms } from "./reviewInputs";
import { RowEditor } from "./RowEditor";
import { ROW_SPECS, type RowKind } from "./rows";
import { ValuationFields } from "./ValuationFields";
import {
  ATTACHMENTS,
  DEAL_STAGE,
  DEAL_STAGES,
  isDealStage,
  ISSUER_LIST_BOXES,
  ISSUER_TEXT_BOXES,
  LEGAL_CHOICES,
  LEGAL_DOCUMENTS,
  needsAgreementFile,
  SECTOR_L1,
  SECTOR_L2,
  type DealStage,
} from "./plain";
import type { IntakeView } from "./intake";
import { LoanChecklist } from "./LoanChecklist";
import { shownSector, sponsorNames } from "./sector";
import { problemAttrs, FieldMessage, SelectField, useDisclosureReveal } from "./fields";

/** The row editors of the research section, and of the ratings, quotes and facilities section. */
const RESEARCH_ROWS = ["research_questions"] as const;
const DEAL_ROWS = ["ratings", "quotes", "deal_terms"] as const;

const LABEL = cx(label, "text-small");
const HINT = "text-caption text-text-secondary";
const CHECK =
  "flex items-center gap-2 text-small font-medium text-text-primary max-[480px]:min-h-11";
/** Every text box and choice in a section is 44 px tall at phone width, the row editors' too. */
const BODY =
  "grid items-start gap-4 px-4 pt-1 pb-4 lg:grid-cols-2 max-[480px]:[&_input:not([type=checkbox])]:min-h-11 max-[480px]:[&_select]:min-h-11";

type SectionProps = {
  title: string;
  summary: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

function Section({
  title,
  summary,
  open,
  onOpenChange,
  children,
}: SectionProps & { children: ReactNode }) {
  const panelId = useId();
  const triggerId = `${panelId}-trigger`;
  const bodyRef = useDisclosureReveal(onOpenChange);
  return (
    <div className="min-w-0">
      <h3 className="sr-only">{title}</h3>
      <button
        id={triggerId}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => {
          onOpenChange(!open);
        }}
        className="group/section grid min-h-8 w-full cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 rounded-ds-md px-4 py-2 text-left outline-focus-ring focus-visible:outline-2 focus-visible:-outline-offset-2 max-[480px]:min-h-11 sm:grid-cols-[15rem_minmax(0,1fr)_auto]"
      >
        <span className="text-body font-medium text-text-primary">{title}</span>{" "}
        <span className="col-start-1 text-small text-text-secondary sm:col-start-2 sm:row-start-1">
          {summary}
        </span>
        <ChevronDown
          aria-hidden="true"
          className="col-start-2 row-span-2 row-start-1 size-4 self-center text-text-tertiary group-aria-expanded/section:rotate-180 sm:col-start-3 sm:row-span-1"
        />
      </button>
      <ExpandingPanel id={panelId} open={open} onOpenChange={onOpenChange} labelledBy={triggerId}>
        <div ref={bodyRef} className={BODY}>
          {children}
        </div>
      </ExpandingPanel>
    </div>
  );
}

type SectionOf = (key: SectionKey, summary: string) => SectionProps;

/**
 * The step opens with the section holding the field with a problem, else Dates and periods for an
 * Earnings Update (its periods are required), else Model and modules for a Custom selection (its
 * modules are chosen there), else none. After mount, the analyst and field validation control
 * which one section is open.
 */
function useSections(view: IntakeView): SectionOf {
  const [openSectionKey, setOpenSectionKey] = useState<SectionKey | null>(
    () =>
      sectionOfField(view.problem?.field) ??
      (view.earnings ? "dates" : view.run.pathway === CUSTOM ? "model" : null),
  );
  return (key, summary) => ({
    title: SECTION_TITLES[key],
    summary,
    open: key === openSectionKey,
    onOpenChange: (open) => {
      setOpenSectionKey((current) => (open ? key : current === key ? null : current));
    },
  });
}

export type DealStageProps = {
  dealStage?: DealStage;
  onDealStageChange?: (stage: DealStage | "") => void;
};

export function ContextFields({ view }: { view: IntakeView & DealStageProps }) {
  const section = useSections(view);
  const roles = fileRoles(view);
  const { dealStage, onDealStageChange } = view;
  const requireFacilities = requiresDealTerms(view.run.run_type, dealStage);
  const summary = dealSummary(view);
  const facilitySummary = requireFacilities
    ? summary
    : summary.replace(", at least one required", " (optional)");
  const deal = dealStage ? `${DEAL_STAGES[dealStage]} · ${facilitySummary}` : facilitySummary;
  const legal = view.legal === "summary_terms" ? LEGAL_CHOICES.summary_terms : legalSummary(view);
  return (
    <div className="min-w-0 divide-y divide-border-hairline rounded-ds-md border border-border-hairline sm:col-span-2">
      <Section {...section("research", researchSummary(view))}>
        <AnalystNoteField view={view} />
        <RowEditors view={view} kinds={RESEARCH_ROWS} />
      </Section>
      <Section {...section("dates", datesSummary(view))}>
        <DateFields view={view} />
      </Section>
      <Section {...section("legal", legal)}>
        <LegalFields view={view} />
      </Section>
      {roles.length > 0 && (
        <Section {...section("files", filesSummary(view, roles))}>
          <FileRoleFields view={view} roles={roles} />
        </Section>
      )}
      <Section {...section("deal", deal)}>
        {onDealStageChange && (
          <DealStageField
            dealStage={dealStage}
            onDealStageChange={onDealStageChange}
            requireFacilities={requireFacilities}
            pathway={view.run.pathway}
          />
        )}
        <RowEditors view={view} kinds={DEAL_ROWS} requireFacilities={requireFacilities} />
      </Section>
      <Section {...section("issuer", issuerSummary(view))}>
        <IssuerDetailsFields view={view} />
      </Section>
      <AdvancedSections view={view} section={section} />
    </div>
  );
}

function DealStageField({
  dealStage,
  onDealStageChange,
  requireFacilities,
  pathway,
}: {
  dealStage?: DealStage;
  onDealStageChange: (stage: DealStage | "") => void;
  requireFacilities: boolean;
  pathway: string;
}) {
  const helpId = useId();
  const legalModule = moduleName("CP-4", pathway);
  return (
    <div className="grid content-start gap-1 lg:col-span-2">
      <label className={LABEL}>
        {DEAL_STAGE}
        <select
          className={cx(field, "min-h-8 min-w-8 lg:max-w-xs")}
          name="deal_stage"
          aria-describedby={helpId}
          value={dealStage ?? ""}
          onChange={(event) => {
            const stage = event.currentTarget.value;
            if (stage === "" || isDealStage(stage)) onDealStageChange(stage);
          }}
        >
          <option value="">Not stated</option>
          {Object.entries(DEAL_STAGES).map(([value, title]) => (
            <option key={value} value={value}>
              {title}
            </option>
          ))}
        </select>
      </label>
      <p id={helpId} className={cx(HINT, "max-w-[74ch]")}>
        {requireFacilities
          ? "Add at least one facility for this primary run."
          : `Facility rows are optional. ${legalModule} uses Provisional Terms mode for summary terms.`}
      </p>
    </div>
  );
}

/** A reporting period: required, and marked so, only when the pathway compares two periods. */
function PeriodField({
  view,
  field: key,
  title,
  placeholder,
}: {
  view: IntakeView;
  field: "current_period" | "prior_period";
  title: string;
  placeholder: string;
}) {
  return (
    <div className="grid content-start gap-1">
      <label className={LABEL}>
        {view.earnings ? (
          <>
            {title} <span className="font-normal text-text-tertiary">(required)</span>
          </>
        ) : (
          title
        )}
        <input
          className={field}
          aria-required={view.earnings || undefined}
          {...problemAttrs(view.problem, key)}
          placeholder={placeholder}
          value={view.run[key] ?? ""}
          onChange={(event) => {
            view.changeRun(key, event.target.value.trim().toLowerCase());
          }}
        />
      </label>
      <FieldMessage problem={view.problem} field={key} />
    </div>
  );
}

function AnalystNoteField({ view }: { view: IntakeView }) {
  return (
    <div className="grid gap-1 lg:col-span-2">
      <label className={LABEL}>
        Anything the analysis should know
        <textarea
          aria-describedby="run-analyst-questions"
          {...problemAttrs(view.problem, "analyst_note")}
          className={field}
          rows={3}
          placeholder="For example, the committee wants a view on the 2028 maturities."
          value={view.analystNote}
          onChange={(event) => {
            view.changeAnalystNote(event.target.value);
          }}
        />
      </label>
      <FieldMessage problem={view.problem} field="analyst_note" />
      <p id="run-analyst-questions" className={HINT}>
        Your note is included in the run’s research questions.
      </p>
    </div>
  );
}

function DateFields({ view }: { view: IntakeView }) {
  return (
    <>
      <label className={LABEL}>
        Date of your newest file
        <input
          className={field}
          type="date"
          value={view.newest}
          onChange={(event) => {
            view.changeNewestOverride(event.target.value);
          }}
        />
      </label>
      <div className="grid content-start gap-1">
        <label className={LABEL}>
          Research cutoff
          <input
            className={field}
            type="date"
            {...problemAttrs(view.problem, "cutoff")}
            value={view.run.cutoff || view.run.as_of}
            max={view.run.as_of || undefined}
            onChange={(event) => {
              view.changeRun("cutoff", event.target.value);
            }}
          />
        </label>
        <FieldMessage problem={view.problem} field="cutoff" />
      </div>
      <PeriodField
        view={view}
        field="current_period"
        title="Current period"
        placeholder="q3-2026"
      />
      <PeriodField view={view} field="prior_period" title="Prior period" placeholder="q2-2026" />
    </>
  );
}

function LegalFields({ view }: { view: IntakeView }) {
  const legalModule = moduleName("CP-4", view.run.pathway);
  return (
    <>
      <SelectField
        title={LEGAL_DOCUMENTS}
        value={view.legal}
        choices={LEGAL_CHOICES}
        problem={view.problem}
        problemField="legal_documents"
        help={
          view.legal === "summary_terms"
            ? `Add the term sheet to Documents. If the run includes ${legalModule}, it uses Provisional Terms mode and leaves enforceable covenant headroom unassessed.`
            : undefined
        }
        onChange={view.changeLegal}
      />
      {needsAgreementFile(view.legal) && (
        <SelectField
          title="The agreement"
          value={view.attachments.agreement ?? ""}
          choices={view.fileChoices}
          problem={view.problem}
          problemField="agreement"
          onChange={(value) => {
            view.changeAttachment("agreement", value);
          }}
        />
      )}
    </>
  );
}

/** Files with a role: the boxes `fileRoles` says the pathway and form level draw. */
function FileRoleFields({ view, roles }: { view: IntakeView; roles: readonly FileRole[] }) {
  return roles.map((key) => (
    <SelectField
      key={key}
      title={ATTACHMENTS[key]}
      value={view.attachments[key] ?? ""}
      choices={view.fileChoices}
      onChange={(value) => {
        view.changeAttachment(key, value);
      }}
    />
  ));
}

function IssuerDetailsFields({ view }: { view: IntakeView }) {
  const { rvMatch, bics, identity } = view;
  const shown = shownSector(identity);
  const l2Options = bics.l2ByL1[shown.l1] ?? [];
  const earlier = (identity.sector ?? "").trim();
  const unplaced = !shown.l1 && earlier !== "";
  const outside =
    rvMatch?.rvPair &&
    !rvMatch.suggested &&
    (rvMatch.matchState === "unique" || rvMatch.matchState === "stale");
  const suggested =
    rvMatch?.matchState === "unique" &&
    !rvMatch.overridden &&
    rvMatch.suggested?.l1 === shown.l1 &&
    rvMatch.suggested.l2 === shown.l2;
  const textBox = ([key, title, example]: (typeof ISSUER_TEXT_BOXES)[number]) => (
    <label key={key} className={LABEL}>
      {title}
      <input
        className={field}
        placeholder={`e.g. ${example}`}
        value={identity[key] ?? ""}
        onChange={(event) => {
          view.changeIdentity(key, event.target.value);
        }}
      />
    </label>
  );
  return (
    <>
      {ISSUER_TEXT_BOXES.slice(0, 2).map(textBox)}
      <SelectField
        title={SECTOR_L1}
        value={shown.l1}
        choices={{ "": "Choose level 1", ...Object.fromEntries(bics.l1.map((x) => [x, x])) }}
        onChange={(l1) => {
          view.changeSector({ l1, l2: "" });
        }}
      />
      <SelectField
        title={SECTOR_L2}
        disabled={!shown.l1 || l2Options.length === 0}
        value={shown.l2}
        choices={{ "": "Choose level 2", ...Object.fromEntries(l2Options.map((x) => [x, x])) }}
        onChange={(l2) => {
          view.changeSector({ l1: shown.l1, l2 });
        }}
      />
      {unplaced && (
        <p className={cx(HINT, "col-span-full")}>Earlier run: {earlier}. Choose a sector.</p>
      )}
      {outside && rvMatch.rvPair && (
        <p className={cx(HINT, "col-span-full")}>
          RV Book sector {rvMatch.rvPair.l1}
          {rvMatch.rvPair.l2 && ` / ${rvMatch.rvPair.l2}`} is not in the BICS list. Choose a sector.
        </p>
      )}
      {rvMatch?.matchState === "stale" && (
        <p className={cx(HINT, "col-span-full")}>
          RV Book is stale — confirm or enter sector manually
        </p>
      )}
      {suggested && (
        <Badge size="sm" color="brand" className="col-span-full justify-self-start">
          Suggested from RV Book — editable
        </Badge>
      )}
      {ISSUER_TEXT_BOXES.slice(2).map(textBox)}
      {ISSUER_LIST_BOXES.map(([key, title], at) => (
        <label key={key} className={cx(LABEL, at === 0 && "lg:col-start-1")}>
          {title}
          <textarea
            className={field}
            placeholder="One per line"
            defaultValue={(key === "sponsors"
              ? sponsorNames(identity)
              : (identity[key] ?? [])
            ).join("\n")}
            key={view.copy?.run ?? "new"}
            onChange={(event) => {
              view.changeIdentity(
                key,
                event.target.value
                  .split("\n")
                  .map((line) => line.trim())
                  .filter(Boolean),
              );
            }}
          />
        </label>
      ))}
      <LoanChecklist
        loans={rvMatch?.loans ?? []}
        matchState={rvMatch?.matchState}
        ticked={identity.loan_ids ?? []}
        onChange={view.changeLoanIds}
      />
    </>
  );
}

function RowEditors({
  view,
  kinds,
  requireFacilities = false,
}: {
  view: IntakeView;
  kinds: readonly RowKind[];
  requireFacilities?: boolean;
}) {
  const focusChoices = focusChoicesFor(
    runModules(view.run.pathway, view.requested, view.modules),
    view.run.pathway,
  );
  return (
    <div className="grid gap-4 lg:col-span-2">
      {kinds.map((kind) => (
        <section key={kind} aria-labelledby={`rows-${kind}`} className="grid gap-2">
          <h4 id={`rows-${kind}`} className="text-small font-medium text-text-primary">
            {ROW_SPECS[kind].section}
          </h4>
          <RowEditor
            kind={kind}
            rows={view.rowsOf(kind)}
            onChange={(next) => {
              view.changeRows(kind, next);
            }}
            primary={view.run.run_type === "primary"}
            required={kind === "deal_terms" && requireFacilities}
            focusChoices={focusChoices}
            error={view.problem?.field === kind ? view.problem.message : undefined}
          />
        </section>
      ))}
    </div>
  );
}

/**
 * Valuation and module options, scenario assumptions, and the model and modules: each drawn on an
 * Advanced form, and the first three also on a Basic one that holds (or was refused on) them.
 */
function AdvancedSections({ view, section }: { view: IntakeView; section: SectionOf }) {
  const advanced = view.level === "advanced";
  const named = view.problem?.field;
  const runs = { cp3: view.requested.includes("CP-3"), cp6: view.requested.includes("CP-6") };
  const valuation =
    advanced ||
    view.forms.valuation !== undefined ||
    named === "valuation" ||
    hasNonDefaultValuation(view.valuation);
  const moduleOptions =
    (runs.cp3 || runs.cp6) &&
    (advanced ||
      view.forms.module_options !== undefined ||
      named === "module_options" ||
      hasModuleOptions(view.rawModuleOptions, runs));
  const assumptions =
    advanced ||
    Boolean(view.forms.assumptions) ||
    named === "assumptions" ||
    hasPinnedAssumptions(view.assumptions);
  const includeOutside = !advanced || Boolean(view.copy);
  const carriedPins = includeOutside ? view.carriedAssumptionPins : [];
  return (
    <>
      {valuation && (
        <Section {...section("valuation", valuationSummary(view.valuation))}>
          <div className="lg:col-span-2">
            <ValuationFields
              form={view.valuation}
              onChange={view.changeValuation}
              marker={problemAttrs(view.problem, "valuation")}
              message={<FieldMessage problem={view.problem} field="valuation" />}
            />
          </div>
        </Section>
      )}
      {moduleOptions && (
        <Section {...section("module_options", moduleOptionsSummary(view.moduleOptions, runs))}>
          <ModuleOptionsFields
            form={view.moduleOptions}
            runs={runs}
            onChange={view.changeModuleOptions}
            marker={problemAttrs(view.problem, "module_options")}
            message={<FieldMessage problem={view.problem} field="module_options" />}
          />
        </Section>
      )}
      {assumptions && (
        <Section
          {...section(
            "assumptions",
            assumptionsSummary(view.assumptions, view.requested, {
              includePinnedOutsideModules: includeOutside,
              extraPins: carriedPins,
            }),
          )}
        >
          <div className="grid gap-3 lg:col-span-2">
            <p className="text-small text-text-secondary">
              Optional. Pin a value only where you hold a house view; otherwise the module chooses.
            </p>
            <AssumptionFields
              form={view.assumptions}
              modules={view.requested}
              includePinnedOutsideModules={includeOutside}
              carriedPins={carriedPins}
              onChange={view.changeAssumptions}
              marker={problemAttrs(view.problem, "assumptions")}
              message={<FieldMessage problem={view.problem} field="assumptions" />}
            />
          </div>
        </Section>
      )}
      {advanced && (
        <Section {...section("model", modelSummary(view))}>
          <ModelFields view={view} />
        </Section>
      )}
    </>
  );
}

/** Why a custom selection offers one model: its figures were measured on GPT runs. */
const CUSTOM_MODEL_REASON = "A custom selection is estimated from GPT runs only.";

function ModelFields({ view }: { view: IntakeView }) {
  const { efforts, models, effortChoices, effort } = modelChoices(view);
  return (
    <>
      <SelectField
        title="Model"
        value={view.model}
        choices={models}
        help={view.run.pathway === CUSTOM ? CUSTOM_MODEL_REASON : undefined}
        onChange={view.changeModel}
      />
      <SelectField
        title="Reasoning effort"
        value={effort}
        choices={effortChoices}
        disabled={!efforts.length}
        onChange={view.changeEffort}
      />
      <div className="grid content-start gap-1">
        <label className={LABEL}>
          Turns per module
          <input
            className={field}
            type="number"
            required
            min={1}
            max={64}
            step={1}
            {...problemAttrs(view.problem, "turns")}
            value={view.turns}
            onChange={(event) => {
              view.changeTurns(event.target.value);
            }}
          />
        </label>
        <FieldMessage problem={view.problem} field="turns" />
      </div>
      {view.run.pathway === CUSTOM ? (
        <CustomPicker view={view} />
      ) : (
        <fieldset className="min-w-0 lg:col-span-2">
          <legend className="mb-2 text-small font-medium text-text-primary">
            Requested modules
          </legend>
          <div className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
            {drawnModules(view.requested).map((code) => (
              <label key={code} className={cx(CHECK, "font-normal")}>
                <input
                  type="checkbox"
                  checked={!view.modules.length || view.modules.includes(code)}
                  disabled={drawnModules(view.modules).length === 1 && view.modules.includes(code)}
                  onChange={(event) => {
                    view.toggleModule(code, event.target.checked);
                  }}
                />{" "}
                {moduleName(code, view.run.pathway)}
              </label>
            ))}
          </div>
        </fieldset>
      )}
    </>
  );
}
