import { Badge } from "@/components/base/badges/badges";
import { listDrafts, useSessionItemsState } from "./iq1bApi";

export const SANDBOX_NOT_CHECKED =
  "Figures below were computed by code in this chat and are not checked.";

const fetchDrafts = (sid: string, signal: AbortSignal) =>
  listDrafts(sid, signal).then((reply) => reply.drafts);

export function DraftsList({
  sessionId,
  reloadKey = 0,
}: {
  sessionId: string;
  reloadKey?: number;
}) {
  const { items, status } = useSessionItemsState(sessionId, reloadKey, fetchDrafts, "drafts");
  if (status === "error")
    return (
      <p role="alert" className="text-small text-[var(--color-error-text)]">
        Could not load drafts.
      </p>
    );
  if (items.length === 0) return null;

  return (
    <section aria-label="Drafts" className="cs-ops-card flex flex-col gap-3 shadow-none">
      <h2 className="text-small font-semibold text-[var(--cs-ink)]">Drafts</h2>
      <ul className="flex flex-col gap-0">
        {items.map((draft) => (
          <li key={draft.id} className="cs-ops-row flex-col items-stretch gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 wrap-anywhere text-small font-medium text-[var(--cs-ink)]">
                {draft.name}
              </span>
              <div className="flex items-center gap-2">
                <Badge size="sm" color={draft.origin === "sandbox" ? "sky" : "gray"}>
                  {draft.origin === "sandbox" ? "Sandbox" : "Model"}
                </Badge>
                <Badge size="sm" color={draft.label === "private" ? "warning" : "gray"}>
                  {draft.label === "private" ? "Private draft" : "Public draft"}
                </Badge>
              </div>
            </div>
            {draft.origin === "sandbox" && (
              <p role="note" className="text-caption font-medium text-[var(--color-warning-text)]">
                {SANDBOX_NOT_CHECKED}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
