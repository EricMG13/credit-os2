import { Suspense, type ComponentProps, useState, type ReactNode } from "react";
import { Expanding } from "@/components/kit/Expanding";
import { retryableLazy, TabLoadBoundary } from "../retryableLazy";
import type { EvidenceUnusedResolved } from "./EvidenceUnusedResolved";
import { UnusedSectionsView, type AuditScope } from "./EvidenceUnusedView";

const unusedResolved = retryableLazy<ComponentProps<typeof EvidenceUnusedResolved>>(() =>
  import("./EvidenceUnusedResolved").then((file) => ({ default: file.EvidenceUnusedResolved })),
);

function UnusedSections({ view, ...scope }: AuditScope) {
  if (!view) {
    return <UnusedSectionsView run={scope.run} entries={scope.entries} module={scope.module} />;
  }
  return (
    <TabLoadBoundary
      onRetry={() => {
        unusedResolved.reset();
      }}
    >
      <Suspense
        fallback={
          <p className="text-small text-text-secondary" role="status">
            Loading unused handoff sections...
          </p>
        }
      >
        <unusedResolved.Loaded {...scope} view={view} />
      </Suspense>
    </TabLoadBoundary>
  );
}

export function EvidenceAuditDetails({
  initiallyOpen,
  children,
  ...scope
}: AuditScope & {
  initiallyOpen: boolean;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(initiallyOpen);
  return (
    <Expanding
      summary="Audit records"
      defaultOpen={initiallyOpen}
      onOpenChange={(open) => {
        if (open) setOpened(true);
      }}
      className="min-w-0 lg:col-span-12"
      triggerClassName="w-full rounded-ds-lg! border border-border-subtle bg-surface-card px-5 py-3 text-h4 text-text-primary focus-visible:outline-focus"
    >
      {/* Defer mounting until first open so closed Audit records do not render Script checks or
          trigger eager getRun / artifact-list / unused-handoff fetches; once opened, keep mounted in
          Expanding's hidden="until-found" panel so closing and beforematch reveal work. */}
      {opened && (
        <div className="mt-4 grid min-w-0 gap-4">
          {children}
          <UnusedSections {...scope} />
        </div>
      )}
    </Expanding>
  );
}
