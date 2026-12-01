import styles from "./StressBars.module.css";

type Threshold = { label: string; position: number; tone: "warm" | "hot" };
type StressRow = {
  name: string;
  display: string;
  position: number | null;
  tone: "neutral" | "warm" | "hot";
  description: string;
};

function marker(line: Threshold, maximum: number) {
  return (
    <span
      key={line.label}
      className={styles.marker}
      data-tone={line.tone}
      style={{ left: `${String((line.position / maximum) * 100)}%` }}
    />
  );
}

export function StressBars({
  rows,
  thresholds,
  maximum,
}: {
  rows: readonly StressRow[];
  thresholds: readonly Threshold[];
  maximum: number;
}) {
  const scale = Number.isFinite(maximum) && maximum > 0;
  const visible = scale
    ? thresholds.filter(({ position }) => position >= 0 && position <= maximum)
    : [];
  const front = visible.at(-1);
  return (
    <div className={styles.severity}>
      <p className={styles.stressLegend}>
        {visible.map(({ label, tone }) => (
          <span key={label} data-tone={tone}>
            {label}
          </span>
        ))}
      </p>
      <ul>
        {rows.map(({ name, display, position, description, tone }) => (
          <li key={name} data-level={tone}>
            <div>
              <strong>{name}</strong>
              <span>{display}</span>
            </div>
            <div className={styles.stressTrack} aria-hidden="true">
              {visible.slice(0, -1).map((line) => marker(line, maximum))}
              {scale && position !== null && position >= 0 && position <= maximum && (
                <span
                  className={styles.bar}
                  style={{ width: `${String((position / maximum) * 100)}%` }}
                />
              )}
              {front && marker(front, maximum)}
            </div>
            <span className="sr-only">{description}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
