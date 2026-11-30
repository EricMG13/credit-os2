import { PlayCircle } from "@untitledui/icons";
import { CleanEmptyState, InlineLimitation } from "../../clean-sheet/Limitations";
import { PageHeader } from "../../shell/PageHeader";

const WHY = {
  "Run activity": "Runs are not available in a read-only preview. The library and reports are.",
  "Run progress": "Runs are not available in a read-only preview. The library and reports are.",
  "Start run":
    "This preview has no Credit OS service behind it, so it cannot start or follow a run. Library and Coverage show the saved reports.",
} as const;

/** A read-only preview holds no run records: the screen's own header, empty state, and limitation. */
export function RunReadOnly({ title }: { title: keyof typeof WHY }) {
  return (
    <div className="cs-ops-page">
      <PageHeader title={title} />
      <CleanEmptyState
        icon={PlayCircle}
        title="Unavailable in read-only preview"
        description={WHY[title]}
        action={{ label: "Back to Library", href: "/" }}
      />
      <InlineLimitation label="Preview scope">
        Published issuer reports and Coverage cohort comparisons remain available in the Library.
      </InlineLimitation>
    </div>
  );
}
