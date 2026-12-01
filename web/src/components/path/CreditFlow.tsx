import { ArrowRight } from "@untitledui/icons";
import styles from "./CreditFlow.module.css";

type FlowEvidence = "Management language" | "Documentary fact" | "Analyst interpretation";
export type CreditPath = {
  nodes: readonly [string, string, string];
  links: readonly [FlowEvidence, FlowEvidence];
};

const EVIDENCE: Record<FlowEvidence, string | undefined> = {
  "Management language": styles.dash,
  "Documentary fact": styles.solid,
  "Analyst interpretation": styles.dot,
};

export function CreditFlow({
  supports,
  pressures,
}: {
  supports: readonly CreditPath[];
  pressures: readonly CreditPath[];
}) {
  return (
    <div className={styles.flow}>
      <div className={styles.columns} aria-hidden="true">
        <span>Operating driver</span>
        <span>Transmission</span>
        <span>Credit effect</span>
      </div>
      <FlowLane label="Supports credit" paths={supports} tone="support" />
      <FlowLane label="Pressures credit" paths={pressures} tone="pressure" />
      <ul className={styles.legend} aria-label="Connection evidence">
        {Object.entries(EVIDENCE).map(([kind, style]) => (
          <li key={kind}>
            <span aria-hidden="true" className={style} />
            {kind}
          </li>
        ))}
      </ul>
    </div>
  );
}

function FlowLane({
  label,
  paths,
  tone,
}: {
  label: string;
  paths: readonly CreditPath[];
  tone: "support" | "pressure";
}) {
  return (
    <section aria-label={label} className={styles[tone]}>
      <h3>{label}</h3>
      <ul className={styles.paths}>
        {paths.map(({ nodes, links }) => (
          <li className={styles.path} key={nodes[0]}>
            <span className={styles.node}>{nodes[0]}</span>
            <Connector kind={links[0]} />
            <span className={styles.node}>{nodes[1]}</span>
            <Connector kind={links[1]} />
            <span className={styles.effect}>{nodes[2]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Connector({ kind }: { kind: FlowEvidence }) {
  return (
    <span className={styles.connector}>
      <span className="sr-only">{kind}</span>
      <span aria-hidden="true" className={EVIDENCE[kind]} />
      <ArrowRight aria-hidden="true" className="size-4 shrink-0" />
    </span>
  );
}
