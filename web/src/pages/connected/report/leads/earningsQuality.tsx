import { useState } from "react";
import { BarCell } from "@/components/kit/BarCell";
import { Segmented } from "@/components/kit/Segmented";
import { StatusChip, type PastelRole } from "@/components/kit/StatusChip";
import { displayNumber } from "@/utils/displayNumber";
import { PublishedTable } from "../../ReportContent";
import { PublishedSource } from "../PublishedTrace";
import { financialCell, slotSections } from "./foundation/financialSlots";
import { rowLabelled, tableUnder } from "./kit/tables";
import {
  chartTitleOf,
  polishQualityLabel,
  readBridge,
  readLeverage,
  qualityLadder,
  qualityMoneyUnit,
  type Bridge,
  type Side,
} from "./earningsQualityData";
import { CardFigureTile, CardGapTile } from "./parts";
import { LeadFrame } from "./kit/LeadFrame";
import {
  Dumbbell,
  Measured,
  Waterfall,
  type DumbbellSide,
  type LegendEntry,
  type WaterfallRow,
} from "./kit/marks";
import { group, readCell } from "./kit/numbers";
import { splitMoneyUnit } from "../../moneyUnits";
import { evidencePath, unitLabel, writtenUnit } from "../../publishedReport";
import { UnreadFigures } from "./kit/UnreadFigures";
import type { Lead, LeadProps, ModuleSlot } from "./types";

/*
 * CP-1D earnings quality lead. Contract: the add-back bridge, assessment T1D.2 and T1D.6 leverage.
 * The typed T1D.4 bridge keeps signed adjustments separate from explicitly not-credited amounts.
 * Support (supported / not supported) is drawn only where the assessment states a word for that
 * step's own name; it is never inferred. The drawing places stated figures, and the table view
 * lists them. The accepted share of a step is
 * one colour on every row, the not accepted share another. Any further `Chart data:` section of the
 * module is listed as stated by `UnreadFigures`, so no published chart is lost.
 */

/** Steps in the order stated: the opening level, each step with the parts the assessment states, the closing. */
function rowsOf(bridge: Bridge): WaterfallRow[] {
  const steps = bridge.changes.map((step): WaterfallRow => {
    const base = {
      kind: "step" as const,
      value: step.value,
      text: `${step.sign === "+" ? "+" : ""}${group(step.amount)}`,
    };
    // "Partly supported" with no amounts has no part to draw: its word is in the label.
    const word = step.support === "Partly supported" && !step.split ? ` (${step.support})` : "";
    const unread =
      bridge.supportStated && step.support === null && !step.stance ? " (support not read)" : "";
    const label = `${polishQualityLabel(step.label) || step.label}${word}${unread}`;
    const cleanStance = polishQualityLabel(step.stance) || step.stance;
    if (step.split)
      return {
        ...base,
        label,
        split: [
          {
            text: `${step.support ?? ""}${step.support ? ", accepted" : "Accepted"} ${group(step.split.accepted)}`,
            value: Number(step.split.accepted),
            tone: "primary",
          },
          {
            text: `Not accepted ${group(step.split.notAccepted)}`,
            value: Number(step.split.notAccepted),
            tone: "worse",
          },
        ],
      };
    if (step.support === "Supported")
      return {
        ...base,
        label,
        split: [{ text: step.support, value: step.value, tone: "primary" }],
      };
    if (step.support === "Not supported" || step.support === "Insufficient evidence")
      return { ...base, label, split: [{ text: step.support, value: step.value, tone: "worse" }] };
    // The bridge's own support cell, in the module's words: a rejected step is the signal colour,
    // a challenged one the second colour, so an unresolved step is not drawn as a rejection.
    const tone = /^reject/i.test(step.stance)
      ? "worse"
      : /^challeng/i.test(step.stance)
        ? "secondary"
        : /^support/i.test(step.stance)
          ? "primary"
          : null;
    if (tone) return { ...base, label, split: [{ text: cleanStance, value: step.value, tone }] };
    return { ...base, label };
  });
  return [
    {
      kind: "level",
      label: bridge.opening.label,
      value: bridge.opening.value,
      text: group(bridge.opening.amount),
    },
    ...steps,
    {
      kind: "closing",
      label: bridge.closing.label,
      value: bridge.closing.value,
      text: group(bridge.closing.amount),
    },
  ];
}

/** The colours of the split, named: the one legend of the bridge besides the waterfall's own. */
function splitLegend(bridge: Bridge): LegendEntry[] {
  // Only the accepted / not accepted parts are named here; a step's own support words are on the bar.
  const tones = new Set(bridge.changes.flatMap((step) => (step.split ? ["primary", "worse"] : [])));
  return [
    ...(tones.has("primary")
      ? [{ kind: "square" as const, tone: "primary" as const, text: "Accepted" }]
      : []),
    ...(tones.has("worse")
      ? [{ kind: "square" as const, tone: "worse" as const, text: "Not accepted" }]
      : []),
  ];
}

/** A stated step's amount with the money unit it ends in drawn as the currency's symbol ("$200m"). */
const statedUnit = (text: string) => {
  const split = splitMoneyUnit(text);
  if (!split) return text;
  return split.amount.startsWith("+")
    ? `+${writtenUnit(split.amount.slice(1), split.unit)}`
    : writtenUnit(split.amount, split.unit);
};

const signedAmount = (amount: string, sign?: "" | "+" | "-") =>
  `${sign === "+" ? "+" : ""}${group(amount)}`;

function BridgeTile({ props, bridge }: { props: LeadProps; bridge: Bridge }) {
  const unit = unitLabel(bridge.unit);
  const rows = rowsOf(bridge);
  const hasBasis =
    bridge.changes.some((step) => step.basis !== "") ||
    bridge.excluded.some((step) => step.basis !== "");
  const hasTreatment = bridge.excluded.length > 0;
  const tableSteps = [
    ...bridge.changes.map((step) => ({ step, treatment: "" })),
    ...bridge.excluded.map((step) => ({ step, treatment: step.treatment })),
  ].sort((first, second) => first.step.line - second.step.line);
  return (
    <CardFigureTile
      props={props}
      span={7}
      label="Earnings quality"
      kicker={unit}
      title="Earnings quality"
      line={bridge.line}
      source="the earnings-quality bridge"
      legend={splitLegend(bridge)}
      notes={[
        ...(!bridge.supportStated ? ["This page could not read a support word for any step."] : []),
        ...bridge.excluded.map(
          (step) =>
            `${step.label}: ${statedUnit(`${group(step.amount)} ${bridge.unit}`)}, not credited.`,
        ),
        ...bridge.notes,
      ]}
      table={{
        caption: "Earnings quality bridge",
        headers: [
          "Step",
          "Amount",
          "Unit",
          "Support stated",
          "Accepted",
          "Not accepted",
          ...(hasBasis ? ["Basis"] : []),
          ...(hasTreatment ? ["Treatment"] : []),
        ],
        rows: [
          [
            bridge.opening.label,
            group(bridge.opening.amount),
            unit,
            "Not applicable",
            "",
            "",
            ...(hasBasis ? [""] : []),
            ...(hasTreatment ? [""] : []),
          ],
          ...tableSteps.map(({ step, treatment }) => [
            step.label,
            signedAmount(step.amount, step.sign),
            unit,
            step.support ?? (step.stance || "Not stated"),
            "accepted" in step && step.accepted ? group(step.accepted) : "Not stated",
            "notAccepted" in step && step.notAccepted ? group(step.notAccepted) : "Not stated",
            ...(hasBasis ? [step.basis] : []),
            ...(hasTreatment ? [treatment] : []),
          ]),
          [
            bridge.closing.label,
            group(bridge.closing.amount),
            unit,
            "Not applicable",
            "",
            "",
            ...(hasBasis ? [""] : []),
            ...(hasTreatment ? [""] : []),
          ],
        ],
      }}
    >
      <Measured fallback={640}>
        {(width) => (
          <Waterfall
            width={width}
            unit={unit}
            axisStart="auto"
            rows={rows}
            legend={{ level: bridge.opening.label, closing: bridge.closing.label }}
          />
        )}
      </Measured>
    </CardFigureTile>
  );
}

const sideOf = (side: Side): DumbbellSide =>
  "gap" in side ? { gap: side.gap } : { value: side.value, text: side.text };
const writtenOf = (side: Side) => ("gap" in side ? side.written : (side.written ?? side.text));

function LeverageTile({ props }: { props: LeadProps }) {
  const leverage = readLeverage(props.entry);
  if (leverage.state === "gap")
    return (
      <CardGapTile span={5} label="Restated leverage" kicker="Restated leverage">
        {leverage.reason}
      </CardGapTile>
    );
  const others = leverage.others ?? [];
  return (
    <CardFigureTile
      props={props}
      span={5}
      label="Restated leverage"
      kicker="Multiples of EBITDA, from zero"
      title="Restated leverage"
      line={leverage.line}
      source="restated leverage"
      table={{
        caption: `Leverage on ${leverage.labels.reported} and on ${leverage.labels.restated}`,
        headers: [
          "Measure",
          leverage.labels.reported,
          ...others.map((basis) => basis.label),
          leverage.labels.restated,
          ...(leverage.deltaLabel ? [leverage.deltaLabel] : []),
        ],
        rows: leverage.measures.map((item) => [
          item.measure,
          writtenOf(item.reported),
          ...(item.others ?? []).map(writtenOf),
          writtenOf(item.restated),
          ...(leverage.deltaLabel ? [item.delta ?? ""] : []),
        ]),
      }}
    >
      <Measured fallback={460}>
        {(width) => (
          <>
            <Dumbbell
              width={width}
              unit="multiples of EBITDA"
              periods={{ prior: leverage.labels.reported, current: leverage.labels.restated }}
              legend
              {...(others.length > 0
                ? { caption: `${leverage.labels.reported} against ${leverage.labels.restated}` }
                : {})}
              rows={leverage.measures.map((item) => ({
                label: item.measure,
                prior: sideOf(item.reported),
                current: sideOf(item.restated),
              }))}
            />
            {others.map((basis, at) => (
              <Dumbbell
                key={basis.label}
                width={width}
                unit="multiples of EBITDA"
                periods={{ prior: basis.label, current: leverage.labels.restated }}
                legend
                caption={`${basis.label} against ${leverage.labels.restated}`}
                rows={leverage.measures.flatMap((item) => {
                  const other = item.others?.[at];
                  return other
                    ? [
                        {
                          label: item.measure,
                          prior: sideOf(other),
                          current: sideOf(item.restated),
                        },
                      ]
                    : [];
                })}
              />
            ))}
          </>
        )}
      </Measured>
    </CardFigureTile>
  );
}

function Content(props: LeadProps) {
  const bridge = readBridge(props.entry);
  const title = chartTitleOf(bridge.heading);
  return (
    <>
      {bridge.state === "ready" ? (
        <BridgeTile props={props} bridge={bridge} />
      ) : (
        <CardGapTile span={7} label="Earnings quality" kicker="Earnings quality">
          {bridge.reason}
          {bridge.stated.length > 0 &&
            ` Stated steps: ${bridge.stated.map((step) => `${step.label} ${statedUnit(step.text)}`).join("; ")}`.replace(
              /\.*$/,
              ".",
            )}
        </CardGapTile>
      )}
      <LeverageTile props={props} />
      {/* Every other chart the module publishes is listed as stated. */}
      <UnreadFigures lead={props} drawn={title ? [title] : []} />
    </>
  );
}

/** CP-1D: the earnings-quality bridge from reported to adjusted EBITDA, and leverage restated on supported earnings. */
export const EarningsQualityLead: Lead = function EarningsQualityLead(props) {
  return (
    <LeadFrame props={props}>
      <Content {...props} />
    </LeadFrame>
  );
};
// The lead draws the module's bridge figure itself, with its own gap tile when it is absent.
EarningsQualityLead.draws = ["figures"];

type Ladder = NonNullable<ReturnType<typeof qualityLadder>>;

function LeverageLadder({ lead, model }: { lead: LeadProps; model: Ladder }) {
  const populated = model.cases.filter((item) => item.populated);
  const unpopulated = model.cases.filter((item) => !item.populated);
  const visibleCases = populated.length > 0 ? populated : model.cases;
  const [choice, setChoice] = useState("0");
  const selected = visibleCases[Number(choice)] ?? visibleCases[0];
  if (!selected) return null;
  const maximum = Math.max(
    0,
    ...visibleCases.flatMap(({ rows }) =>
      rows.map(({ leverage }) =>
        "value" in leverage && Number.isFinite(leverage.value) ? leverage.value : 0,
      ),
    ),
  );
  const amount = (value: string) => displayNumber(value, model.unit, "table");
  const deltaOf = (value: string) =>
    /^[–—-]?$/.test(value.trim()) ? "–" : financialCell(polishQualityLabel(value) || value);
  const showEbitda = selected.rows.some(({ ebitda }) => amount(ebitda) !== "–");
  const showDelta = selected.rows.some(({ delta }) => deltaOf(delta) !== "–");
  const sameDebt = Boolean(selected.isBase) || /^same debt\b/i.test(selected.label);
  const debt = sameDebt ? model.debt : "";
  // Each basis in a metric-shaped table shares the row's source, so the tile uses one
  // source control for that comparison. In the basis-shaped table the control opens the table.
  const line = selected.rows.every((row) => row.line === selected.rows[0]?.line)
    ? selected.rows[0]?.line
    : model.line;
  if (populated.length === 0) {
    return (
      <div data-trace-item className="grid gap-3">
        <div className="flex items-center justify-between gap-3">
          {debt && <p className="text-small text-text-secondary">Carrying debt {amount(debt)}</p>}
          <PublishedSource
            href={evidencePath(lead.run.folder, lead.entry, line)}
            name="Leverage ladder"
          >
            Source
          </PublishedSource>
        </div>
        <p className="text-small text-text-secondary">
          No leverage multiple is calculable from the supplied EBITDA bases (see Evidence).
        </p>
      </div>
    );
  }
  return (
    <div data-trace-item className="grid gap-4">
      <div className="flex items-center justify-between gap-3">
        {debt && <p className="text-small text-text-secondary">Carrying debt {amount(debt)}</p>}
        <PublishedSource
          href={evidencePath(lead.run.folder, lead.entry, line)}
          name="Leverage ladder"
        >
          Source
        </PublishedSource>
      </div>
      {visibleCases.length > 1 && (
        <Segmented
          label="EBITDA case"
          segments={visibleCases.map(({ label }, at) => ({ key: String(at), label }))}
          current={choice}
          onSelect={setChoice}
        />
      )}
      <table className="w-full border-collapse text-small">
        <thead className="text-text-small-strong">
          <tr>
            <th scope="col" className="py-2 text-left">
              EBITDA basis
            </th>
            {showEbitda && (
              <th scope="col" className="px-2 py-2 text-right">
                EBITDA
              </th>
            )}
            <th scope="col" className="w-2/5 px-2 py-2 text-left">
              Leverage
            </th>
            {showDelta && (
              <th scope="col" className="py-2 text-right">
                vs reported
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {selected.rows.map(({ label, ebitda, leverage, delta, line }, at) => {
            const figure = "value" in leverage && Number.isFinite(leverage.value) ? leverage : null;
            const value = figure?.value ?? null;
            const share = value !== null && value >= 0 && maximum > 0 ? value / maximum : null;
            const writtenFallback =
              "gap" in leverage && readCell(leverage.written).kind !== "gap"
                ? displayNumber(leverage.written) === "–"
                  ? "–"
                  : polishQualityLabel(leverage.written) || "–"
                : "–";
            return (
              <tr key={`${String(line)}-${String(at)}`} className="border-t border-border-hairline">
                <th scope="row" className="py-2 text-left font-medium">
                  {label}
                </th>
                {showEbitda && (
                  <td className="px-2 py-2 text-right tabular-nums">{amount(ebitda)}</td>
                )}
                <td className="px-2 py-2">
                  <BarCell
                    text={
                      figure
                        ? displayNumber(figure.text.replace(/x$/i, ""), "x", "table")
                        : writtenFallback
                    }
                    share={share}
                    valueWidth="w-12"
                  />
                </td>
                {showDelta && <td className="py-2 text-right tabular-nums">{deltaOf(delta)}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
      {unpopulated.length > 0 && (
        <p className="text-caption text-text-tertiary">
          {`Excluded sensitivities without computable leverage: ${unpopulated.map((item) => item.label).join("; ")} (see Evidence).`}
        </p>
      )}
    </div>
  );
}

function supportLabelOf(verdict: string) {
  if (/^unresolved\s*\[?\s*insufficient information\s*\]?/i.test(verdict.trim()))
    return "Unresolved — insufficient information";
  if (/^\[?\s*insufficient information\s*\]?/i.test(verdict.trim()))
    return "Insufficient information";
  const statedGroup =
    /^(Partly supported|Not supported|Insufficient evidence|Not assessable|Rejected|Challenged|Supported)\b/i.exec(
      verdict,
    )?.[1];
  return statedGroup ?? (polishQualityLabel(verdict) || "–");
}

const SUPPORT_ROLES = new Map<string, PastelRole>([
  ["supported", "green"],
  ["partly supported", "amber"],
  ["challenged", "red"],
  ["not supported", "red"],
  ["rejected", "red"],
]);

function addBackSlot(lead: LeadProps) {
  const register = tableUnder(lead.entry, "T1D.1 Add-Back Register");
  const assessment = tableUnder(lead.entry, "T1D.2 Achievability Assessment");
  if (!register) return null;
  const cols = ["Add-Back ID", "Description", "Amount"].map((header) =>
    register.headers.indexOf(header),
  );
  const [id = -1, name = -1, amount = -1] = cols;
  if (cols.includes(-1)) return null;
  const supportAt = assessment?.headers.indexOf("Assessment") ?? -1;
  const idAt = assessment?.headers.indexOf("Add-Back ID") ?? -1;
  const unit = qualityMoneyUnit(lead.entry);
  const related = new Map<number, { verdict: string; line: number }>();
  const rows = register.rows
    .map(({ cells, line }) => {
      const key = cells[id]?.trim() ?? "";
      const assessed =
        assessment && idAt >= 0 && key && rowLabelled(register, key, id)
          ? rowLabelled(assessment, key, idAt)
          : null;
      const verdict = assessed && supportAt >= 0 ? (assessed.cells[supportAt] ?? "") : "";
      if (verdict && assessed) related.set(line, { verdict, line: assessed.line });
      const written = cells[amount] ?? "";
      const money = splitMoneyUnit(written);
      const value = money
        ? displayNumber(money.amount, money.unit, "table")
        : readCell(written).kind === "number" && unit
          ? displayNumber(written, unit, "table")
          : written;
      const rawDescription = cells[name] ?? "";
      const cleanDescription = polishQualityLabel(rawDescription) || rawDescription;
      return {
        line,
        cells: [cleanDescription, financialCell(value), supportLabelOf(verdict)],
      };
    })
    .sort((a, b) => (a.cells[2] ?? "").localeCompare(b.cells[2] ?? ""));
  if (!rows.length) return null;
  return {
    sectionLines: slotSections(lead.entry, [
      register.line,
      ...[...related.values()].map(({ line }) => line),
    ]),
    content: (
      <PublishedTable
        table={{ ...register, headers: ["Add-back", "Amount", "Support"], rows }}
        heading="Add-backs by support"
        pathway={lead.run.pathway}
        numeric={new Set([1])}
        drawCell={(column, cell) =>
          column === 2 && cell !== "–" ? (
            <StatusChip
              role={SUPPORT_ROLES.get(cell.toLowerCase()) ?? null}
              className="h-auto min-h-6 py-0.5 whitespace-normal"
            >
              {cell}
            </StatusChip>
          ) : undefined
        }
        rowSource={(line, label) => {
          const support = related.get(line);
          return (
            <PublishedSource
              href={evidencePath(lead.run.folder, lead.entry, line)}
              name={label}
              context={{
                heading: label,
                statement: "",
                details: support
                  ? [{ label: "Achievability assessment", value: support.verdict }]
                  : [],
                notes: support ? {} : { gaps: ["not in this run"] },
              }}
            >
              Source
            </PublishedSource>
          );
        }}
      />
    ),
  };
}

const qualitySlots: readonly ModuleSlot[] = [
  {
    id: "leverage-ladder",
    size: "table",
    title: "Leverage ladder",
    label: "Leverage ladder",
    read: (lead) => {
      const model = qualityLadder(lead.entry);
      return model
        ? {
            sectionLines: slotSections(lead.entry, [model.line]),
            content: <LeverageLadder key={lead.entry.output.sha256} lead={lead} model={model} />,
          }
        : null;
    },
  },
  {
    id: "add-backs",
    size: "table",
    title: "Add-backs by support",
    label: "Add-backs",
    read: addBackSlot,
  },
];

EarningsQualityLead.slots = qualitySlots;
