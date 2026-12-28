export type PublishedItem = {
  kind: "Desk View" | "Published Research Note" | "Credit Snapshot Edition";
  issuer: string;
  author: string;
  coverageOwner?: boolean;
  publishedAt: string;
  edition: string;
  href: string;
};

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });
const badge =
  "rounded-ds-xs border border-border-hairline bg-surface-subtle px-1 text-caption text-text-small-strong";

function isPublicationHref(href: unknown): href is string {
  if (typeof href !== "string") return false;
  // Browsers ignore tabs and newlines and treat backslashes like slashes in HTTP(S) paths.
  if (href.startsWith("/")) return !/^\/[\t\r\n]*[/\\]/u.test(href);
  return /^https?:\/\//iu.test(href) && URL.canParse(href);
}

/** Draws only publications that the library reply makes available to the current reader. */
export default function PublishedShelf({ items }: { items: readonly PublishedItem[] }) {
  if (items.length === 0) {
    return (
      <p className="max-w-[74ch] text-small text-text-small-strong">
        No published deliverables yet.
      </p>
    );
  }
  return (
    <ul
      aria-label="Published deliverables"
      className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,16rem),1fr))] gap-3"
    >
      {items.map(({ kind, issuer, author, coverageOwner, publishedAt, edition, href }) => {
        const date = Date.parse(publishedAt);
        return (
          <li
            key={`${kind}:${href}:${edition}`}
            className="grid min-w-0 content-start gap-1 rounded-ds-md border border-border-hairline bg-surface-card p-3 wrap-anywhere"
          >
            <h2 className="text-small font-medium text-text-primary">{issuer}</h2>
            <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-caption text-text-small-strong">
              <span>{author}</span>
              {coverageOwner && <span className={badge}>Coverage Owner</span>}
            </p>
            <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-caption text-text-small-strong tabular-nums">
              {Number.isFinite(date) ? (
                <time dateTime={publishedAt}>{dateFormat.format(date)}</time>
              ) : (
                <span>Publication date unavailable</span>
              )}
              <span className={badge}>{edition}</span>
            </p>
            {isPublicationHref(href) ? (
              <a
                href={href}
                aria-label={`${kind} for ${issuer}, ${edition}`}
                className="inline-flex min-h-8 min-w-8 items-center justify-self-start rounded-ds-sm text-small font-medium text-action underline-offset-4 outline-focus hover:underline focus-visible:outline-2 focus-visible:outline-offset-2"
              >
                {kind}
              </a>
            ) : (
              <span className="text-small font-medium text-text-small-strong">{kind}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
