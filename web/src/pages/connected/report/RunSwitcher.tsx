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

export type ModelCallStart = {
  started: string;
  time: number;
  instant: bigint;
  attempt: number | null;
};

const modelCallStart = (started: string | null, attempt: number | null): ModelCallStart | null => {
  if (
    !started ||
    !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/u.test(started)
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
export function issuerRuns(snapshot: Snapshot, run: PublishedRun) {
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

function runChoices(snapshot: Snapshot, run: PublishedRun): RunChoice[] {
  return issuerRuns(snapshot, run).map(({ key, record, catalogue }) => {
    const pathway = runPathway(record, catalogue) || "Credit report";
    const asOf = record.asOf ? reportDate(record.asOf) : "";
    const date = asOf ? periodLabel(asOf, { kind: "as-of" }) : "As-of date not recorded";
    const publication = snapshot.preview ? "Test preview" : "Finished";
    const state = record === run ? `${publication} · This run` : publication;
    return {
      key,
      folder: record.folder,
      href: `${reportPath(record.folder)}#overview`,
      label: runLabel(pathway, date),
      accessibleLabel: `${pathway}, ${date}, ${state}`,
      pathway,
      date,
      state,
    };
  });
}

function runMenuItems(choices: RunChoice[], comparing = false) {
  return choices.map(({ key, href, pathway, date, state, accessibleLabel }) => (
    <MenuItem
      key={key}
      href={comparing ? "#changes" : href}
      aria-label={accessibleLabel}
      textValue={`${pathway} ${date}`}
      className="cs-run-option"
    >
      <span className="min-w-0">{pathway}</span>
      <span className="cs-run-choice-date">{date}</span>
      <span className="cs-run-choice-state">{state}</span>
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
  const triggerLabel = runLabel(runPathway(run, catalogue), month);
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
