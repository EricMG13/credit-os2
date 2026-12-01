import styles from "./CreditGaugeStrip.module.css";

type Gauge = {
  label: string;
  value: string | null;
  temperature: "none" | "warm" | "hot";
  detail?: string | null;
  change?: { text: string; direction: "better" | "worse" | "flat" };
};

/** Comparison wording and credit direction come from the report's selected evidence. */
export function CreditGaugeStrip({ gauges }: { gauges: readonly Gauge[] }) {
  return (
    <dl className={styles.gauges}>
      {gauges.map(({ label, value, temperature, detail, change }) => (
        <div
          key={label}
          className={styles.gauge}
          data-temperature={value === null ? "none" : temperature}
        >
          <dt>{label}</dt>
          <dd>
            <strong>{value ?? "–"}</strong>
            {value !== null && temperature !== "none" && (
              <span className={styles.temperature}>{temperature === "warm" ? "Warm" : "Hot"}</span>
            )}
            {change && (
              <span
                className={
                  change.direction === "flat"
                    ? undefined
                    : change.direction === "better"
                      ? "text-better-mark"
                      : "text-worse-mark"
                }
              >
                {change.text}
              </span>
            )}
            {detail && <span>{detail}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
