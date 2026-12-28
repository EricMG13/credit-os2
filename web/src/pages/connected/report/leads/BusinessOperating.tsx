import { CreditFlow } from "@/components/path/CreditFlow";
import { MissingValue } from "@/components/gap/MissingValue";
import { businessOperating } from "./businessOperatingData";
import { edgeTable, LeadFigure, NodeList, Trace } from "./parts";
import { leadHref, type MapRead } from "./read";
import type { LeadProps } from "./types";

const TITLE = "Operating model to credit";

export function BusinessOperating({ lead, map }: { lead: LeadProps; map: MapRead }) {
  const href = leadHref(lead);
  const flow = map.state === "ready" ? businessOperating(map.edges) : null;
  const line = map.state === "absent" ? undefined : map.line;
  return (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      trace={<Trace href={href(line)} name={TITLE} />}
      table={map.state === "ready" ? edgeTable(map.edges, href) : undefined}
      figure={
        <div className="grid min-w-0 gap-4">
          {flow && flow.paths.length > 0 && (
            <CreditFlow
              paths={flow.paths}
              source={(sourceLine, relationship) => (
                <Trace href={href(sourceLine)} name={relationship} />
              )}
            />
          )}
          {map.state === "ready" && flow ? (
            (flow.remaining.length > 0 || map.gaps.length > 0) && (
              <NodeList label={TITLE} edges={flow.remaining} gaps={map.gaps} href={href} />
            )
          ) : (
            <MissingValue
              subject={TITLE}
              reason={
                map.state === "gap"
                  ? map.reason
                  : "The handoff does not state an operating-model map."
              }
              evidenceHref={href(line)}
            />
          )}
        </div>
      }
    />
  );
}
