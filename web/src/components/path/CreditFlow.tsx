import { ArrowRight } from "@untitledui/icons";
import type { ReactNode } from "react";
import styles from "./CreditFlow.module.css";

type FlowEvidence = "Management language" | "Documentary fact" | "Analyst interpretation";
export type CreditPath = {
  nodes: readonly [string, string, string];
  links: readonly [FlowEvidence, FlowEvidence];
  details?: readonly [{ line: number; text: string }, { line: number; text: string }];
};

const EVIDENCE: Record<FlowEvidence, string | undefined> = {
  "Management language": styles.dash,
  "Documentary fact": styles.solid,
  "Analyst interpretation": styles.dot,
};

const LANE = "Operating paths";

/** Two-edge paths in one neutral lane: no path is drawn on a side (D212). */
export function CreditFlow({
  paths,
  source,
}: {
  paths: readonly CreditPath[];
  source?: (line: number, relationship: string) => ReactNode;
}) {
  return (
    <div className={styles.flow}>
      <div className={styles.columns} aria-hidden="true">
        <span>Operating driver</span>
        <span>Transmission</span>
        <span>Credit effect</span>
      </div>
      <FlowLane paths={paths} source={source} />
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
  paths,
  source,
}: {
  paths: readonly CreditPath[];
  source?: (line: number, relationship: string) => ReactNode;
}) {
  return (
    <section aria-label={LANE} className={styles.lane}>
      <h3>{LANE}</h3>
      <ul className={styles.paths}>
        {paths.map(({ nodes, links, details }) => (
          <li
            className={styles.path}
            key={details ? details.map(({ line }) => line).join("-") : nodes[0]}
          >
            <span className={styles.node}>{nodes[0]}</span>
            <Connector kind={links[0]} />
            <span className={styles.node}>{nodes[1]}</span>
            <Connector kind={links[1]} />
            <span className={styles.effect}>{nodes[2]}</span>
            {source && details && (
              <ol className="col-span-full mt-2 grid gap-1 text-caption text-text-secondary">
                {details.map(({ line, text }) => (
                  <li
                    key={line}
                    className="flex min-w-0 items-center justify-between gap-2 border-t border-border-hairline"
                  >
                    <span>{text}</span>
                    {source(line, text)}
                  </li>
                ))}
              </ol>
            )}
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
