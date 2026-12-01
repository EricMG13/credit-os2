import styles from "./PartDonut.module.css";

type Part = { name: string; amount: number; display: string; color: string };

function describesWhole(parts: readonly Part[], total: number) {
  if (!Number.isFinite(total) || total <= 0) return false;
  const sum = parts.reduce((value, part) => value + part.amount, 0);
  return (
    parts.every((part) => Number.isFinite(part.amount) && part.amount >= 0) &&
    Math.abs(sum - total) <= total * Number.EPSILON * parts.length
  );
}

/** A part-to-whole figure. Display strings are supplied independently of the arc geometry. */
export function PartDonut({
  parts,
  total,
  display,
  centerLabel,
}: {
  parts: readonly Part[];
  total: number;
  display: string;
  centerLabel: string;
}) {
  let start = 0;
  const drawRing = describesWhole(parts, total);
  return (
    <div className={styles.mix}>
      <div className={styles.ring}>
        <svg viewBox="0 0 110 110" aria-hidden="true">
          {drawRing &&
            parts.map(({ name, amount, color }) => {
              const share = (amount / total) * 100;
              const offset = (-start / total) * 100;
              start += amount;
              return (
                <circle
                  key={name}
                  cx="55"
                  cy="55"
                  r="44"
                  fill="none"
                  stroke={color}
                  strokeWidth="13"
                  pathLength="100"
                  strokeDasharray={`${String(share)} ${String(100 - share)}`}
                  strokeDashoffset={offset}
                  transform="rotate(-90 55 55)"
                />
              );
            })}
        </svg>
        <span>
          <strong>{display}</strong>
          <small>{centerLabel}</small>
        </span>
      </div>
      <dl className={styles.segmentLabels}>
        {parts.map(({ name, display: amount, color }) => (
          <div key={name}>
            <dt>
              <span aria-hidden="true" style={{ backgroundColor: color }} />
              {name}
            </dt>
            <dd>{amount}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
