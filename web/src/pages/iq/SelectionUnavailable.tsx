function focusHeading(heading: HTMLHeadingElement | null) {
  heading?.focus();
}

export function SelectionUnavailable() {
  return (
    <section className="mx-auto grid max-w-lg justify-items-start gap-4 p-8">
      <h1 ref={focusHeading} tabIndex={-1} className="font-display text-h2">
        Unavailable
      </h1>
      <a className="cs-primary-cta min-h-9" href="/iq">
        Open research workspace
      </a>
    </section>
  );
}
