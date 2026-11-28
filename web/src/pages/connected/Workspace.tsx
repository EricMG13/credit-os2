import { ArrowRight } from "@untitledui/icons";
import { PageHeader } from "../../shell/PageHeader";

const destinations = [
  { title: "Library", href: "/", description: "Read issuer reports and compare runs." },
  {
    title: "Start a run",
    href: "/start",
    description: "View run setup. Analysts and Admins can prepare and submit runs.",
  },
  { title: "Signal", href: "/signal", description: "Follow credit news and issuer updates." },
] as const;

export function Workspace({ signal }: { signal: boolean }) {
  return (
    <section className="mx-auto mt-4 w-full max-w-3xl sm:mt-10">
      <PageHeader title="Workspace" />
      <nav aria-label="Workspace destinations">
        <ul>
          {destinations
            .filter(({ href }) => signal || href !== "/signal")
            .map(({ title, href, description }) => (
              <li key={href} className="border-b border-border-hairline">
                <a
                  href={href}
                  aria-label={title}
                  aria-describedby={`workspace-${title.replaceAll(" ", "-")}`}
                  className="group flex min-h-20 items-center justify-between gap-4 rounded-ds-sm px-3 py-5 hover:bg-surface-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring sm:px-4"
                >
                  <div>
                    <span className="font-display text-h2 text-text-primary">{title}</span>
                    <p
                      id={`workspace-${title.replaceAll(" ", "-")}`}
                      className="mt-1 text-body text-text-secondary"
                    >
                      {description}
                    </p>
                  </div>
                  <ArrowRight aria-hidden="true" className="size-5 shrink-0 text-text-link" />
                </a>
              </li>
            ))}
        </ul>
      </nav>
    </section>
  );
}
