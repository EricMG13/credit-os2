import type { ReactElement } from "react";
import type { Cohort } from "./cohort";

/** Issuers excluded from one cohort, with the reason the cohort calculation recorded. */
export function LeftOut({
  out,
  title,
  details,
}: {
  out: Cohort["out"];
  title: string;
  details?: ReadonlyMap<string, readonly string[]>;
}): ReactElement | null {
  if (out.length === 0) return null;

  return (
    <section aria-label={title} className="grid gap-1.5">
      <h3 className="text-small font-semibold text-text-primary">{title}</h3>
      <ul className="grid gap-1.5">
        {out.map(({ issuer, reason }) => (
          <li key={issuer.key} className="reading-copy text-small text-text-secondary">
            <span className="font-medium text-text-primary">{issuer.name}</span>:{" "}
            <span>{details?.get(issuer.key)?.join("; ") || reason}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
