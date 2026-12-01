import { Bank, Building01, CoinsHand } from "@untitledui/icons";
import styles from "./CapitalTimeline.module.css";

const eventIcons = { Acquisition: Building01, Dividend: CoinsHand, Financing: Bank };
type Event = {
  name: string;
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
}: {
  start: Limit;
  end: Limit;
  earlier?: string;
  events: readonly Event[];
}) {
  const from = Date.parse(start.date);
  const to = Date.parse(end.date);
  return (
    <div>
      <div className={styles.timeline} aria-hidden="true">
        {earlier && <span className={styles.timelineBreak}>//</span>}
        <div className={styles.timelineAxis}>
          {events.map(({ name, date, kind, amount }) => {
            const time = Date.parse(date);
            if (!(from < to && time >= from && time <= to)) return null;
            const position = (time - from) / (to - from);
            const size = amount >= 0 && Number.isFinite(amount) ? Math.sqrt(amount) / 4 : 0;
            return (
              <span
                key={name + date}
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
      <ul className={styles.events}>
        {events.map(({ date, dateLabel, name, display, kind }) => {
          const Icon = eventIcons[kind];
          return (
            <li key={name + date} data-kind={kind}>
              <Icon aria-hidden="true" className="size-4 shrink-0" />
              <div>
                <strong>{name}</strong>
                <span>
                  {display} · {dateLabel}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
