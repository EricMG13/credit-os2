import { MissingValue } from "@/components/gap/MissingValue";
import { evidencePath } from "../../publishedReport";
import type { businessStructure } from "./businessStructureData";
import { edgeTable, LeadFigure, NodeList, Trace } from "./parts";
import { leadHref } from "./read";
import type { LeadProps } from "./types";

const TITLE = "Corporate and debt structure";
type Structure = ReturnType<typeof businessStructure>;
type Href = (line?: number) => string;

function DebtInstruments({
  instruments,
  href,
}: {
  instruments: Structure["instruments"];
  href: Href;
}) {
  const issuers = new Map<string | null, Structure["instruments"]>();
  for (const instrument of instruments) {
    const group = issuers.get(instrument.issuer) ?? [];
    group.push(instrument);
    issuers.set(instrument.issuer, group);
  }
  return (
    <section
      aria-label="Debt instruments by issuer"
      className="grid gap-2 border-t border-border-hairline pt-4"
    >
      <h4 className="text-small font-medium text-text-primary">Debt instruments by issuer</h4>
      {issuers.size ? (
        <div className="grid min-w-0 gap-2">
          {[...issuers].map(([issuer, debt]) => (
            <section
              key={issuer ?? ""}
              aria-label={issuer ?? "Issuer not stated"}
              className="grid min-w-0 items-start gap-x-3 gap-y-1 rounded-ds-sm border border-border-hairline p-3 sm:grid-cols-[minmax(130px,1fr)_minmax(0,2fr)]"
            >
              <h5 className="text-small font-medium text-text-secondary">
                {issuer ?? "Issuer not stated"}
              </h5>
              <ul className="grid min-w-0 gap-1">
                {debt.map((instrument) => (
                  <li
                    key={instrument.line}
                    className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-2 text-small"
                  >
                    <span className="wrap-anywhere first-letter:uppercase">{instrument.name}</span>
                    <span className="font-medium tabular-nums">{instrument.amount ?? "–"}</span>
                    <Trace href={href(instrument.line)} name={instrument.name} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      ) : (
        <MissingValue
          subject="Debt instruments"
          reason="No individual debt instruments were stated."
          evidenceHref={href()}
        />
      )}
    </section>
  );
}

export function BusinessStructure({ lead, data }: { lead: LeadProps; data: Structure }) {
  const { map, instruments } = data;
  const href = leadHref(lead);
  const line = map.state !== "absent" ? map.line : undefined;
  return (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      trace={<Trace href={href(line ?? data.debtLine)} name={TITLE} />}
      table={map.state === "ready" ? edgeTable(map.edges, href) : undefined}
      figure={
        <div className="grid min-w-0 gap-5">
          {map.state === "ready" ? (
            <NodeList
              label="Ownership and control"
              edges={map.edges}
              gaps={map.gaps}
              href={href}
              typeColours
            />
          ) : (
            <MissingValue
              subject="Ownership and control"
              reason={
                map.state === "gap" ? map.reason : "The handoff does not state the ownership links."
              }
              evidenceHref={evidencePath(lead.run.folder, lead.entry, line)}
            />
          )}
          <DebtInstruments instruments={instruments} href={href} />
        </div>
      }
    />
  );
}
