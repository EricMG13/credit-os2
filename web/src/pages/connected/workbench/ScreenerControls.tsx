import { createElement as h, type ButtonHTMLAttributes, type ReactNode } from "react";
import * as P from "./screenerPacks";
import type { ScreenerMode } from "./screenerPacks";

export const FOCUS = "outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
export const BTN = `min-h-8 min-w-8 rounded-ds-sm border px-2.5 text-small font-medium ${FOCUS}`;
export const pill = (on: boolean) =>
  `${BTN} ${on ? "border-border-strong bg-surface-selected text-text-primary" : "border-border-hairline bg-surface-card text-text-small-strong hover:bg-surface-subtle"}`;
type PillAttrs = ButtonHTMLAttributes<HTMLButtonElement> & { key?: string };
export function pillButton(label: string, attrs: PillAttrs) {
  const className = pill(attrs["aria-pressed"] === true);
  return h("button", { type: "button", className, ...attrs }, label);
}
const chooser = `flex min-h-8 min-w-8 items-center ${FOCUS}`;

export function ScreenerControls(p: {
  totalCount: number;
  mode: ScreenerMode;
  activeIds: readonly string[];
  extraControls?: ReactNode;
  onMode: (m: ScreenerMode) => void;
  onToggleCol: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div role="group" aria-label="Screener mode" className="flex flex-wrap items-center gap-2">
        <span className="text-small font-semibold text-text-primary tabular-nums">
          {p.totalCount}{" "}
          {p.totalCount === 1 ? (p.mode === "issuers" ? "issuer" : "instrument") : p.mode}
        </span>
        {(["issuers", "instruments"] as const).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={p.mode === m}
            onClick={() => {
              p.onMode(m);
            }}
            className={pill(p.mode === m)}
          >
            {m === "issuers" ? "Issuers" : "Instruments"}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {p.extraControls}
        <details className="cs-cov-chooser motion-none">
          <summary className={chooser} title="Customize columns">
            Columns ({p.activeIds.length})
          </summary>
          <ul className="right-0">
            <li className="mb-1 border-b border-border-hairline px-1 pb-1 text-caption font-semibold text-text-small-strong">
              Customize columns
            </li>
            {P.availableColumnsForMode(p.mode).map((c) => (
              <li key={c.id}>
                <label title={P.DESK_RV_IDS.includes(c.id) ? P.DESK_RV_HELP : undefined}>
                  <input
                    type="checkbox"
                    checked={p.activeIds.includes(c.id)}
                    onChange={() => {
                      p.onToggleCol(c.id);
                    }}
                  />
                  {c.label}
                </label>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </div>
  );
}
