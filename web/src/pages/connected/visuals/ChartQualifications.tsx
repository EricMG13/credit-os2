import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import { readParagraph } from "../publishedReport";
import { PublishedSource } from "../report/PublishedTrace";
import { chartDrawsVerbatim, qualificationBlocks } from "./drawnQualifications";
import { word } from "./visualData";

export function ChartQualifications({
  category,
  sections,
  line,
  evidenceHref,
}: {
  category: string;
  sections: unknown;
  line: number;
  evidenceHref?: (line: number) => string;
}) {
  if (category !== "chart") return null;
  const passages = qualificationBlocks(sections, line).flatMap((block) => {
    const { body } = readParagraph(word(block.text));
    return body ? [{ body, line: block.line as number }] : [];
  });
  if (!passages.length) return null;
  const said = (body: string) =>
    chartDrawsVerbatim(body) ? body : "Qualification recorded in Evidence.";
  // With an Evidence route, a qualification is read in the source pane, not drawn under the chart.
  if (evidenceHref)
    return (
      <div className="flex flex-wrap gap-2" aria-label="Chart qualifications">
        {passages.map(({ body, line: at }) => (
          <span key={at} data-trace-item>
            <PublishedSource
              href={evidenceHref(at)}
              name="Chart qualification"
              context={{
                heading: "Chart qualification",
                statement: "",
                details: [],
                notes: { basis: [said(body)] },
              }}
            >
              Qualification source
            </PublishedSource>
          </span>
        ))}
      </div>
    );
  return (
    <div className="grid gap-2" aria-label="Chart qualifications">
      {passages.map(({ body, line: at }) => (
        <div key={at} className={`${TRACE_HOST} flex items-start justify-between gap-3`}>
          <p className="max-w-prose text-small text-text-secondary">{said(body)}</p>
        </div>
      ))}
    </div>
  );
}
