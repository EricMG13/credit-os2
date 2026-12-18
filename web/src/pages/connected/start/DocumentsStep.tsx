import { SectorRvBanner } from "./SectorRvBanner";
import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from "react";
import { File05, FileSearch02, Folder } from "@untitledui/icons";
import { FileUpload } from "@/components/application/file-upload/file-upload-base";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Expanding } from "@/components/kit/Expanding";
import { cx } from "@/utils/cx";
import { field } from "../layout";
import { StatusBadge } from "@/components/status/StatusBadge";
import { serviceText } from "../api";
import { ISSUE_CLASSES, ISSUE_CLASSIFICATION, ISSUER_ID, storedName } from "./plain";
import type { LimitGroup } from "./limits";
import { OUTCOME_STATE, moduleNames } from "./limitWords";
import {
  FROM_REFUSAL,
  SOURCE_TYPE_HINT,
  type DocumentRow,
  type IntakeView,
  documentsRead,
  carriedIntro,
} from "./intake";
import {
  FieldMessage,
  problemAttrs,
  problemOn,
  SelectField,
  useAnalystNameGap,
  useDisclosureReveal,
} from "./fields";
import { Legend, type LegendColour, type LegendEntry } from "../report/leads/kit/marks/Legend";
import { FAMILY_ORDER, documentFamily } from "./documentFamilies";
import { ComparisonPortfolio } from "./ComparisonPortfolio";
import { StandingPortfolios } from "./StandingPortfolios";
import { PublicFilings } from "./PublicFilings";
import { NewsPackPanel } from "./NewsPackPanel";

/** The restart flag the local analyst-name sentence names. */
const LOCAL_FLAG = '--local-user "First Last"';

/** At least 32 px tall everywhere, 44 px at phone width. */
const TARGET = "min-h-8 max-[480px]:min-h-11";
const FIELD = cx(field, "text-body", TARGET);
export const DOCUMENTS_BLOCKER_ID = "run-step-blocker";
/** The service's kind for a file: a quiet label, not a control, in sentence case. */
const KIND_LABEL =
  "inline-flex max-w-full items-center rounded-ds-xs bg-surface-subtle px-1.5 py-0.5 text-caption break-words text-text-small-strong";

// Literal class strings, so Tailwind generates each.
const FAMILY_DOT = {
  3: "bg-category-3",
  4: "bg-category-4",
  5: "bg-category-5",
  6: "bg-category-6",
  8: "bg-category-8",
} as const;

const FAMILY_TONE: Record<keyof typeof FAMILY_DOT, LegendColour> = {
  3: "category-3",
  4: "category-4",
  5: "category-5",
  6: "category-6",
  8: "category-8",
};

/** One legend entry per document family present among the shown rows, in the table's order. */
function familyLegend(view: IntakeView): LegendEntry[] {
  const present = new Map<string, LegendEntry>();
  for (const row of view.documentRows) {
    const kind = row.stored
      ? view.shownDocs.find((doc) => storedName(doc) === row.stored)?.kind
      : undefined;
    const family = kind ? documentFamily(kind) : null;
    if (family)
      present.set(family.name, {
        kind: "dot",
        tone: FAMILY_TONE[family.slot],
        text: family.name,
      });
  }
  return FAMILY_ORDER.flatMap((name) => present.get(name) ?? []);
}

const kindWords = (kind: string) => {
  const words = kind.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

function documentBadge({
  repeat,
  reason,
  description,
  unread,
  pendingCopy,
  copied,
  sameAs,
}: {
  repeat?: string;
  reason?: string;
  description?: string;
  unread?: boolean;
  pendingCopy: DocumentRow["pendingCopy"];
  copied: DocumentRow["copied"];
  sameAs: DocumentRow["sameAs"];
}) {
  if (repeat) return { color: "error", text: "Repeated content" } as const;
  if (reason) return { color: "error", text: "Ignored" } as const;
  if (unread) return { color: "warning", text: "No text read" } as const;
  if (description) return { color: "success", text: "Inspected" } as const;
  if (sameAs) return { color: "gray", text: "Not carried" } as const;
  if (pendingCopy) return { color: "gray", text: "Will be copied" } as const;
  return { color: "gray", text: copied ? "Copied" : "Selected" } as const;
}

/** The service's facts about a read file: its description without the kind the chip carries. */
function factsOf(description: string | undefined, kind: string | undefined) {
  if (!description || !kind) return description;
  const words = kind.replaceAll("_", " ");
  return description === words ? "" : description.replace(`${words} · `, "");
}

/** How many of the shown documents the service read no text from. */
const unreadShown = (view: IntakeView) =>
  view.shownDocs.filter((doc) => view.unread?.includes(doc.source)).length;

function IntakeDocumentRow({
  row,
  view,
  onRemove,
}: {
  row: DocumentRow;
  view: IntakeView;
  onRemove: () => void;
}) {
  const { name, stored, file, pendingCopy, copied, sameAs } = row;
  const repeat = file ? view.repeatedContent.get(file) : undefined;
  const reason = repeat ?? (stored ? view.ignored.get(stored) : undefined);
  const description = stored ? view.inspected.get(stored) : undefined;
  const record = stored ? view.shownDocs.find((doc) => storedName(doc) === stored) : undefined;
  const family = record?.kind ? documentFamily(record.kind) : null;
  const unread = record !== undefined && view.unread?.includes(record.source) === true;
  const badge = documentBadge({ repeat, reason, description, unread, pendingCopy, copied, sameAs });
  const uploading = view.busy === "documents" && file !== undefined && !stored;
  const facts =
    reason ||
    (unread
      ? `No text could be read from ${name}. A scanned or damaged file cannot be analysed.`
      : undefined) ||
    factsOf(description, record?.kind) ||
    (sameAs ? `Same content as ${sameAs}, so it is not carried.` : undefined);
  return (
    <li className="flex min-w-0 items-start gap-3 py-3 text-small">
      <File05 aria-hidden="true" className="mt-1 size-5 shrink-0 text-text-tertiary" />
      <div className="grid min-w-0 flex-1 gap-1">
        <p className="font-medium wrap-anywhere text-text-primary">{name}</p>
        <div className="flex flex-wrap items-center gap-2">
          {record?.kind && (
            <span
              className={cx(
                KIND_LABEL,
                // A file the service could not place is a gap, drawn with the gap's edge.
                record.kind === "unrecognised" &&
                  "border border-dashed border-border-gap bg-transparent text-gap-text",
              )}
            >
              {family && (
                <span
                  aria-hidden="true"
                  className={cx("mr-1.5 size-2 shrink-0 rounded-full", FAMILY_DOT[family.slot])}
                />
              )}
              {kindWords(record.kind)}
            </span>
          )}
          {uploading ? (
            <StatusBadge set="File state" state="Uploading" />
          ) : (
            <Badge size="sm" color={badge.color}>
              {badge.text}
            </Badge>
          )}
        </div>
        {facts && <p className="wrap-anywhere text-text-small-strong">{facts}</p>}
      </div>
      <Button
        size="sm"
        color="secondary"
        className={TARGET}
        data-remove
        aria-label={`Remove ${name}`}
        isDisabled={view.busy !== undefined}
        onPress={onRemove}
      >
        Remove
      </Button>
    </li>
  );
}

function MissingRow({ group, pathway }: { group: LimitGroup; pathway: string }) {
  const fixes = [
    ...new Set(group.causes.map((cause) => serviceText(cause.fix ?? "", pathway)).filter(Boolean)),
  ];
  const also = moduleNames(group.consequences, pathway);
  return (
    <li className="grid gap-1 py-3 text-small">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge set="Run limits" state={OUTCOME_STATE[group.outcome]} />
        <span className="font-medium text-text-primary">
          {moduleNames(group.causes, pathway).join(", ")}
        </span>
      </div>
      {group.causes.map((cause) => (
        <p key={cause.id} className="wrap-anywhere text-text-small-strong">
          {serviceText(cause.reason, pathway)}
        </p>
      ))}
      {fixes.map((fix) => (
        <p key={fix} className="wrap-anywhere text-text-primary">
          {fix}
        </p>
      ))}
      {also.length > 0 && (
        <p className="wrap-anywhere text-text-tertiary">Also affects: {also.join(", ")}</p>
      )}
    </li>
  );
}

function MissingList({
  groups,
  name,
  pathway,
}: {
  groups: readonly LimitGroup[];
  name: string;
  pathway: string;
}) {
  return (
    <ul aria-label={name} className="divide-y divide-border-hairline">
      {groups.map((group) => (
        <MissingRow key={group.key} group={group} pathway={pathway} />
      ))}
    </ul>
  );
}

/** What a review found: what is missing or limiting first, then what only needs checking. */
function MissingForModules({
  missing,
  pathway,
}: {
  missing: NonNullable<IntakeView["missing"]>;
  pathway: string;
}) {
  const lacking = missing.filter((group) => group.outcome !== "check");
  const toCheck = missing.filter((group) => group.outcome === "check");
  return (
    <div className="grid gap-2 sm:col-span-2">
      <h3 className="text-h4 font-medium">Missing for the modules</h3>
      {missing.length === 0 ? (
        <p className="text-small text-text-small-strong">
          Nothing was missing at your last review.
        </p>
      ) : (
        <>
          <p className="text-small text-text-small-strong">
            At your last review. Review the run again after adding files.
          </p>
          {lacking.length > 0 && (
            <MissingList groups={lacking} name="Missing for the modules" pathway={pathway} />
          )}
          {toCheck.length > 0 && (
            <>
              <h4 className="text-body font-medium">To check</h4>
              <MissingList groups={toCheck} name="To check" pathway={pathway} />
            </>
          )}
        </>
      )}
    </div>
  );
}

/** A control's label with "Required" said in words beside it, as the row editors do. */
function Labelled({
  text,
  required = true,
  children,
}: {
  text: string;
  required?: boolean;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="min-w-0 text-small font-medium text-text-primary">
          {text}
        </label>
        {required && (
          <span className="text-caption font-medium whitespace-nowrap text-text-small-strong">
            Required
          </span>
        )}
      </div>
      {children(id)}
    </>
  );
}

/**
 * After a file is removed focus goes to the next file's Remove, else the previous one's, else the
 * drop zone's file button, so it never falls to the page. Returns the handler to call on Remove.
 */
function useFocusAfterRemove(root: RefObject<HTMLDivElement | null>, count: number) {
  const pending = useRef<{ index: number; count: number } | undefined>(undefined);
  useEffect(() => {
    const at = pending.current;
    if (!at || count >= at.count) return;
    pending.current = undefined;
    const removes = root.current?.querySelectorAll<HTMLElement>("[data-remove]");
    const target =
      removes && removes.length > 0
        ? removes[Math.min(at.index, removes.length - 1)]
        : root.current?.querySelector<HTMLElement>("[data-dropzone] button");
    target?.focus();
  }, [count, root]);
  return (index: number) => {
    pending.current = { index, count };
  };
}

function OptionalPortfolios({ view }: { view: IntakeView }) {
  const [open, setOpen] = useState(false);
  const bodyRef = useDisclosureReveal(setOpen);
  const { comparison, standing } = view;
  const count = comparison.files.length;
  const standingProblem =
    standing.problem ||
    standing.listing?.some((entry) => entry.failure || entry.error) ||
    Object.values(standing.notes).some((note) => note?.alert);
  const comparisonProblem =
    comparison.fileProblem || problemOn(view.problem, "reference_portfolio");
  return (
    <Expanding
      open={open}
      onOpenChange={setOpen}
      className="min-w-0 rounded-ds-md border border-border-hairline sm:col-span-2"
      triggerClassName="min-h-11 w-full gap-3 rounded-ds-md px-4 py-2 font-normal hover:bg-surface-subtle focus-visible:-outline-offset-2"
      summary={
        <span className="grid min-w-0 flex-1 gap-0.5">
          <span className="text-body font-medium text-text-primary">Optional portfolios</span>{" "}
          <span className="text-small wrap-anywhere text-text-small-strong">
            {count > 0
              ? `${comparison.name.trim() || "Comparison portfolio"} · ${String(count)} ${count === 1 ? "file" : "files"} selected`
              : "Manage standing portfolios or add a comparison for this run."}
          </span>{" "}
          {standingProblem && (
            <span className="text-small text-warning-text">
              Check the standing portfolio details.{" "}
            </span>
          )}
          {comparisonProblem && (
            <span className="text-small text-warning-text">
              Check the comparison portfolio details.
            </span>
          )}
        </span>
      }
    >
      <div ref={bodyRef} className="grid gap-6 border-t border-border-hairline px-4 py-4">
        <StandingPortfolios view={standing} />
        <ComparisonPortfolio
          view={comparison}
          problem={view.problem}
          busy={view.busy !== undefined}
        />
      </div>
    </Expanding>
  );
}

export function DocumentFields({
  view,
  folderInput,
}: {
  view: IntakeView;
  folderInput: RefObject<HTMLInputElement | null>;
}) {
  const root = useRef<HTMLDivElement>(null);
  const removing = useFocusAfterRemove(root, view.documentRows.length);
  const hasDocumentRows = view.documentRows.length > 0;
  const legend = familyLegend(view);
  const refusedFrom = view.priorNote === FROM_REFUSAL;
  return (
    <>
      {refusedFrom && (
        <div className="grid gap-1 rounded-ds-lg border border-border-subtle bg-surface-card p-4 sm:col-span-2">
          <h2 className="text-small font-medium text-text-primary">Starting from an earlier run</h2>
          <p role="status" className="text-small text-text-secondary">
            {view.priorNote}
          </p>
        </div>
      )}
      <FileUpload.Root ref={root} className="sm:col-span-2">
        <FileUpload.DropZone
          inputLabel="Documents"
          hint={`Add ${SOURCE_TYPE_HINT}. Up to 50 MB per file.`}
          isDisabled={view.busy !== undefined}
          onDropFiles={view.addFiles}
          className="min-h-40 justify-center border border-dashed border-border-container bg-surface-subtle py-10 ring-0 [&_button]:min-h-8 max-[480px]:[&_button]:min-h-11 [&_div:has(>button)]:items-center"
        />
        {view.selectionProblem && (
          <p
            role="alert"
            className="rounded-ds-sm border border-error-edge bg-error-fill px-3 py-2 text-small text-error-text"
          >
            {view.selectionProblem}
          </p>
        )}
        <input
          ref={folderInput}
          className="sr-only"
          aria-label="Document folder"
          tabIndex={-1}
          type="file"
          multiple
          {...{ webkitdirectory: "" }}
          onChange={(event) => {
            view.addFiles(event.target.files);
            event.target.value = "";
          }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            color="secondary"
            className={TARGET}
            iconLeading={Folder}
            onPress={() => folderInput.current?.click()}
          >
            Choose a folder
          </Button>
          <Button
            color="action-subtle"
            className={TARGET}
            iconLeading={FileSearch02}
            aria-describedby={view.canRead ? undefined : DOCUMENTS_BLOCKER_ID}
            isDisabled={!view.canRead || view.busy !== undefined}
            onPress={view.inspectDocuments}
          >
            {view.busy === "documents" ? "Reading documents…" : "Inspect documents"}
          </Button>
          {view.canRead && (
            <p className="text-small text-text-tertiary">
              Optional. Continue reads the documents too.
            </p>
          )}
        </div>
        <p role="status" className="text-small text-text-small-strong empty:sr-only">
          {view.read && view.documentRows.length > 0 ? (
            <span key={view.inspections}>
              {documentsRead(view.shownDocs.length, view.ignored.size, unreadShown(view))}
            </span>
          ) : null}
        </p>
        <SectorRvBanner
          readiness={view.sectorRv}
          liveRun={!view.synthetic}
          caseKind={view.run.case_kind}
        />
        {legend.length > 0 && (
          <div aria-hidden="true">
            <Legend items={legend} />
          </div>
        )}
        {hasDocumentRows && (
          <FileUpload.List
            aria-label="Documents added"
            className="gap-0 divide-y divide-border-hairline"
          >
            {view.documentRows.map((row, index) => (
              <IntakeDocumentRow
                key={`${row.name}-${String(index)}`}
                row={row}
                view={view}
                onRemove={() => {
                  removing(index);
                  view.discardDocument(row.name, row.file);
                }}
              />
            ))}
          </FileUpload.List>
        )}
        {(!hasDocumentRows || !view.canRead) && (
          <p
            id={view.canRead ? undefined : DOCUMENTS_BLOCKER_ID}
            className="text-small text-text-small-strong"
          >
            {hasDocumentRows ? "Add at least one document to continue." : "No documents yet."}
          </p>
        )}
        {view.missing === undefined && view.documentRows.length > 0 && (
          // One quiet line, not a panel: the list above is the step's subject.
          <p className="text-small text-text-tertiary">
            Which modules each file serves is not reported before review.
          </p>
        )}
      </FileUpload.Root>
      <PublicFilings view={view.publicFilings} />
      <div className="grid gap-2 sm:col-span-2">
        <h3 className="text-h4 font-medium">Issuer and case date</h3>
        {view.copy && (
          <>
            <p className="text-small text-text-small-strong">{carriedIntro(view.copy.prior)}</p>
            <Button
              href={`/run/${encodeURIComponent(view.copy.run)}`}
              target="_blank"
              rel="noreferrer"
              aria-label="Open source run (opens in a new tab)"
              color="link-gray"
              size="sm"
              className={cx("w-fit", TARGET)}
            >
              Open source run
            </Button>
          </>
        )}
        {view.priorNote && !refusedFrom && (
          <p role="status" className="text-small text-text-small-strong">
            {view.priorNote}
          </p>
        )}
      </div>
      <div className="grid content-start gap-1.5">
        <Labelled text="Issuer name">
          {(id) => (
            <input
              id={id}
              className={FIELD}
              required
              placeholder="e.g. Northbridge Group plc"
              {...problemAttrs(view.problem, "issuer_name")}
              value={view.identity.issuer_name}
              onChange={(event) => {
                view.changeIdentity("issuer_name", event.target.value);
              }}
            />
          )}
        </Labelled>
        <FieldMessage problem={view.problem} field="issuer_name" />
      </div>
      <div className="grid content-start gap-1.5">
        <Labelled text={ISSUER_ID}>
          {(id) => (
            <input
              id={id}
              className={FIELD}
              required
              pattern="[a-z0-9][a-z0-9\-]{0,39}"
              maxLength={40}
              placeholder="e.g. northbridge-group-plc"
              {...problemAttrs(view.problem, "issuer_id")}
              value={view.issuerId}
              readOnly={!!view.copy}
              onChange={(event) => {
                view.changeIssuerId(event.target.value);
              }}
            />
          )}
        </Labelled>
        <FieldMessage problem={view.problem} field="issuer_id" />
        {view.problem?.field === "issuer_id" && view.problem.offer && (
          <div>
            <Button
              color="secondary"
              size="sm"
              className={TARGET}
              onPress={() => {
                view.useIssuerId(view.problem?.offer ?? "");
              }}
            >
              {`Use ${view.problem.offer}`}
            </Button>
          </div>
        )}
        {problemOn(view.problem, "issuer_id") === undefined && (
          <p className="text-small text-text-small-strong">
            Letters a–z, digits and hyphens, up to 40 characters.
          </p>
        )}
        {view.issuerNotice && (
          <p className="text-small text-text-small-strong">{view.issuerNotice}</p>
        )}
      </div>
      <div className="grid content-start gap-1.5">
        <Labelled text="As-of date">
          {(id) => (
            <input
              id={id}
              className={FIELD}
              type="date"
              required
              {...problemAttrs(view.problem, "as_of")}
              value={view.run.as_of}
              onChange={(event) => {
                view.changeRun("as_of", event.target.value);
              }}
            />
          )}
        </Labelled>
        <FieldMessage problem={view.problem} field="as_of" />
      </div>
      {view.signedIn ? (
        view.submittedBy ? (
          <p className="text-small text-text-small-strong">{`Your analyst name: ${view.submittedBy}`}</p>
        ) : (
          <AnalystNameGapNote problem={view.problem} />
        )
      ) : (
        <div className="grid gap-1.5">
          <Labelled text="Your name">
            {(id) => (
              <input
                id={id}
                className={FIELD}
                required
                maxLength={80}
                autoComplete="off"
                placeholder="Eric G"
                {...problemAttrs(view.problem, "submitted_by")}
                aria-describedby={
                  problemOn(view.problem, "submitted_by") !== undefined
                    ? "error-submitted_by run-analyst-name"
                    : "run-analyst-name"
                }
                value={view.submittedBy}
                onChange={(event) => {
                  view.changeSubmittedBy(event.target.value);
                }}
              />
            )}
          </Labelled>
          <FieldMessage problem={view.problem} field="submitted_by" />
          <p id="run-analyst-name" className="text-small text-text-tertiary">
            First name and initial, such as Eric G. Use two initials, such as Eric MG, if a
            colleague has a similar name. Shown on Run activity and in Teams.
          </p>
        </div>
      )}
      <div className="[&_select]:min-h-8 max-[480px]:[&_select]:min-h-11">
        <SelectField
          title={ISSUE_CLASSIFICATION}
          value={view.identity.issue_classification ?? ""}
          choices={{ "": "Choose classification", ...ISSUE_CLASSES }}
          onChange={(value) => {
            view.changeIdentity("issue_classification", value);
          }}
        />
      </div>
      {view.copy ? (
        <Button
          color="secondary"
          className={TARGET}
          isDisabled={Boolean(view.publicFilings.working)}
          onPress={view.resetIssuer}
        >
          This is a different issuer
        </Button>
      ) : (
        <Button
          color="secondary"
          className={TARGET}
          isDisabled={Boolean(view.publicFilings.working)}
          onPress={view.carryLatest}
        >
          Use inputs from latest run
        </Button>
      )}
      {view.missing !== undefined && (
        <MissingForModules missing={view.missing} pathway={view.run.pathway} />
      )}
      {view.newsPack && <NewsPackPanel controller={view.newsPack} />}
      <OptionalPortfolios view={view} />
    </>
  );
}

/** The analyst-name slot of a signed-in profile with no name: a warning, announced, that Review run points at. */
function AnalystNameGapNote({ problem }: { problem: IntakeView["problem"] }) {
  // The slot is drawn whenever Review run has refused on it, so the focus has somewhere to land.
  const sentence = useAnalystNameGap() || problemOn(problem, "submitted_by");
  if (!sentence) return null;
  // The restart flag is drawn as code on one line: a wrapped flag reads as two.
  const [before, after] = sentence.split(LOCAL_FLAG);
  return (
    <div className="grid gap-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-small font-medium text-text-primary">Your name</span>
        <span className="text-caption font-medium whitespace-nowrap text-text-small-strong">
          Required
        </span>
      </div>
      <p
        role="alert"
        tabIndex={-1}
        data-field="submitted_by"
        className="text-small text-warning-text"
      >
        {after === undefined ? (
          sentence
        ) : (
          <>
            {before}
            <code className="font-mono whitespace-nowrap">{LOCAL_FLAG}</code>
            {after}
          </>
        )}
      </p>
    </div>
  );
}
