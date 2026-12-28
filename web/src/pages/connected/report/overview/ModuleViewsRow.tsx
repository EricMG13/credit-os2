import { ArrowRight } from "@untitledui/icons";
import { useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import { cx } from "@/utils/cx";
import { evidencePath } from "../../publishedReport";
import { moduleBottomLines } from "../../reportView";
import { PublishedSource } from "../PublishedTrace";
import { ShapedNarrative } from "../ShapedNarrative";
import { byStage } from "../stages";
import { Tile } from "./Tile";
import type { RowProps } from "./read";

const ALL_STAGE = "all";

/**
 * Stage-filterable 2-column Bento grid of non-lead module bottom lines on Overview. Preserves
 * `DECISION_MODULES` clearance holds and keeps cited passages in Evidence; omitted when empty (G-5).
 */
export function ModuleViewsRow({ run, view }: RowProps) {
  const rows = moduleBottomLines(view, run);
  const [selectedStage, setSelectedStage] = useState<string>(ALL_STAGE);

  if (rows.length === 0) return null;

  const stages = byStage(rows);
  const activeStage =
    selectedStage !== ALL_STAGE && stages.some((stage) => stage.name === selectedStage)
      ? selectedStage
      : ALL_STAGE;
  const visible =
    activeStage === ALL_STAGE
      ? stages.flatMap((stage) => stage.rows)
      : (stages.find((stage) => stage.name === activeStage)?.rows ?? []);

  return (
    <Tile span={12} head="small" label="Module views" title="Module views">
      <div role="group" aria-label="Filter module views by stage" className="flex flex-wrap gap-2">
        <button
          type="button"
          aria-pressed={activeStage === ALL_STAGE}
          onClick={() => {
            setSelectedStage(ALL_STAGE);
          }}
          className={cx(
            "inline-flex min-h-8 cursor-pointer items-center rounded-ds-sm border px-3 text-caption font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
            activeStage === ALL_STAGE
              ? "border-success-edge bg-surface-selected text-pastel-blue-ink"
              : "border-border-subtle bg-surface-card text-text-secondary hover:bg-surface-subtle hover:text-text-primary",
          )}
        >
          {`All (${String(rows.length)})`}
        </button>
        {stages.map((stage) => {
          const active = activeStage === stage.name;
          return (
            <button
              key={stage.name}
              type="button"
              aria-pressed={active}
              onClick={() => {
                setSelectedStage(stage.name);
              }}
              className={cx(
                "inline-flex min-h-8 cursor-pointer items-center rounded-ds-sm border px-3 text-caption font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                active
                  ? "border-success-edge bg-surface-selected text-pastel-blue-ink"
                  : "border-border-subtle bg-surface-card text-text-secondary hover:bg-surface-subtle hover:text-text-primary",
              )}
            >
              {`${stage.name} (${String(stage.rows.length)})`}
            </button>
          );
        })}
      </div>

      <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {visible.map((item) => {
          const href = evidencePath(run.folder, item.entry, item.line ?? undefined);
          const body = item.markdown ?? item.text;
          return (
            <li
              data-trace-item
              key={item.id}
              className="flex min-w-0 flex-col gap-2.5 rounded-ds-sm border border-border-hairline bg-surface-card p-3.5"
            >
              <div className="flex min-h-8 min-w-0 items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <a
                    href={`#modules/${item.id}`}
                    className="inline-flex min-h-8 items-center text-small font-semibold text-text-primary hover:text-text-link hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
                  >
                    {item.name}
                  </a>
                  {item.state !== "Delivered" && (
                    <StatusBadge set="Module state" state={item.state} />
                  )}
                </div>
                {item.line != null && !item.withheld && (
                  <PublishedSource
                    href={href}
                    name={`${item.name} bottom line`}
                    linkLabel="View source"
                  >
                    View source
                  </PublishedSource>
                )}
              </div>

              {item.withheld ? (
                <div className="flex flex-col items-start gap-1">
                  <p className="text-small text-text-small-strong">
                    Held on module page — no overview clearance recorded.
                  </p>
                  <Button
                    href={`#modules/${item.id}`}
                    color="link-gray"
                    size="sm"
                    iconTrailing={ArrowRight}
                    className="min-h-8 w-fit"
                  >
                    Open module page
                  </Button>
                </div>
              ) : item.referenced ? (
                <Button
                  href={href}
                  color="link-gray"
                  size="sm"
                  iconTrailing={ArrowRight}
                  className="min-h-8 w-fit"
                >
                  Read in Evidence
                </Button>
              ) : body ? (
                <ShapedNarrative
                  body={body}
                  lead={item.lead}
                  pathway={run.pathway}
                  evidenceHref={href}
                  clamp={2}
                />
              ) : (
                <p className="text-small text-text-small-strong">No bottom line written.</p>
              )}
            </li>
          );
        })}
      </ul>
    </Tile>
  );
}
