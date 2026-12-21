import { Badge } from "@/components/base/badges/badges";
import { listQueries, useSessionItems } from "./iq1bApi";

const fetchQueries = (sid: string, signal: AbortSignal) =>
  listQueries(sid, signal).then((reply) => reply.queries);

export function QueryNotices({
  sessionId,
  reloadKey = 0,
}: {
  sessionId: string;
  reloadKey?: number;
}) {
  const queries = useSessionItems(sessionId, reloadKey, fetchQueries, "query notices");
  if (queries.length === 0) return null;

  return (
    <section aria-label="Outbound queries" className="cs-ops-card flex flex-col gap-3 shadow-none">
      <h2 className="text-small font-semibold text-[var(--cs-ink)]">Outbound queries</h2>
      <ul className="flex flex-col gap-0">
        {queries.map((q) => (
          <li key={q.id} className="cs-ops-row items-center gap-3 text-small text-[var(--cs-ink)]">
            <span className="min-w-0 flex-1 wrap-anywhere">{q.shown}</span>
            {q.outcome !== "allowed" && (
              <Badge size="sm" color="error">
                Refused
              </Badge>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
