import { PlayCircle } from "@untitledui/icons";
import { CleanEmptyState, InlineLimitation } from "../../clean-sheet/Limitations";
import { PageHeader } from "../../shell/PageHeader";

const WHY = {
  "Run activity": "There is no run history here. The library and reports are available.",
  "Run progress": "There is no run to follow here. The library and reports are available.",
  "Start run":
    "No Credit OS service is behind this preview, so it cannot start or follow a run. Library and Coverage show the saved reports.",
} as const;

/** A read-only preview holds no run records: the screen's own header, empty state, and limitation. */
export function RunReadOnly({ title }: { title: keyof typeof WHY }) {
  return (
    <div className="cs-ops-page">
      <PageHeader title={title} />
      <CleanEmptyState
        icon={PlayCircle}
        title="Runs unavailable"
        description={WHY[title]}
        action={{ label: "Back to Library", href: "/" }}
      />
      <InlineLimitation label="Preview scope">
        Published issuer reports and Coverage cohort comparisons remain available in the Library.
      </InlineLimitation>
    </div>
  );
}
