import type { ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import type { NewsPackEvidence, NewsPackLink } from "../publishedReport";

const NEWS_PACK_TOKEN = /(\bnews_pack:[A-Za-z0-9._-]+\b)/gi;

export type ResolvedNewsPackLink = {
  token: string;
  href: string;
  badge: string;
  tooltip: string;
  link: NewsPackLink;
};

/**
 * Validates that a vendor portal URL is strictly an HTTPS URL with a hostname and no control or
 * whitespace characters. Never admits `javascript:`, `http://`, or malformed URLs.
 */
function safeVendorHttpsUrl(url: string | null | undefined): string | null {
  if (typeof url !== "string") return null;
  const trimmed = url.trim();
  if (!/^https:\/\//i.test(trimmed) || /[\s\u0000-\u001f\u007f]/.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:" || !parsed.hostname) return null;
    return trimmed;
  } catch {
    return null;
  }
}

function resolveNewsPackLink(
  token: string,
  newsPack: NewsPackEvidence | null | undefined,
): ResolvedNewsPackLink | null {
  if (!newsPack?.links) return null;
  const links = newsPack.links;
  let link: NewsPackLink | undefined = Object.hasOwn(links, token) ? links[token] : undefined;
  if (!link) {
    const target = token.toLowerCase();
    link = Object.values(links).find((candidate) => candidate.citationId.toLowerCase() === target);
  }
  if (!link || !Object.is(link.fetchEligible, false)) return null;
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
): ResolvedNewsPackLink[] {
  if (!newsPack?.links) return [];
  const resolved: ResolvedNewsPackLink[] = [];
  for (const [key, link] of Object.entries(newsPack.links)) {
    const item = resolveNewsPackLink(link.citationId || key, newsPack);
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
  if (!newsPack || !/news_pack:/i.test(text)) return text;
  const parts = text.split(NEWS_PACK_TOKEN);
  if (parts.length === 1) return text;
  return parts.map((part, index) => {
    if (!part) return null;
    if (/^news_pack:[A-Za-z0-9._-]+$/i.test(part)) {
      const resolved = resolveNewsPackLink(part, newsPack);
      if (resolved) {
        return <NewsPackVendorLink key={`${part}-${String(index)}`} resolved={resolved} />;
      }
    }
    return part;
  });
}
