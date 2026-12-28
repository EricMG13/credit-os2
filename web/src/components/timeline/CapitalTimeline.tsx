import { Bank, Building01, CoinsHand } from "@untitledui/icons";
import type { ReactNode } from "react";
import { cx } from "@/utils/cx";
import styles from "./CapitalTimeline.module.css";

const eventIcons = { Acquisition: Building01, Dividend: CoinsHand, Financing: Bank };
type Event = {
  name: string;
  line?: number;
  kind: keyof typeof eventIcons;
  date: string;
  dateLabel: string;
  amount: number;
  display: string;
};
type Limit = { date: string; label: string };

export function CapitalTimeline({
  start,
  end,
  earlier,
  events,
  source,
  scaleAmounts = true,
}: {
  start: Limit;
  end: Limit;
  earlier?: string;
  events: readonly Event[];
  source?: (line: number, name: string) => ReactNode;
  scaleAmounts?: boolean;
}) {
  const from = Date.parse(start.date);
  const to = Date.parse(end.date);
  return (
    <div className={source ? styles.sourcedChart : undefined}>
      <div className={styles.timeline} aria-hidden="true">
        {earlier && <span className={styles.timelineBreak}>//</span>}
        <div className={cx(styles.timelineAxis, source && styles.sourcedAxis)}>
          {events.map(({ name, date, kind, amount, line }) => {
            const time = Date.parse(date);
            if (!(from < to && time >= from && time <= to)) return null;
            const position = (time - from) / (to - from);
            const size =
              scaleAmounts && amount >= 0 && Number.isFinite(amount) ? Math.sqrt(amount) / 4 : 0;
            return (
              <span
                key={line ?? name + date}
                title={name}
                data-kind={kind}
                style={{ left: `${String(position * 100)}%`, width: 7 + size }}
              />
            );
          })}
          <small>{start.label}</small>
          <small>{end.label}</small>
        </div>
      </div>
      {earlier && <p className={styles.earlier}>{earlier}</p>}
      <ul className={cx(styles.events, source && styles.sourcedEvents)}>
        {events.map(({ date, dateLabel, name, display, kind, line }) => {
          const Icon = eventIcons[kind];
          return (
            <li key={line ?? name + date} data-kind={kind}>
              <Icon aria-hidden="true" className="size-4 shrink-0" />
              <div>
                <strong>{name}</strong>
                <span>
                  {display} · {dateLabel}
                </span>
              </div>
              {line !== undefined && source?.(line, name)}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
