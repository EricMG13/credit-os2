import { ChevronDown, ChevronRight } from "@untitledui/icons";
import { useMemo } from "react";
import {
  Button,
  Header,
  Menu,
  MenuItem,
  MenuSection,
  MenuTrigger,
  Popover,
  SubmenuTrigger,
} from "react-aria-components";
import { periodLabel } from "@/utils/periodLabel";
import { reportDate } from "../issuerEntry";
import {
  reportPath,
  runPathway,
  type CatalogueRun,
  type PublishedChanges,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import { RunToggle, splitRunChoices, type RunChoice } from "./RunToggle";

type ModelCallStart = {
  started: string;
  time: number;
  instant: bigint;
  attempt: number | null;
};

const modelCallStart = (started: string | null, attempt: number | null): ModelCallStart | null => {
  if (
    !started ||
    !/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/u.test(
      started,
    ) ||
    !reportDate(started.slice(0, 10))
  )
    return null;
  const time = Date.parse(started);
  if (!Number.isFinite(time)) return null;
  const fraction = /\.(\d+)/u.exec(started)?.[1] ?? "";
  const subMillisecond = BigInt(fraction.slice(3, 9).padEnd(6, "0"));
  return { started, time, instant: BigInt(time) * 1_000_000n + subMillisecond, attempt };
};

/** The earliest retained model-call receipt, not the run or module start time. */
function firstModelCallStart(record: {
  history?: PublishedRun["history"];
  evidence?: { record?: { calls?: PublishedRun["evidence"]["record"]["calls"] } };
}): ModelCallStart | null {
  const calls = record.evidence?.record?.calls ?? [];
  let earliest: ModelCallStart | null = null;
  for (const { started, attempt } of calls) {
    const candidate = modelCallStart(started, attempt);
    if (candidate && (!earliest || candidate.instant < earliest.instant)) earliest = candidate;
  }
  if (earliest) return earliest;
  const projected = record.history?.firstModelCall;
  return projected ? modelCallStart(projected.started, projected.attempt) : null;
}

/** Use the published issuer key, never the display name, to group the issuer's runs. */
function orderedIssuerRuns(snapshot: Snapshot, run: PublishedRun) {
  const entries = Object.entries(snapshot.workspace.runs);
  const countByFolder = new Map<string, number>();
  for (const [, { folder }] of entries)
    countByFolder.set(folder, (countByFolder.get(folder) ?? 0) + 1);
  const byFolder = new Map(snapshot.catalogue.real.map((item) => [item.id, item]));
  const records = entries.flatMap(([key, record]) => {
    if (countByFolder.get(record.folder) !== 1) return [];
    if (record !== run && (!run.issuerKey || record.issuerKey !== run.issuerKey)) return [];
    return [
      {
        key,
        record,
        catalogue: byFolder.get(record.folder),
        callStart: firstModelCallStart(record),
      },
    ];
  });
  return records.sort((a, b) => {
    const date = (b.record.asOf ?? "").localeCompare(a.record.asOf ?? "");
    if (date) return date;
    const { callStart: aStart } = a;
    const { callStart: bStart } = b;
    const folder = () => b.record.folder.localeCompare(a.record.folder);
    if (aStart && bStart) {
      const time = aStart.instant === bStart.instant ? 0 : aStart.instant > bStart.instant ? -1 : 1;
      return time || folder();
    }
    if (aStart) return -1;
    if (bStart) return 1;
    return folder();
  });
}

const runLabel = (pathway: string, date: string) =>
  [pathway.replace(/ credit assessment$/u, "") || "Credit report", date]
    .filter(Boolean)
    .join(" · ");

function modelCallLabel({ attempt, started, time }: ModelCallStart) {
  const attemptLabel = attempt === null ? "" : ` · attempt ${String(attempt)}`;
  // Keep the written fractional seconds when converting the clock and date to UTC.
  const second = new Date(time)
    .toISOString()
    .replace(/\.\d{3}Z$/u, "")
    .replace("T", " ");
  const fraction = /\.\d+/u.exec(started)?.[0] ?? "";
  return `First model call${attemptLabel} · ${second}${fraction} UTC`;
}

/** Assign fallback entry numbers in History order, before choosing which links fit inline. */
export function issuerRuns(snapshot: Snapshot, run: PublishedRun) {
  const labelCounts = new Map<string, number>();
  const receiptCounts = new Map<string, number>();
  const rows = orderedIssuerRuns(snapshot, run).map((row) => {
    const { record, catalogue, callStart } = row;
    const pathway = runPathway(record, catalogue) || "Credit report";
    const asOf = record.asOf ? reportDate(record.asOf) : "";
    const date = asOf ? periodLabel(asOf, { kind: "as-of" }) : "As-of date not recorded";
    const label = runLabel(pathway, date);
    const receipt = JSON.stringify([label, callStart?.instant.toString(), callStart?.attempt]);
    labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1);
    receiptCounts.set(receipt, (receiptCounts.get(receipt) ?? 0) + 1);
    return { ...row, pathway, date, label, receipt };
  });

  const positions = new Map<string, number>();
  return rows.map(({ receipt, ...row }) => {
    const { callStart, label } = row;
    const call = callStart ? modelCallLabel(callStart) : "First model-call time unavailable";
    if (labelCounts.get(label) === 1) return { ...row, call, entry: "", identity: "" };

    const position = (positions.get(label) ?? 0) + 1;
    positions.set(label, position);
    const entry = !callStart || receiptCounts.get(receipt) !== 1 ? `Entry ${String(position)}` : "";
    const identity = entry ? `${entry} · ${call}` : call;
    return { ...row, call, entry, identity };
  });
}

function runChoices(snapshot: Snapshot, run: PublishedRun): RunChoice[] {
  return issuerRuns(snapshot, run).map(({ key, record, pathway, date, label, identity }) => {
    const publication = snapshot.preview ? "Test preview" : "Finished";
    const state = record === run ? `${publication} · This run` : publication;
    return {
      key,
      folder: record.folder,
      href: `${reportPath(record.folder)}#overview`,
      label,
      accessibleLabel: [pathway, date, state, identity].filter(Boolean).join(", "),
      pathway,
      date,
      state,
      identity,
    };
  });
}

function runMenuItems(choices: RunChoice[], comparing = false) {
  return choices.map(({ key, href, pathway, date, state, identity, accessibleLabel }) => (
    <MenuItem
      key={key}
      href={comparing ? "#changes" : href}
      aria-label={accessibleLabel}
      textValue={[pathway, date, identity].filter(Boolean).join(" ")}
      className="cs-run-option"
    >
      <span className="min-w-0 wrap-anywhere">{pathway}</span>
      <span className="cs-run-choice-date">{date}</span>
      <span className="cs-run-choice-state wrap-anywhere">
        {identity ? `${state} · ${identity}` : state}
      </span>
    </MenuItem>
  ));
}

/** Compare against the prior named by this report’s published Changes. */
export function RunSwitcher({
  snapshot,
  run,
  catalogue,
  change,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  catalogue: CatalogueRun | undefined;
  change: PublishedChanges | null | undefined;
}) {
  const choices = useMemo(() => runChoices(snapshot, run), [snapshot, run]);
  const prior = change?.problem ? undefined : change?.pack?.prior?.run;
  const comparisons = choices.filter(({ folder }) => folder === prior);
  const { visible, overflow } = splitRunChoices(choices, run.folder);
  const month = run.asOf && reportDate(run.asOf) ? periodLabel(run.asOf) : "";
  const current = choices.find(({ folder }) => folder === run.folder);
  const triggerLabel = current?.identity
    ? `${current.label} · ${current.identity}`
    : runLabel(runPathway(run, catalogue), month);
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      {visible.length ? (
        <RunToggle choices={visible} current={run.folder} />
      ) : (
        <span className="text-small font-semibold text-text-primary">{triggerLabel}</span>
      )}
      <MenuTrigger>
        <Button className="cs-run-picker" aria-label={`Switch run: ${triggerLabel}`}>
          <span>Switch run</span>
          <ChevronDown aria-hidden className="size-4 shrink-0" />
        </Button>
        <Popover placement="bottom start" className="cs-run-popover">
          <Menu aria-label="Switch run" className="cs-run-menu">
            {overflow.length > 0 && (
              <MenuSection>
                <Header className="cs-run-menu-heading">Published runs</Header>
                {runMenuItems(overflow)}
              </MenuSection>
            )}
            <MenuSection
              className={overflow.length ? "cs-run-menu-actions" : undefined}
              aria-label="Run actions"
            >
              {comparisons.length > 0 && (
                <SubmenuTrigger>
                  <MenuItem className="cs-run-option cs-run-option-action">
                    Compare with…
                    <ChevronRight aria-hidden className="size-4" />
                  </MenuItem>
                  <Popover className="cs-run-popover">
                    <Menu aria-label="Compare with" className="cs-run-menu">
                      {runMenuItems(comparisons, true)}
                    </Menu>
                  </Popover>
                </SubmenuTrigger>
              )}
              <MenuItem href="#history" className="cs-run-option cs-run-option-action">
                All runs of this issuer
              </MenuItem>
            </MenuSection>
          </Menu>
        </Popover>
      </MenuTrigger>
    </div>
  );
}
