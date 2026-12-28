import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { ArrowUpRight, BookOpen01 } from "@untitledui/icons";
import { displayNumber } from "@/utils/displayNumber";
import { Badge } from "@/components/base/badges/badges";
import { LIBRARY_ADDRESS } from "../../connected/ahead";
import { pathwayName } from "../../connected/api";
import { publicationState } from "../../connected/issuerEntry";
import { withUnit } from "../../connected/moneyUnits";
import { asOfDate } from "../../connected/runFigures";
import { FOCUS, TARGET } from "../parts/classes";

type RawMetric = { value?: number | string | null; unit?: string | null };
type RawCatalogueRun = {
  id: string;
  name: string;
  issuer: string;
  ticker?: string | null;
  title: string;
  date: string;
  metrics: Record<string, RawMetric>;
};
type RawLibraryRun = {
  folder: string;
  issuerKey?: string | null;
  pathway: string | null;
  publicationVerified?: boolean;
  assessmentScope?: string;
  publishedAt?: string | null;
};
type RawLibraryIndex = {
  catalogue: { real: RawCatalogueRun[] };
  workspace: { runs: Record<string, RawLibraryRun> };
  preview?: { reason: string };
};

export type LibraryIssuerSummary = {
  name: string;
  href: string;
  libraryHref: string;
  pathway: string;
  asOf: string;
  /** The catalogue's own date text, for compact displays. */
  date: string;
  netLeverage: string | null;
  coverage: string | null;
  cash: string | null;
  state: ReturnType<typeof publicationState>;
};

type SignalLibraryValue = {
  issuers: ReadonlyMap<string, LibraryIssuerSummary>;
  linkedKeys: ReadonlyMap<string, string>;
  linksPending: boolean;
  /** Read the service's links again: an issuer write may have linked or unlinked one. */
  refreshLinks: () => void;
  inboundIssuer: string | null;
  dismissInboundIssuer: () => void;
};

const SignalLibraryContext = createContext<SignalLibraryValue | null>(null);

/** A name as the Signal store reads it (`tokens()` in src/deploy_workflow/signal/issuers.py): NFD
 * with only nonspacing marks (Mn) dropped, lower case, words of letters, digits and private-use
 * characters, one space between words. No compatibility folding: two names the store keeps apart
 * (full-width "2" and "2", "ﬁ" and "fi") stay apart here, so one never takes the other's card. */
export function normalizeKey(raw: string): string {
  const words = raw
    .normalize("NFD")
    .replace(/\p{Mn}/gu, "")
    .toLowerCase()
    .match(/[\p{L}\p{N}\p{Co}]+/gu);
  return words === null ? "" : words.join(" ");
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLibraryIndex(value: unknown): value is RawLibraryIndex {
  if (!isPlainObject(value)) return false;
  const { catalogue, workspace } = value;
  if (!isPlainObject(catalogue) || !Array.isArray(catalogue.real)) return false;
  return isPlainObject(workspace) && isPlainObject(workspace.runs);
}

function metricText(figure: RawMetric | undefined) {
  return figure?.value != null && figure.value !== "" ? withUnit(figure.value, figure.unit) : null;
}

function rankOfRun(run: RawLibraryRun): number {
  if (run.publicationVerified === true && run.assessmentScope === "standard") {
    if (run.pathway === "credit_snapshot" || run.pathway === "deep_credit_assessment") return 3;
    if (run.pathway === "lite_credit_assessment") return 2;
    if (run.pathway === "custom") return 1;
  }
  return 0;
}

/** The best published run's summary of each Library issuer, by the service's Library key. */
function buildIssuerMap(index: RawLibraryIndex): ReadonlyMap<string, LibraryIssuerSummary> {
  const runsByFolder = new Map<string, RawLibraryRun | undefined>();
  for (const run of Object.values(index.workspace.runs)) {
    if (isPlainObject(run) && typeof run.folder === "string") {
      runsByFolder.set(run.folder, runsByFolder.has(run.folder) ? undefined : run);
    }
  }
  const bestByKey = new Map<
    string,
    { catalogue: RawCatalogueRun; published: RawLibraryRun; rank: number }
  >();
  for (const catalogue of index.catalogue.real) {
    const published = runsByFolder.get(catalogue.id);
    if (!published) continue;
    const key = published.issuerKey ? `issuer:${published.issuerKey}` : `folder:${catalogue.id}`;
    const rank = rankOfRun(published);
    const existing = bestByKey.get(key);
    const better =
      !existing ||
      rank > existing.rank ||
      (rank === existing.rank && catalogue.date.localeCompare(existing.catalogue.date) > 0);
    if (better) bestByKey.set(key, { catalogue, published, rank });
  }
  const map = new Map<string, LibraryIssuerSummary>();
  for (const [key, { catalogue, published }] of bestByKey) {
    // The service's Library key: the issuer key, else the run folder.
    const libraryKey = published.issuerKey ? key.slice("issuer:".length) : published.folder;
    map.set(libraryKey, {
      name: catalogue.name,
      href: `/report/${encodeURIComponent(published.folder)}`,
      libraryHref: `/?q=${encodeURIComponent(catalogue.name)}`,
      pathway:
        (published.pathway ? pathwayName(published.pathway) : catalogue.title) ||
        "Pathway not recorded",
      asOf: asOfDate(catalogue.date),
      date: catalogue.date,
      netLeverage: metricText(catalogue.metrics["net_leverage"]),
      coverage: metricText(catalogue.metrics["coverage"]),
      cash: metricText(catalogue.metrics["cash"]),
      state: publicationState(published, Boolean(index.preview)),
    });
  }
  return map;
}

type SignalLink = { name: string; libraryKey: string };

const LINKED_ADDRESS = "/connected/signal-linked";

function isLinks(value: unknown): value is { linked: SignalLink[] } {
  return (
    isPlainObject(value) &&
    Array.isArray(value.linked) &&
    value.linked.every(
      (one) =>
        isPlainObject(one) && typeof one.name === "string" && typeof one.libraryKey === "string",
    )
  );
}

/** Reads which Library key each Signal issuer reaches; none where signed out or without Signal. */
async function readLinks(signal: AbortSignal): Promise<readonly SignalLink[]> {
  try {
    const response = await fetch(LINKED_ADDRESS, { cache: "no-store", signal });
    // 401 (signed out) and 404 (no Signal store here) mean there are no links to read.
    if (response.status === 401 || response.status === 404) return [];
    if (!response.ok) {
      console.warn(
        `Signal library bridge could not load ${LINKED_ADDRESS} (HTTP ${String(response.status)})`,
      );
      return [];
    }
    const payload: unknown = await response.json();
    if (isLinks(payload)) return payload.linked;
    console.warn(`Signal library bridge received unreadable ${LINKED_ADDRESS} payload`);
  } catch (error: unknown) {
    if (!signal.aborted) console.warn("Signal library bridge could not read issuer links.", error);
  }
  return [];
}

function resolvedLinkKeys(links: readonly SignalLink[]): ReadonlyMap<string, string> {
  const keyOfName = new Map<string, string | null>();
  for (const { name, libraryKey } of links) {
    const key = normalizeKey(name);
    if (!key) continue;
    const seen = keyOfName.get(key);
    keyOfName.set(key, seen === undefined || seen === libraryKey ? libraryKey : null);
  }
  return new Map(
    [...keyOfName].flatMap(([name, key]) => (key === null ? [] : [[name, key] as const])),
  );
}

/** Each linked Signal issuer's name pointing at its linked Library issuer's summary; nothing else
 * links a Signal issuer to the Library (the service decides: explicit link, SEC number, ticker, name). */
export function withLinks(
  byKey: ReadonlyMap<string, LibraryIssuerSummary>,
  links: readonly SignalLink[],
): ReadonlyMap<string, LibraryIssuerSummary> {
  const map = new Map<string, LibraryIssuerSummary>();
  for (const [key, libraryKey] of resolvedLinkKeys(links)) {
    const hit = byKey.get(libraryKey);
    if (hit) map.set(key, hit);
  }
  return map;
}

/** Extracts an inbound `?issuer=<name>` from either the hash route query or `window.location.search`. */
function inboundIssuerParam(
  hash: string,
  search: string = typeof window === "undefined" ? "" : window.location.search,
): string | null {
  const queryStart = hash.indexOf("?");
  const hashIssuer =
    queryStart >= 0 ? new URLSearchParams(hash.slice(queryStart + 1)).get("issuer") : null;
  const raw = hashIssuer ?? new URLSearchParams(search).get("issuer");
  const trimmed = raw?.trim() ?? "";
  return trimmed === "" ? null : trimmed;
}

/**
 * Live-only provider mounted by SignalLive: fetches `/connected/library` once non-blockingly and
 * fails open with `console.warn` if unavailable. Static App.tsx never mounts this provider.
 */
export function SignalLibraryProvider({ route, children }: { route: string; children: ReactNode }) {
  const [base, setBase] = useState<ReadonlyMap<string, LibraryIssuerSummary>>(() => new Map());
  const [links, setLinks] = useState<readonly SignalLink[]>();
  const [linksRead, setLinksRead] = useState(0);
  const refreshLinks = useCallback(() => {
    setLinksRead((count) => count + 1);
  }, []);
  // A Signal issuer's name reaches its Library issuer only through the service's link (explicit,
  // or automatic by SEC number, ticker or exact name), so Signal and Coverage agree.
  const linkedKeys = useMemo(() => resolvedLinkKeys(links ?? []), [links]);
  const issuers = useMemo(() => withLinks(base, links ?? []), [base, links]);

  useEffect(() => {
    const controller = new AbortController();
    void fetch(LIBRARY_ADDRESS, { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          console.warn(
            `Signal library bridge could not load ${LIBRARY_ADDRESS} (HTTP ${String(response.status)})`,
          );
          return;
        }
        const payload: unknown = await response.json();
        if (controller.signal.aborted) return;
        if (!isLibraryIndex(payload)) {
          console.warn(`Signal library bridge received unreadable ${LIBRARY_ADDRESS} payload`);
          return;
        }
        setBase(buildIssuerMap(payload));
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        console.warn(
          "Signal library bridge unavailable; continuing without Library unfurls.",
          error,
        );
      });
    return () => {
      controller.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void readLinks(controller.signal).then((found) => {
      if (!controller.signal.aborted) setLinks(found);
    });
    return () => {
      controller.abort();
    };
  }, [linksRead]);

  const [dismissedIssuer, setDismissedIssuer] = useState<string | null>(null);
  const rawInbound = useMemo(() => inboundIssuerParam(route), [route]);
  const inboundIssuer = rawInbound !== null && rawInbound === dismissedIssuer ? null : rawInbound;
  const dismissInboundIssuer = useCallback(() => {
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      if (url.searchParams.has("issuer")) {
        url.searchParams.delete("issuer");
        window.history.replaceState(window.history.state, "", url.toString());
      }
    }
    setDismissedIssuer(rawInbound);
  }, [rawInbound]);
  const value = useMemo<SignalLibraryValue>(
    () => ({
      issuers,
      linkedKeys,
      linksPending: links === undefined,
      refreshLinks,
      inboundIssuer,
      dismissInboundIssuer,
    }),
    [issuers, linkedKeys, links, refreshLinks, inboundIssuer, dismissInboundIssuer],
  );

  return <SignalLibraryContext value={value}>{children}</SignalLibraryContext>;
}

const EMPTY_KEYS: ReadonlyMap<string, string> = new Map();

export function useLibraryLinksPending() {
  return useContext(SignalLibraryContext)?.linksPending === true;
}

export function useLibraryIssuerKeys(): ReadonlyMap<string, string> {
  return useContext(SignalLibraryContext)?.linkedKeys ?? EMPTY_KEYS;
}

/** Looks up the Library issuer linked to a Signal name from /connected/signal-linked; returns null when absent or static. */
export function useLibraryIssuer(name: string): LibraryIssuerSummary | null {
  const bridge = useContext(SignalLibraryContext);
  if (bridge === null) return null;
  const key = normalizeKey(name);
  return key ? (bridge.issuers.get(key) ?? null) : null;
}

/** Returns unique matching Library issuers for a list of candidate names without violating hook rules. */
export function useMatchingLibraryIssuers(names: readonly string[]): LibraryIssuerSummary[] {
  const bridge = useContext(SignalLibraryContext);
  if (bridge === null || names.length === 0) return [];
  const seen = new Set<string>();
  const matched: LibraryIssuerSummary[] = [];
  for (const name of names) {
    const key = normalizeKey(name);
    const hit = key ? bridge.issuers.get(key) : undefined;
    if (hit && !seen.has(hit.href)) {
      seen.add(hit.href);
      matched.push(hit);
    }
  }
  return matched;
}

/** Whether a bridge to the Library is mounted (the live page): its absence is not "not linked". */
export function useHasLibraryBridge(): boolean {
  return useContext(SignalLibraryContext) !== null;
}

const NOOP = () => undefined;

/** Asks the bridge to read `/connected/signal-linked` again; nothing where there is no bridge (the design-reference app). */
export function useRefreshLibraryLinks(): () => void {
  return useContext(SignalLibraryContext)?.refreshLinks ?? NOOP;
}

export function useInboundIssuer(): string | null {
  return useContext(SignalLibraryContext)?.inboundIssuer ?? null;
}

export function useDismissInboundIssuer(): () => void {
  return useContext(SignalLibraryContext)?.dismissInboundIssuer ?? NOOP;
}

const ACTION_LINK = `inline-flex items-center gap-1 rounded-ds-xs px-2 text-caption font-semibold text-text-link hover:underline ${TARGET} ${FOCUS}`;

/** Compact Slack-style Credit OS Library report unfurl card; rendered only when real Library data matches. */
export function LibraryUnfurlCard({
  issuer,
  pinned = false,
  compact = false,
  showIssuer = true,
}: {
  issuer: LibraryIssuerSummary;
  pinned?: boolean;
  compact?: boolean;
  showIssuer?: boolean;
}) {
  const metrics = [
    ["Net leverage", issuer.netLeverage],
    ["Interest cover", issuer.coverage],
    ["Cash", issuer.cash],
  ] as const;

  if (compact)
    return (
      <div aria-label={`Credit OS Library report: ${issuer.name}`} className="cs-sig-assessment">
        <a href={issuer.href} className={ACTION_LINK} aria-label="Open Credit Report">
          {showIssuer ? issuer.name : "Assessment"}
          {issuer.asOf && <span>{`As of ${issuer.asOf}`}</span>}{" "}
          <ArrowUpRight aria-hidden="true" className="size-3.5" />
        </a>
        {metrics.map(([label, value]) => (
          <span key={label}>
            {label} <b className="font-mono font-medium">{displayNumber(value)}</b>
          </span>
        ))}
        <details>
          <summary className="cursor-pointer">Report details</summary>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span>{issuer.pathway}</span>
            <Badge size="sm" color={issuer.state === "Delivered" ? "brand" : "gray"}>
              {issuer.state}
            </Badge>
            <a href={issuer.libraryHref} className={ACTION_LINK}>
              View in Library
            </a>
          </div>
        </details>
      </div>
    );
  return (
    <div
      aria-label={`Credit OS Library report: ${issuer.name}`}
      className="cs-sig-unfurl mt-3 px-3.5 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <BookOpen01 aria-hidden="true" className="size-4 text-text-link" />
          <span className="cs-sig-unfurl-label">
            {pinned ? "Pinned Library Snapshot" : "Credit OS Library"}
          </span>
          <span className="text-small font-semibold text-text-primary">{issuer.name}</span>
          <Badge size="sm" color="brand">
            {issuer.pathway}
          </Badge>
          {issuer.asOf ? (
            <span className="font-mono text-caption text-text-tertiary tabular-nums">
              As of {issuer.asOf}
            </span>
          ) : null}
        </div>
        <Badge size="sm" color={issuer.state === "Delivered" ? "brand" : "gray"}>
          {issuer.state}
        </Badge>
      </div>
      <div className="mt-2 grid grid-cols-3 gap-3 rounded-ds-sm bg-surface-card px-3 py-2">
        {metrics.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <div className="text-caption text-text-tertiary">{label}</div>
            <div className="font-mono text-small font-medium text-text-primary tabular-nums">
              {displayNumber(value)}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-1.5 -ml-2 flex flex-wrap items-center gap-2">
        <a href={issuer.href} className={ACTION_LINK}>
          Open Credit Report
          <ArrowUpRight aria-hidden="true" className="size-3.5" />
        </a>
        <a href={issuer.libraryHref} className={ACTION_LINK}>
          View in Library
          <ArrowUpRight aria-hidden="true" className="size-3.5" />
        </a>
      </div>
    </div>
  );
}
