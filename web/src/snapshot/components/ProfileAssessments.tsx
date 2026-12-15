// The issuer's profile as written, and the four qualitative assessments.
import type { SnapshotPayload } from "../types";
import { orDash, Panel } from "./Panel";
import { TraceButton } from "./TraceButton";

function Term({ term, value, traceId }: { term: string; value: string | null; traceId: string }) {
  return (
    <div className="flex items-start justify-between gap-2 border-t border-border-hairline py-1">
      <div>
        <dt className="text-xs text-text-secondary">{term}</dt>
        <dd className="text-sm text-text-primary">{orDash(value)}</dd>
      </div>
      <TraceButton traceId={traceId} label={term} />
    </div>
  );
}

export function ProfileAssessments({ header }: { header: SnapshotPayload["header"] }) {
  const { company, sector, country, sponsors, ratings, issuerFigi } = header;
  const terms = [
    { term: "Company", ...company },
    { term: "Sector", ...sector },
    { term: "Country", ...country },
    { term: "Sponsors", ...sponsors },
    ...header.shareholders.map((holder, index) => ({
      term: `Shareholder ${String(index + 1)}`,
      ...holder,
    })),
    { term: "Moody's", ...ratings.moodys },
    { term: "S&P", ...ratings.sp },
    { term: "Fitch", ...ratings.fitch },
    { term: "Issuer FIGI", ...issuerFigi },
  ];
  return (
    <Panel title="Issuer profile">
      <dl className="grid grid-cols-2 gap-x-6 lg:grid-cols-4">
        {terms.map((item) => (
          <Term key={item.term} term={item.term} value={item.value} traceId={item.traceId} />
        ))}
      </dl>
      <dl className="grid grid-cols-4 gap-x-6 pt-2">
        {header.assessments.map((item) => (
          <Term key={item.label} term={item.label} value={item.value} traceId={item.traceId} />
        ))}
      </dl>
    </Panel>
  );
}
