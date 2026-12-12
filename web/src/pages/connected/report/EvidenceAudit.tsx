import { lazy, Suspense, useState, type ReactNode } from "react";
import { UnusedSectionsView, type AuditScope } from "./EvidenceUnusedView";

const LazyEvidenceUnusedResolved = lazy(() =>
  import("./EvidenceUnusedResolved").then((file) => ({ default: file.EvidenceUnusedResolved })),
);

function UnusedSections({ view, ...scope }: AuditScope) {
  if (!view) {
    return <UnusedSectionsView run={scope.run} entries={scope.entries} module={scope.module} />;
  }
  return (
    <Suspense
      fallback={
        <p className="text-small text-text-secondary" role="status">
          Loading unused handoff sections...
        </p>
      }
    >
      <LazyEvidenceUnusedResolved {...scope} view={view} />
    </Suspense>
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
  const [open, setOpen] = useState(initiallyOpen);
  return (
    <details
      open={open}
      onToggle={(event) => {
        setOpen(event.currentTarget.open);
      }}
      className="motion-none min-w-0 lg:col-span-12"
    >
      <summary className="cursor-pointer rounded-ds-lg border border-border-subtle bg-surface-card px-5 py-3 text-h4 font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
        Audit records
      </summary>
      {open && (
        <div className="mt-4 grid min-w-0 gap-4">
          {children}
          <UnusedSections {...scope} />
        </div>
      )}
    </details>
  );
}
