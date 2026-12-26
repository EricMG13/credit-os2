// Signal in the connected app: the Signal screens on the service's snapshot. The page sits at the
// path /signal, edge to edge in the shell, and moves between its screens on the URL hash. Only the
// connected app mounts it; the design-reference app has no service and never asks for one.
import { useCallback, useEffect, useMemo, useState } from "react";
import { AskInResearchNotes, useHasIq, useRegisterQuickItems } from "@/clean-sheet/CleanShell";
import { Button } from "@/components/base/buttons/button";
import { CrossFade } from "@/motion/CrossFade";
import type { PaletteDestination } from "../../../clean-sheet/CommandPalette";
import { useHashRoute } from "../../../route";
import { PageHeader } from "../../../shell/PageHeader";
import { SourceContext } from "../../source";
import { SignalActionsContext, SignalAsOfContext } from "../actions";
import { request, RequestError } from "../../connected/api";
import {
  finishSurfaceReturn,
  SurfaceAsk,
  type SurfaceReturn,
  useSurfaceReturn,
} from "../../connected/selectionReturn";
import { useResource } from "../../connected/useResource";
import { SignalCompanionsContext, type SignalCompanionsData } from "../companions";
import { FeedSkeleton } from "../FeedStates";
import { SignalLogosContext } from "../logos";
import { TARGET } from "../parts/classes";
import { sceneHref } from "../SignalFrame";
import { readSlice } from "../slice";
import { LIVE_SCENE } from "./hold";
import {
  normalizeKey,
  SignalLibraryProvider,
  useLibraryIssuerKeys,
  useLibraryLinksPending,
} from "./libraryBridge";
import { LiveLogos } from "./logos";
import { HOME_HREF, placeOf } from "./place";
import type { Failure } from "./service";
import { useLiveSignal } from "./useLiveSignal";

/** A full-bleed page restores the shell's padding around what is not the Signal frame. */
const PADDED = "p-4 sm:p-8";
type Portfolio = {
  key: string;
  name: string;
  portfolioScope: "standing" | "run";
  runFolder: string | null;
  asOf: string | null;
};
type CompanionReply = Pick<
  SignalCompanionsData,
  "runChanges" | "covenantQuickFilters" | "scopeIssuerKeys"
> & { portfolios: Portfolio[] };
type Watchlists = { watchlists?: { id: string; name: string }[] };
const runChangesPath = "/connected/signal/run-changes";

function portfolioOption({ key, name, portfolioScope, runFolder, asOf }: Portfolio) {
  const query = new URLSearchParams({ portfolioScope, portfolioKey: key });
  if (runFolder) query.set("runFolder", runFolder);
  return {
    value: query.toString(),
    label: [portfolioScope === "standing" ? "Standing" : "Fund", name, asOf]
      .filter(Boolean)
      .join(" · "),
  };
}

async function readWatchlists(signal: AbortSignal) {
  try {
    return (await request<Watchlists>("/connected/watchlists", { signal })).watchlists ?? [];
  } catch (error) {
    if (error instanceof RequestError && [401, 403, 404].includes(error.status)) return [];
    if (!signal.aborted) console.warn("Signal watchlists could not be loaded.", error);
    throw error;
  }
}

function CompanionsProvider({
  readOnly,
  children,
}: {
  readOnly: boolean;
  children: React.ReactNode;
}) {
  const [selection, select] = useState("");
  const scope = readOnly && selection.startsWith("watchlistId=") ? "" : selection;
  const reads = useMemo(
    () => ({
      lists: (signal: AbortSignal) => (readOnly ? Promise.resolve([]) : readWatchlists(signal)),
      base: (signal: AbortSignal) => request<CompanionReply>(runChangesPath, { signal }),
    }),
    [readOnly],
  );
  const lists = useResource(reads.lists);
  const base = useResource(reads.base);
  const scoped = useResource(
    useCallback(
      (signal: AbortSignal) =>
        scope
          ? request<CompanionReply>(`${runChangesPath}?${scope}`, { signal })
          : Promise.resolve(null),
      [scope],
    ),
  );
  const current = scope ? scoped : base;
  const keys = current.error ? [] : current.value?.scopeIssuerKeys;
  const options = [
    { value: "all", label: "All updates" },
    ...(!readOnly ? (lists.value ?? []) : []).map(({ id, name }) => ({
      value: new URLSearchParams({ watchlistId: id }).toString(),
      label: `Watchlist · ${name}`,
    })),
    ...(base.value?.portfolios ?? []).map(portfolioOption),
  ];
  const value: SignalCompanionsData = {
    scope,
    options,
    onScopeChange: (value) => {
      select(value === "all" ? "" : value);
    },
    scopeIssuerKeys: scope ? (keys ?? (current.value === undefined ? null : [])) : null,
    runChanges: current.value?.runChanges ?? [],
    covenantQuickFilters: base.value?.covenantQuickFilters ?? [],
    status: current.error
      ? "Recent run changes could not be loaded."
      : current.value === undefined
        ? "Loading recent run changes…"
        : undefined,
  };
  const available = base.value?.runChanges || options.length > 1 || base.error;
  return (
    <SignalCompanionsContext value={available ? value : null}>{children}</SignalCompanionsContext>
  );
}

function NotFound() {
  return (
    <div className={PADDED}>
      <PageHeader
        title="Page not found"
        actions={
          <Button href={HOME_HREF} className={TARGET}>
            Back to For you
          </Button>
        }
      />
      <p className="mt-6 text-body text-text-secondary">No Signal page has this address.</p>
    </div>
  );
}

/** Before the first snapshot: who is reading and what they follow is not known yet, so no frame is drawn. */
function Loading() {
  return (
    <div className={PADDED}>
      <div className="border-b border-secondary pb-4">
        <h1 className="font-display text-h1 text-balance wrap-anywhere text-text-primary">
          Signal
        </h1>
      </div>
      <FeedSkeleton />
    </div>
  );
}

/** No snapshot could be read: the sentence, the reader's reason for a slice it refused, and Retry. */
function Unread({ failure, onRetry }: { failure: Failure; onRetry: () => void }) {
  return (
    <div className={PADDED}>
      <PageHeader
        title="Signal"
        actions={
          <Button color="secondary" className={TARGET} onPress={onRetry}>
            Retry
          </Button>
        }
      />
      <p role="alert" className="mt-6 text-body text-text-secondary">
        {failure.text}
      </p>
      {failure.reason === null ? null : (
        <p className="mt-2 text-body wrap-anywhere text-text-secondary">{failure.reason}</p>
      )}
    </div>
  );
}

/** The page's logos, asked of the service while the page is drawn and given up when it goes. */
function useLogos(): LiveLogos {
  const [logos] = useState(() => new LiveLogos());
  useEffect(() => {
    logos.open();
    return () => {
      logos.close();
    };
  }, [logos]);
  return logos;
}

function SignalAsk({
  issuer,
  view,
}: {
  issuer: { id: string; name: string };
  view?: SurfaceReturn | null;
}) {
  const links = useLibraryIssuerKeys();
  const linksPending = useLibraryLinksPending();
  // The live Signal store uses local numeric room IDs. IQ uses the Library issuer key.
  const issuerId =
    links.get(normalizeKey(issuer.name)) ?? (/^\d+$/u.test(issuer.id) ? undefined : issuer.id);
  return (
    <SurfaceAsk
      view={view}
      rowId={issuer.id}
      issuerId={issuerId}
      preparing={linksPending}
      className="flex h-12 shrink-0 items-center justify-end gap-2 border-b border-secondary px-4 sm:px-8"
    >
      <AskInResearchNotes
        issuer={issuer.name}
        prompt={"Which recent Signal updates should I review for " + issuer.name + "?"}
      />
    </SurfaceAsk>
  );
}

export function SignalLive({ readOnly = false }: { readOnly?: boolean }) {
  const hasIq = useHasIq();
  const route = useHashRoute();
  const arrival = useSurfaceReturn("signal", hasIq && !readOnly);
  const logos = useLogos();
  const place = useMemo(() => placeOf(route), [route]);
  const { source, failure, actions: rawActions, asOf } = useLiveSignal(place.at, route);
  const actions = useMemo(
    () => ({
      ...rawActions,
      refresh: () => {
        logos.retryFailed();
        rawActions.refresh();
      },
    }),
    [rawActions, logos],
  );
  const scene = useMemo(() => {
    if (source === null) return undefined;
    const slice = readSlice(source.signal);
    return slice.kind === "ok"
      ? slice.data.scenes.find((item) => item.id === LIVE_SCENE)
      : undefined;
  }, [source]);
  const quickItems = useMemo<PaletteDestination[]>(() => {
    if (scene === undefined) return [];
    const { topics, groups, digests, issuers } = scene.snapshot.channels;
    return [
      ...topics.map((topic) => ({
        id: `sig-topic-${topic.id}`,
        label: `#${topic.name}`,
        href: sceneHref(scene, `topic/${encodeURIComponent(topic.id)}`),
        group: "Channels" as const,
        detail: "Signal topic",
        keywords: topic.keywords.join(" "),
      })),
      ...groups.map((group) => ({
        id: `sig-group-${group.id}`,
        label: group.name,
        href: sceneHref(scene, `group/${encodeURIComponent(group.id)}`),
        group: "Channels" as const,
        detail: "Research group",
      })),
      ...digests.map((digest) => ({
        id: `sig-digest-${digest.id}`,
        label: digest.name,
        href: sceneHref(scene, `digest/${encodeURIComponent(digest.id)}`),
        group: "Channels" as const,
        detail: "Digest",
      })),
      ...(issuers ?? []).map((issuer) => ({
        id: `sig-issuer-${issuer.id}`,
        label: issuer.name,
        href: sceneHref(scene, `issuer/${encodeURIComponent(issuer.id)}`),
        group: "Issuers" as const,
        detail: "Issuer room",
      })),
    ];
  }, [scene]);
  useRegisterQuickItems(quickItems);
  const issuerId = place.matched?.params["issuer"];
  const issuer =
    hasIq && !readOnly && issuerId !== undefined
      ? scene?.snapshot.channels.issuers?.find(({ id }) => id === issuerId)
      : undefined;
  useEffect(() => {
    const view = arrival.view;
    if (
      view &&
      (source !== null || failure !== null) &&
      (!issuer || (view.focusTarget && view.focusTarget.rowId !== issuer.id))
    ) {
      finishSurfaceReturn(document, view, true);
    }
  }, [arrival.view, source, failure, issuer]);
  if (place.matched === null) return <NotFound />;
  if (source === null && failure !== null) {
    return <Unread failure={failure} onRetry={actions.refresh} />;
  }
  return (
    <SignalLibraryProvider route={route}>
      {/* The page skeleton has no sidebar, so remove it as the Signal frame enters. */}
      {source === null && <Loading />}
      {issuer && <SignalAsk key={issuer.id} issuer={issuer} view={arrival.view} />}
      <CrossFade stateKey="snapshot" className={issuer ? "h-[calc(100%-3rem)]" : "h-full"}>
        {source === null ? null : (
          <SignalActionsContext value={actions}>
            <SignalAsOfContext value={asOf}>
              <SignalLogosContext value={logos}>
                <CompanionsProvider readOnly={readOnly}>
                  <SourceContext value={source}>
                    {place.matched.route.render(place.matched.params)}
                  </SourceContext>
                </CompanionsProvider>
              </SignalLogosContext>
            </SignalAsOfContext>
          </SignalActionsContext>
        )}
      </CrossFade>
    </SignalLibraryProvider>
  );
}
