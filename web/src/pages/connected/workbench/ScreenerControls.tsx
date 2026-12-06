import * as P from "./screenerPacks";
import type { ScreenerMode, ScreenerPackId } from "./screenerPacks";

export const FOCUS = "outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";
const pill = (on: boolean) =>
  `min-h-8 min-w-8 rounded-ds-sm border px-2.5 text-small font-medium ${FOCUS} ${on ? "border-border-strong bg-surface-selected text-text-primary" : "border-border-hairline bg-surface-card text-text-secondary hover:bg-surface-subtle"}`;
const SEL = `min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2 text-small text-text-primary ${FOCUS}`;

export function ScreenerControls(p: {
  totalCount: number;
  mode: ScreenerMode;
  packId: ScreenerPackId;
  activeIds: readonly string[];
  onMode: (m: ScreenerMode) => void;
  onPack: (id: ScreenerPackId) => void;
  onToggleCol: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div role="group" aria-label="Screener mode" className="flex flex-wrap items-center gap-2">
        <span className="text-small font-semibold text-text-primary tabular-nums">
          {p.totalCount} {p.mode}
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
        <select
          aria-label="Column pack"
          className={SEL}
          value={p.packId}
          onChange={(e) => {
            p.onPack(e.target.value as ScreenerPackId);
          }}
        >
          {P.SCREENER_PACKS.map((k) => (
            <option key={k.id} value={k.id}>
              {k.label}
            </option>
          ))}
        </select>
        <details className="cs-cov-chooser">
          <summary className={`flex min-h-8 items-center ${FOCUS}`}>
            Columns ({p.activeIds.length})
          </summary>
          <ul className="right-0">
            {P.availableColumnsForMode(p.mode).map((c) => (
              <li key={c.id}>
                <label>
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
