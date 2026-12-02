import { useId, useState } from "react";
import { StatusChip, type PastelRole } from "@/components/kit/StatusChip";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { moduleName } from "../../api";
import { GapPattern } from "../overview/figureParts";
import { PublishedSource } from "../PublishedTrace";
import {
  gapCounts,
  readGaps,
  registerGapRows,
  wroteGapSource,
  type GapReaderSeverity,
  type RegisterGapRow,
} from "../gapReader";
import { slotSections } from "./foundation/financialSlots";

import { GapChip } from "./kit/marks/GapSlot";
import { svgId } from "./kit/marks/text";
import { IN_EVIDENCE } from "./kit/reader";
import { slotPassages } from "./kit/slotContent";
import { CardFigureTile, CardGapTile, LeadTile, MapTile, TableRegion, Trace } from "./parts";
import { drawsNothing, leadHref, mapOf } from "./read";
import type { Lead, LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import {
  clearance,
  clearanceGap,
  gapRegister,
  issues,
  moduleIntegrity,
  SUPPORT_MAP,
  saidText,
  type Issue,
  type Issues,
  type Said,
  type Severity,
  type Shape,
} from "./validationData";

/** A status as a shape: the word always sits beside it. */
function StatusMark({ shape, size = 16 }: { shape: Shape; size?: number }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      aria-hidden="true"
      data-shape={shape}
      className="flex-none"
    >
      {shape === "filled" && <circle cx="8" cy="8" r="6.5" className="fill-chart-1" />}
      {shape === "half" && (
        <>
          <circle
            cx="8"
            cy="8"
            r="6"
            strokeWidth="1.5"
            className="fill-surface-card stroke-chart-1"
          />
          <path d="M8 2a6 6 0 0 0 0 12z" className="fill-chart-1" />
        </>
      )}
      {shape === "slash" && (
        <>
          <circle
            cx="8"
            cy="8"
            r="6"
            strokeWidth="1.5"
            className="fill-surface-card stroke-chart-1"
          />
          <line
            x1="3.8"
            y1="12.2"
            x2="12.2"
            y2="3.8"
            strokeWidth="1.5"
            className="stroke-chart-1"
          />
        </>
      )}
      {shape === "ring" && (
        <circle
          cx="8"
          cy="8"
          r="6"
          strokeWidth="1.5"
          className="fill-surface-card stroke-chart-3"
        />
      )}
    </svg>
  );
}

function inkOf(severity: Severity) {
  if (!severity.stated) return "gap";
  if (!severity.known) return "neutral";
  return ({ Critical: "critical", Material: "material", Minor: "minor" } as const)[
    severity.level ?? "Critical"
  ];
}

const FILL = {
  critical: "fill-warning-mark stroke-text-primary",
  material: "fill-warning-fill stroke-warning-mark",
  minor: "fill-chart-3 stroke-chart-3",
  neutral: "fill-surface-card stroke-chart-3",
} as const;

const KIND_WORD = {
  gap: "Gap",
  contradiction: "Contradiction",
  disposition: "Disposition",
} as const;
const CLEARANCE_UNREAD = "This page could not read a clearance status.";
const REMEDIATION = "Remediation";

/** One issue's mark: a circle for a gap, a square for a contradiction, inked by its severity word. */
function IssueMark({
  kind,
  severity,
  counted = true,
}: {
  kind: Exclude<Issue["kind"], "disposition">;
  severity: Severity;
  /** The mark of a row in the issues list (tests read `data-pip`); the remediation list's is decoration. */
  counted?: boolean;
}) {
  const hatch = svgId(useId(), "mark");
  const ink = inkOf(severity);
  const props = {
    "data-pip": counted ? kind : undefined,
    "data-severity": severity.word,
    strokeWidth: 2,
    className: ink === "gap" ? "stroke-border-gap" : FILL[ink],
    fill: ink === "gap" ? `url(#${hatch})` : undefined,
  };
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" className="mt-1 flex-none">
      <defs>
        <GapPattern id={hatch} />
      </defs>
      {kind === "gap" ? (
        <circle cx="8" cy="8" r="7" {...props} />
      ) : (
        <rect x="1" y="1" width="14" height="14" rx="2" {...props} />
      )}
    </svg>
  );
}

/** A cell of an issue as words: its text, the stated gap, or the in-Evidence sentence. */
function issueWords(value: Said) {
  return saidText(value) || null;
}

function registerNote(name: string, state: string) {
  if (state === "absent" || state === "unreadable")
    return `This page could not read a list of ${name}.`;
  if (state === "duplicate")
    return `This page found more than one list of ${name} and read none of them.`;
  return null;
}

function placeholderNote(placeholders: Issues["placeholders"]) {
  return placeholders.length
    ? ` It reads: ${placeholders.map(({ reason }) => reason).join("; ")}.`
    : "";
}

type RegisterNote = { label: string; reason: string; line?: number };

function registerNotes({ gaps, contradictions, placeholders, mapped }: Issues): RegisterNote[] {
  const why = placeholderNote(placeholders);
  const gapLine =
    gaps.state === "unreadable"
      ? gaps.line
      : gaps.state === "absent"
        ? placeholders[0]?.line
        : undefined;
  if (gaps.state === "absent" && contradictions.state === "absent" && !mapped)
    return [
      {
        label: "Issue registers",
        reason: `This page could not read a list of gaps or contradictions.${why}`,
        line: gapLine,
      },
    ];

  const notes: RegisterNote[] = [];
  const missingGaps = registerNote("gaps", gaps.state);
  if (missingGaps)
    notes.push({ label: "Gap register", reason: `${missingGaps}${why}`, line: gapLine });
  const missingContradictions = registerNote("contradictions", contradictions.state);
  if (missingContradictions && !(mapped && contradictions.state === "absent")) {
    notes.push({
      label: "Contradiction register",
      reason: missingContradictions,
      line: contradictions.state === "unreadable" ? contradictions.line : undefined,
    });
  }
  return notes;
}

function emptyRegisters({ gaps, contradictions, total }: Issues) {
  if (total > 0) return null;
  if (gaps.state === "none" && contradictions.state === "none") return "No issues are listed.";
  if (gaps.state === "none") return "No gaps are listed.";
  return contradictions.state === "none" ? "No contradictions are listed." : null;
}

/** The review's register rows in the order each severity or disposition first appears. */
function IssueList({
  found,
  notes,
  href,
}: {
  found: Issues;
  notes: RegisterNote[];
  href: ReturnType<typeof leadHref>;
}) {
  const empty = emptyRegisters(found);
  return (
    <div className="flex flex-col gap-3">
      {empty && <p className="text-small text-text-small-strong">{empty}</p>}
      {found.groups.length > 0 && (
        <ul className="flex flex-col gap-4" aria-label="Issues and dispositions">
          {found.groups.map((group) => (
            <li
              key={group.severity.word}
              data-group={group.severity.word}
              className="flex min-w-0 flex-col gap-2"
            >
              <p className="text-small font-medium text-text-primary wrap-anywhere">
                {group.severity.word}
              </p>
              <ul className="flex min-w-0 flex-col gap-2.5">
                {group.issues.map((issue) => (
                  <li
                    key={`${issue.kind}-${String(issue.line)}`}
                    data-issue={issue.kind === "disposition" ? undefined : issue.kind}
                    data-disposition={issue.kind === "disposition" ? "" : undefined}
                    className="flex min-w-0 items-start gap-3"
                  >
                    {issue.kind !== "disposition" && (
                      <IssueMark kind={issue.kind} severity={issue.severity} />
                    )}
                    <div className="flex min-w-0 max-w-[72ch] flex-1 flex-col gap-0.5">
                      <p className="text-small text-text-primary text-pretty wrap-anywhere">
                        <span className="text-caption font-medium text-text-tertiary">
                          {`${KIND_WORD[issue.kind]} · `}
                        </span>
                        {issueWords(issue.text) ?? "Not stated"}
                      </p>
                      {issueWords(issue.why) && (
                        <p className="text-caption text-text-small-strong text-pretty wrap-anywhere">
                          {issueWords(issue.why)}
                        </p>
                      )}
                    </div>
                    <Trace
                      href={href(issue.line)}
                      name={issueWords(issue.text) ?? KIND_WORD[issue.kind]}
                    />
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
      {notes.map(({ label, reason }) => (
        <GapChip key={label} reason={reason} />
      ))}
    </div>
  );
}

type ClearanceRow = {
  label: string;
  value: string | null;
  line?: number;
  reason?: string;
  source?: string;
};

const CLEARANCE_TABLE = "Clearance status, issues and module integrity";
/** O-7: all four severities, always drawn once a gap source was read; a zero is drawn as 0. */
const COUNTED: readonly GapReaderSeverity[] = ["Critical", "Material", "Minor", "Scope limit"];
const SEVERITY_ROLE: Record<GapReaderSeverity, PastelRole> = {
  Critical: "red",
  Material: "amber",
  Minor: "grey",
  "Scope limit": "grey",
};
const STATUS_ROLE: Record<Shape, PastelRole | null> = {
  filled: "green",
  half: "amber",
  slash: "red",
  ring: null,
};

/** The severity, kind and written subject, with the register row's source. */
const issueRows = (found: Issues): ClearanceRow[] =>
  found.groups.flatMap((group) =>
    group.issues.map((issue) => {
      const subject = issueWords(issue.text);
      return {
        label: group.severity.word,
        value: `${KIND_WORD[issue.kind]}: ${subject ?? "Not stated"}`,
        line: issue.line,
        source: subject ?? KIND_WORD[issue.kind],
      };
    }),
  );

function clearanceTable(rows: ClearanceRow[], href: ReturnType<typeof leadHref>) {
  const head = ["Item", "Value"];
  return {
    // FigureTile keeps the same switch and source pane. Its table variant adds each row's trace.
    table: {
      caption: CLEARANCE_TABLE,
      headers: head,
      rows: rows.map(({ label, value }) => [label, value ?? "–"]),
    },
    wrapTable: () => (
      <TableRegion
        label={CLEARANCE_TABLE}
        table={{
          head,
          endHeading: "Source",
          rows: rows.map(({ label, value, line, source, reason }) => ({
            label,
            cells: [value],
            end: reason ? (
              <PublishedSource
                href={href(line)}
                name={source ?? label}
                context={{ heading: label, statement: "", details: [], notes: { gaps: [reason] } }}
              >
                View source
              </PublishedSource>
            ) : line === undefined ? undefined : (
              <Trace href={href(line)} name={source ?? label} />
            ),
          })),
        }}
      />
    ),
  };
}

function clearanceSlot(props: LeadProps): ModuleSlotContent {
  const { entry } = props;
  const reading = clearance(entry);
  const verdict = reading?.source === "verdict" ? reading : null;
  const gap = verdict ? null : clearanceGap(entry);
  const found = issues(entry);
  const notes = registerNotes(found);
  const integrity = moduleIntegrity(entry);
  // The counts are the gap reader's rows by severity. A module that wrote no gap source has no
  // count (missing is not zero); a count the module wrote is never drawn.
  const gapRows = wroteGapSource(entry) ? readGaps([entry]) : null;
  const read = gapRows ? gapCounts(gapRows) : null;
  const counts = read
    ? COUNTED.map((severity) => ({ severity, value: String(read[severity]) }))
    : [];
  const href = leadHref(props);
  const statusReason = gap?.reason ?? CLEARANCE_UNREAD;
  const details = [
    { label: "Evaluated set", detail: verdict?.evaluated },
    { label: "Not evaluated", detail: verdict?.notEvaluated },
    { label: "Scope", detail: verdict?.limit },
  ].flatMap(({ label, detail }) =>
    detail ? [{ label, value: detail.text, line: detail.line }] : [],
  );
  const rows: ClearanceRow[] = [
    verdict?.status
      ? {
          label: "Status",
          value: [verdict.status, verdict.scope].filter(Boolean).join(" "),
          line: verdict.line,
        }
      : { label: "Status", value: null, reason: statusReason, line: gap?.line },
    ...details,
    ...(verdict?.after
      ? [{ label: "Clearance note", value: verdict.after.text, line: verdict.after.line }]
      : []),
    ...notes.map((note) => ({ ...note, value: null })),
    ...(found.gaps.state === "none"
      ? [{ label: "Gap register", value: "No gaps are listed.", line: found.gaps.line }]
      : []),
    ...(found.contradictions.state === "none"
      ? [
          {
            label: "Contradiction register",
            value: "No contradictions are listed.",
            line: found.contradictions.line,
          },
        ]
      : []),
    ...counts.map(({ severity, value }) => ({ label: severity, value })),
    ...issueRows(found),
    ...(integrity?.map(({ name, result, line }) => ({ label: name, value: result, line })) ?? []),
  ];
  const table =
    verdict || found.total > 0 || counts.length > 0 || integrity
      ? clearanceTable(rows, href)
      : undefined;
  const registerLines = [found.gaps, found.contradictions].flatMap((register) =>
    "line" in register ? [register.line] : [],
  );
  return {
    presentation: "tile",
    indicator: verdict && !notes.length ? undefined : "gap",
    sectionLines: slotSections(entry, [
      verdict?.line,
      gap?.line,
      ...registerLines,
      ...(integrity?.map(({ line }) => line) ?? []),
    ]),
    content: (
      <CardFigureTile
        props={props}
        span={12}
        label="Clearance"
        kicker={moduleName(entry.output.module, props.run.pathway)}
        title="Clearance"
        line={verdict?.line ?? gap?.line ?? found.placeholders[0]?.line}
        source="the clearance status"
        {...table}
      >
        <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <div className="w-full min-w-0">
            {verdict ? (
              <ClearanceStatus verdict={verdict} href={href} />
            ) : (
              <GapChip reason={statusReason} />
            )}
          </div>
          {gapRows && read && <SeverityChips rows={registerGapRows(gapRows)} counts={read} />}
        </div>
        <IssueList found={found} notes={notes} href={href} />
        {integrity && (
          <div className="flex flex-col gap-2 border-t border-border-hairline pt-4">
            <h4 className="text-small font-medium text-text-primary">Module by module</h4>
            <ul className="flex flex-wrap gap-2">
              {integrity.map((item) => (
                <li
                  key={item.line}
                  className="flex min-h-8 min-w-0 items-center gap-2 rounded-ds-sm bg-surface-subtle px-3 py-1 text-caption text-text-small-strong"
                  data-module-result={item.result}
                >
                  <StatusMark shape={item.shape} />
                  <span className="min-w-0 wrap-anywhere">
                    <span className="font-medium text-text-primary">{item.name}</span> ·{" "}
                    {item.result}
                    {item.head ? ` (${item.head})` : ""}
                  </span>
                  <Trace href={href(item.line)} name={`${item.name} integrity`} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardFigureTile>
    ),
  };
}

/** O-7 chips: the gap reader's count by severity; pressing one opens the pane on that severity's gaps. */
function SeverityChips({
  rows,
  counts,
}: {
  rows: readonly RegisterGapRow[];
  counts: Record<GapReaderSeverity, number>;
}) {
  const [open, setOpen] = useState<GapReaderSeverity | null>(null);
  const shown = open === null ? [] : rows.filter(({ severity }) => severity === open);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2" aria-label="Gaps by severity" role="group">
        {COUNTED.map((severity) => (
          // The kit's pressable chip is 24 px tall; the button around the plain chip is the 32 px target.
          <button
            key={severity}
            type="button"
            className="inline-flex min-h-8 cursor-pointer items-center rounded-ds-full outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
            onClick={() => {
              setOpen(severity);
            }}
          >
            <StatusChip role={SEVERITY_ROLE[severity]} count={counts[severity]}>
              {severity}
            </StatusChip>
          </button>
        ))}
      </div>
      {open !== null && (
        <TraceDrawer
          trace={{
            ...localTrace(`${open} gaps`, { gaps: shown.map(({ reason }) => reason) }),
            statement: shown.length ? "" : `No ${open} gaps are listed.`,
          }}
          isOpen
          onClose={() => {
            setOpen(null);
          }}
        />
      )}
    </>
  );
}

function ClearanceStatus({
  verdict,
  href,
}: {
  verdict: NonNullable<ReturnType<typeof clearance>>;
  href: ReturnType<typeof leadHref>;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        {verdict.status && (
          <span data-clearance={verdict.status} className="shrink-0">
            <StatusChip role={verdict.shape ? STATUS_ROLE[verdict.shape] : null}>
              {verdict.status}
            </StatusChip>
          </span>
        )}
        {verdict.scope && (
          <p className="min-w-0 basis-60 flex-1 text-caption text-text-tertiary">{verdict.scope}</p>
        )}
      </div>
      {verdict.evaluated && (
        <p className="text-caption text-text-small-strong wrap-anywhere">
          Evaluated set: {verdict.evaluated.text}
        </p>
      )}
      {verdict.notEvaluated && (
        <p className="text-caption text-text-small-strong wrap-anywhere">
          Not evaluated: {verdict.notEvaluated.text}
        </p>
      )}
      {verdict.limit && (
        <p className="text-caption text-text-small-strong text-pretty wrap-anywhere">
          {verdict.limit.text}
        </p>
      )}
      {verdict.after && (
        <div className="flex max-w-[72ch] items-start gap-3">
          <p className="min-w-0 text-small text-text-small-strong text-pretty wrap-anywhere">
            {verdict.after.text}
          </p>
          <Trace href={href(verdict.after.line)} name="the clearance note" />
        </div>
      )}
    </div>
  );
}

function remediationSlot(props: LeadProps): ModuleSlotContent {
  const { entry } = props;
  const { gaps, placeholders } = gapRegister(entry);
  const title = REMEDIATION;
  if (gaps.state === "rows")
    return {
      presentation: "tile",
      sectionLines: slotSections(entry, [gaps.line]),
      content: <RemediationTile lead={props} line={gaps.line} list={gaps.issues} />,
    };
  if (gaps.state === "none")
    return {
      presentation: "tile",
      sectionLines: slotSections(entry, [gaps.line]),
      content: (
        <LeadTile
          span={12}
          label={title}
          title={title}
          trace={<Trace href={leadHref(props)(gaps.line)} name="the gap action register" />}
          className="cs-mod-card"
        >
          <p className="text-small text-text-small-strong">No gap actions are listed.</p>
        </LeadTile>
      ),
    };

  const reason =
    gaps.state === "duplicate"
      ? "This page found more than one list of gap actions and read none of them."
      : `This page could not read the actions for the gaps.${placeholderNote(placeholders)}`;
  const line = gaps.state === "unreadable" ? gaps.line : placeholders[0]?.line;
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: slotSections(entry, [gaps.state === "unreadable" ? gaps.line : undefined]),
    content:
      line === undefined ? (
        <CardGapTile span={12} label={title} kicker={title}>
          {reason}
        </CardGapTile>
      ) : (
        <CardFigureTile
          props={props}
          span={12}
          label={title}
          kicker={moduleName(entry.output.module, props.run.pathway)}
          title={title}
          line={line}
          source="the gap action register"
        >
          <GapChip reason={reason} />
        </CardFigureTile>
      ),
  };
}

function RemediationTile({ lead, line, list }: { lead: LeadProps; line: number; list: Issue[] }) {
  const href = leadHref(lead);
  return (
    <CardFigureTile
      props={lead}
      span={12}
      label={REMEDIATION}
      kicker={moduleName(lead.entry.output.module, lead.run.pathway)}
      title={REMEDIATION}
      line={line}
      source="the remediation list"
      table={{
        caption: "Remediation actions, in the order stated",
        headers: ["Severity", "Action", "Affects"],
        rows: list.map((issue) => [
          issue.severity.word,
          issue.action ? saidText(issue.action) : "",
          issue.affected === "evidence" ? IN_EVIDENCE : (issue.affected ?? []).join(", "),
        ]),
      }}
    >
      <ol className="flex min-w-0 flex-col gap-3">
        {list.map((issue) => (
          <li
            key={issue.line}
            className="flex min-w-0 gap-3"
            data-severity={issue.severity.word}
            data-action-line={issue.line}
          >
            {issue.kind !== "disposition" && (
              <IssueMark kind="gap" severity={issue.severity} counted={false} />
            )}
            <div className="flex min-w-0 max-w-[72ch] flex-1 flex-col gap-0.5">
              <p className="text-caption font-medium text-text-tertiary wrap-anywhere">
                {issue.severity.word}
              </p>
              {issue.action?.kind === "text" ? (
                <p className="text-small text-text-primary text-pretty wrap-anywhere">
                  {issue.action.text}
                </p>
              ) : (
                <p className="text-small text-gap-text text-pretty wrap-anywhere">
                  {issue.action?.kind === "gap"
                    ? saidText(issue.action).replace(/^Not supplied\b/, "Action not supplied")
                    : issue.action?.kind === "evidence"
                      ? IN_EVIDENCE
                      : "This page could not read an action for this gap."}
                </p>
              )}
              {Array.isArray(issue.affected) && issue.affected.length > 0 && (
                <p className="text-caption text-text-small-strong wrap-anywhere">
                  Affects: {issue.affected.join(", ")}
                </p>
              )}
            </div>
            <Trace
              href={href(issue.line)}
              name={`remediation of ${issueWords(issue.text) ?? "this item"}`}
            />
          </li>
        ))}
      </ol>
    </CardFigureTile>
  );
}

const MAP_TITLE = "Support and contradiction map";

function supportMapSlot(lead: LeadProps): ModuleSlotContent | null {
  const map = mapOf(lead.entry, SUPPORT_MAP);
  if (map.state === "absent") return slotPassages(lead, [`map: ${SUPPORT_MAP}`]);
  return {
    presentation: "tile",
    indicator: map.state === "gap" ? "gap" : undefined,
    sectionLines: slotSections(lead.entry, [map.line]),
    content: (
      <MapTile
        map={map}
        span={12}
        label={MAP_TITLE}
        title={MAP_TITLE}
        href={leadHref(lead)}
        absent="No support or contradiction relationships were supplied."
        typeColours
      />
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  { id: "clearance", size: "list", label: "Clearance", title: "Clearance", read: clearanceSlot },
  {
    id: "remediation",
    size: "table",
    label: REMEDIATION,
    title: REMEDIATION,
    read: remediationSlot,
  },
  {
    id: "support-map",
    size: "chart",
    label: "Support map",
    title: MAP_TITLE,
    read: supportMapSlot,
  },
  {
    id: "findings",
    size: "prose",
    label: "Findings",
    title: "Findings",
    read: (lead) =>
      slotPassages(lead, [
        "key findings",
        "contrary evidence",
        "contrary evidence and what would change the view",
      ]),
  },
];

export const ClearanceLead: Lead = () => null;
ClearanceLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
