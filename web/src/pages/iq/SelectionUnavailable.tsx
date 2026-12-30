import { FileSearch02 } from "@untitledui/icons";

function focusHeading(heading: HTMLHeadingElement | null) {
  heading?.focus();
}

export function SelectionUnavailable() {
  return (
    <section className="mx-auto mt-24 w-full max-w-md px-4">
      <div className="grid justify-items-center gap-4 rounded-xl border border-border-subtle bg-surface-card p-8 text-center">
        <FileSearch02
          aria-hidden="true"
          className="size-10 rounded-lg bg-surface-subtle p-2 text-text-small-strong"
        />
        <h1 ref={focusHeading} tabIndex={-1} className="font-display text-h2">
          Unavailable
        </h1>
        <a className="cs-primary-cta min-h-9" href="/iq">
          Open research workspace
        </a>
      </div>
    </section>
  );
}
