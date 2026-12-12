import { useState } from "react";
import { MissingValue } from "@/components/gap/MissingValue";
import { Segmented } from "@/components/kit/Segmented";
import { unitLabel } from "../publishedReport";
import { RecordedForecastAssumptions, type ForecastSource } from "./ForecastRecord";
import { planningGrid, type DownsideInputs, type PlanningCase } from "./forecastDrivers";
import { useOverflows } from "./leads/kit/useWidth";
import { Tile } from "./overview/Tile";

const CASES = [
  { key: "base", label: "Base" },
  { key: "upside", label: "Upside" },
  { key: "downside", label: "Downside" },
  { key: "all", label: "All" },
] as const;

const TITLE = "Assumptions by case";

export function ForecastPlanningGrid({
  document,
  source,
  evidenceHref,
  selectedCase,
  caseName,
  downside,
  missingReason = "not in this run",
}: {
  document: Record<string, unknown>;
  source?: ForecastSource;
  evidenceHref?: string;
  /** A shared page selection. Null is a published case without a matching assumption family. */
  selectedCase?: PlanningCase | null;
  caseName?: string;
  downside?: DownsideInputs;
  missingReason?: string;
}) {
  const [localCase, setSelection] = useState<PlanningCase>("all");
  const [scroller, overflows] = useOverflows();
  const selection = selectedCase === undefined ? localCase : selectedCase;
  const { years, available, groups } = planningGrid(document, selection ?? "base", downside);
  const missing = selection === null || (selection !== "all" && !available);
  const name = caseName ?? CASES.find(({ key }) => key === selection)?.label ?? "";
  const hasMissingCell = groups.some((group) =>
    group.rows.some((row) =>
      row.cells.some(
        (cell) => cell.base === "–" || cell.changes.some((change) => change.text === "–"),
      ),
    ),
  );
  return (
    <Tile
      span={12}
      label={TITLE}
      title={TITLE}
      trace={
        selectedCase === undefined && (
          <Segmented
            label="Assumption cases"
            segments={CASES}
            current={localCase}
            onSelect={(key) => {
              const option = CASES.find((item) => item.key === key);
              if (option) setSelection(option.key);
            }}
          />
        )
      }
    >
      {missing ? (
        <MissingValue
          subject={`${name} assumptions`}
          reason={missingReason}
          evidenceHref={evidenceHref}
        />
      ) : years.length === 0 || groups.length === 0 ? (
        <MissingValue subject="Assumptions" reason="not in this run" evidenceHref={evidenceHref} />
      ) : (
        <>
          {(hasMissingCell || overflows) && (
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              {hasMissingCell && (
                <p className="max-w-prose text-caption text-text-secondary">
                  – means the input does not state a value for this period; nothing is interpolated.
                </p>
              )}
              {overflows && (
                <p className="text-caption text-text-tertiary">Scroll sideways for all years →</p>
              )}
            </div>
          )}
          <div
            ref={scroller}
            role="region"
            aria-label="Assumptions by case table"
            // A table can scroll horizontally when the run records a longer horizon.
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            tabIndex={0}
            className="relative min-w-0 overflow-x-auto rounded-ds-sm border border-border-subtle outline-focus-ring focus-visible:outline-2"
          >
            <table
              className="w-full table-fixed border-collapse text-small"
              style={{ minWidth: 204 + 84 * years.length }}
            >
              <caption className="sr-only">Forecast assumptions by year</caption>
              <thead className="bg-surface-subtle text-text-secondary">
                <tr>
                  <th
                    scope="col"
                    className="sticky left-0 z-1 w-40 bg-surface-subtle px-2 py-2 text-left"
                  >
                    Driver
                  </th>
                  {years.map(({ label }, index) => (
                    <th key={index} scope="col" className="px-2 py-2 text-right font-mono">
                      {label ?? "–"}
                    </th>
                  ))}
                  <th scope="col" className="w-11">
                    <span className="sr-only">Sources</span>
                  </th>
                </tr>
              </thead>
              {groups.map(({ name, rows }) => (
                <tbody key={name}>
                  <tr className="border-t border-border-hairline bg-surface-subtle">
                    <th
                      scope="rowgroup"
                      colSpan={years.length + 2}
                      className="px-3 py-2 text-left font-medium"
                    >
                      {name}
                    </th>
                  </tr>
                  {rows.map((row) => (
                    <tr key={row.id} className="border-t border-border-hairline align-top">
                      <th
                        scope="row"
                        className="sticky left-0 z-1 bg-surface-card px-2 py-2 text-left font-medium"
                      >
                        {row.name}
                        {row.unit && (
                          <span className="ml-1 font-normal text-text-secondary">
                            ({unitLabel(row.unit)})
                          </span>
                        )}
                      </th>
                      {row.cells.map(({ base, changes }, index) => (
                        <td key={index} className="px-2 py-2 text-right">
                          {(!row.shock || changes.length === 0) && (
                            <span className="font-mono tabular-nums">{base}</span>
                          )}
                          {changes.map(({ name, text }) => (
                            <div
                              key={name}
                              className="flex flex-wrap justify-end gap-1 text-caption text-text-secondary"
                            >
                              {!row.shock && <span>{name}</span>}
                              <span className="font-mono tabular-nums text-text-primary">
                                {text}
                              </span>
                            </div>
                          ))}
                        </td>
                      ))}
                      <td className="py-1">
                        {source?.(`${row.name} assumptions`, { case: "", inputPaths: row.inputs })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
        </>
      )}
      <details className="motion-none min-w-0">
        <summary className="w-fit cursor-pointer rounded-ds-xs px-1 py-2 text-small font-medium text-text-link outline-focus-ring focus-visible:outline-2">
          Recorded drivers, rationale and limitations
        </summary>
        <div className="mt-3 grid gap-3">
          <RecordedForecastAssumptions document={document} source={source} />
        </div>
      </details>
    </Tile>
  );
}
