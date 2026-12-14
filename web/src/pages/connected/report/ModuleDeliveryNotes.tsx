import { ArrowRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { moduleName } from "../api";
import type { PublishedModule } from "../publishedReport";

/**
 * What delivery states about one module beyond its handoff: how many findings the evidence
 * validation module logged against it (a count by severity and one link, none of its text, D-A13),
 * and the line written when the model's context was summarised before it. Nothing when it states
 * neither.
 */
export function ModuleDeliveryNotes({
  notes,
  pathway,
}: {
  notes?: Pick<PublishedModule, "auditMarker" | "compactionLine">;
  pathway?: string | null;
}) {
  const marker = notes?.auditMarker;
  const line = notes?.compactionLine;
  if (!marker?.counts.length && !line) return null;
  return (
    <section
      aria-label="Delivery notes"
      className="flex min-w-0 flex-col gap-1.5 text-small text-text-secondary lg:col-span-12"
    >
      {marker && marker.counts.length > 0 && (
        <p className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            Audit findings:{" "}
            {marker.counts.map(([severity, count]) => `${String(count)} ${severity}`).join(", ")}
          </span>
          <Button
            href={marker.href}
            color="link-gray"
            size="sm"
            iconTrailing={ArrowRight}
            className="min-h-8 w-fit max-[480px]:min-h-11"
          >
            {moduleName("CP-5", pathway)}
          </Button>
        </p>
      )}
      {line && <p>{line}</p>}
    </section>
  );
}
