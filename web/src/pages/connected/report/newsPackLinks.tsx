import { Fragment, type ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import {
  APPROVED_PORTAL_HOSTS,
  type NewsPackEvidence,
  type NewsPackLink,
} from "../publishedReport";

// Consume the whole citation up to whitespace or a Markdown wrapper before trimming punctuation.
const NEWS_PACK_TOKEN = /((?<![A-Za-z0-9_.:-])news_pack:[^\s\]\x60]+)/g;
const CITATION_ID = /^news_pack:[A-Za-z0-9._:-]+$/;

function citationId(raw: string): string | null {
  let end = raw.length;
  while (end > 0 && ".,;:!?)".includes(raw.charAt(end - 1))) end -= 1;
  const token = raw.slice(0, end);
  return CITATION_ID.test(token) ? token : null;
}

export function newsPackTokens(text: string): string[] {
  return Array.from(text.matchAll(NEWS_PACK_TOKEN), ([raw]) => citationId(raw)).filter(
    (token) => token !== null,
  );
}

export type ResolvedNewsPackLink = {
  token: string;
  href: string;
  badge: string;
  tooltip: string;
  link: NewsPackLink;
};

/**
 * Admits only HTTPS links to approved portals on the standard port, without userinfo or whitespace.
 */
function safeVendorHttpsUrl(url: string | null | undefined): string | null {
  if (
    typeof url !== "string" ||
    url !== url.trim() ||
    !/^https:\/\/[^/\\?#]/i.test(url) ||
    /[?#\s\\\u0000-\u001f\u007f]/.test(url)
  )
    return null;
  // Reject any userinfo delimiter in the authority, including an empty userinfo field.
  if (/^https:\/\/[^/\\?#]*@/i.test(url)) return null;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch (error) {
    if (error instanceof TypeError) return null;
    throw error;
  }
  const { protocol, hostname, username, password, port, search, hash } = parsed;
  if (protocol !== "https:" || username || password || port || search !== "" || hash !== "")
    return null;
  return APPROVED_PORTAL_HOSTS.has(hostname.toLowerCase()) ? url : null;
}

function resolveNewsPackLink(
  token: string,
  newsPack: NewsPackEvidence | null | undefined,
): ResolvedNewsPackLink | null {
  const links = newsPack?.links;
  if (!links || !Object.hasOwn(links, token)) return null;
  const link = links[token];
  if (
    !link ||
    typeof link !== "object" ||
    Array.isArray(link) ||
    ("citationId" in link && link.citationId !== token) ||
    !Object.is(link.fetchEligible, false) ||
    ![link.sourceName, link.title, link.publishedAt].every(
      (value) => value == null || typeof value === "string",
    )
  )
    return null;
  const href = safeVendorHttpsUrl(link.displayOnlyUrl);
  if (!href) return null;
  const tooltip = [link.sourceName, link.title].filter(Boolean).join(" — ") || token;
  return {
    token,
    href,
    badge: "Vendor login",
    tooltip,
    link,
  };
}

export function validNewsPackLinks(
  newsPack: NewsPackEvidence | null | undefined,
  citedTokens: ReadonlySet<string>,
): ResolvedNewsPackLink[] {
  if (!newsPack?.links) return [];
  const resolved: ResolvedNewsPackLink[] = [];
  for (const token of citedTokens) {
    const item = resolveNewsPackLink(token, newsPack);
    if (item) resolved.push(item);
  }
  return resolved;
}

export function NewsPackVendorLink({ resolved }: { resolved: ResolvedNewsPackLink }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 align-baseline">
      <a
        href={resolved.href}
        target="_blank"
        rel="noopener noreferrer"
        title={resolved.tooltip}
        className="rounded-ds-xs font-medium text-text-link underline underline-offset-2 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
      >
        {resolved.token}
      </a>
      <Badge size="sm" color="brand">
        {resolved.badge}
      </Badge>
    </span>
  );
}

/**
 * Renders `news_pack:<id>` tokens inside Evidence and the Trace drawer as safe external
 * `Vendor login` hyperlinks when present in `newsPack.links` with `fetchEligible === false` and
 * a valid `https://` URL. Unresolved or unsafe tokens remain plain opaque text.
 */
export function NewsPackText({
  text,
  newsPack,
}: {
  text: string;
  newsPack: NewsPackEvidence | null | undefined;
}): ReactNode {
  if (!newsPack || !text.includes("news_pack:")) return text;
  const parts = text.split(NEWS_PACK_TOKEN);
  if (parts.length === 1) return text;
  return parts.map((part, index) => {
    if (!part) return null;
    if (index % 2 === 1) {
      const token = citationId(part);
      const resolved = token && resolveNewsPackLink(token, newsPack);
      if (resolved) {
        return (
          <Fragment key={index}>
            <NewsPackVendorLink resolved={resolved} />
            {part.slice(resolved.token.length)}
          </Fragment>
        );
      }
    }
    return part;
  });
}
