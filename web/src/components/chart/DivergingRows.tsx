import styles from "./DivergingRows.module.css";

export function DivergingRows({
  maximum,
  rows,
}: {
  maximum: number;
  rows: readonly { name: string; position: number | null; display: string }[];
}) {
  const scaled = Number.isFinite(maximum) && maximum > 0;
  return (
    <ul className={styles.diverging}>
      {rows.map(({ name, position, display }) => (
        <li key={name}>
          <span>{name}</span>
          <span className={styles.divergingTrack} aria-hidden="true">
            {scaled && position !== null && Math.abs(position) <= maximum && (
              <i
                data-negative={position < 0 || undefined}
                style={{ width: `${String((Math.abs(position) / (maximum * 2)) * 100)}%` }}
              />
            )}
          </span>
          <strong>{display}</strong>
        </li>
      ))}
    </ul>
  );
}
