import type { ReactNode } from "react";
import { TextLink } from "../run/TextLink";

export const card =
  "cs-standard-card flex flex-col rounded-ds-lg border border-border-subtle bg-surface-card shadow-1";
export const heading = "min-w-0 font-display text-h3 text-balance wrap-anywhere text-text-primary";
export const field =
  "w-full rounded-ds-sm border border-border-control bg-surface-card px-3 py-2 text-text-primary placeholder:text-text-secondary aria-invalid:border-error-mark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
export const label = "flex min-w-0 flex-col gap-1.5 text-sm font-medium text-text-primary";

export function Breadcrumb({
  children,
  href = "/",
  root = "Library",
}: {
  children: string;
  href?: string;
  root?: string;
}) {
  return (
    <nav aria-label="Breadcrumb" className="mb-5 text-sm wrap-anywhere text-text-tertiary">
      <TextLink href={href} className="min-h-8 items-center max-[480px]:min-h-11">
        {root}
      </TextLink>
      {" / "}
      {children}
    </nav>
  );
}

export function ErrorNotice({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      className="rounded-ds-sm border border-border-hairline bg-surface-card p-3 text-small text-error-primary"
    >
      {children}
    </div>
  );
}
