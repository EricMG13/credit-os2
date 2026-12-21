// A feed page draws stories and digest cards from its slice. Live time and market filters read
// paged stories from the service. Show folds waiting stories into the slice and rechecks
// the filtered list when one is active.
import {
  useCallback,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type Ref,
} from "react";
import { flushSync } from "react-dom";
import { MessageSquare01, Star01 } from "@untitledui/icons";
import { AnimatePresence, MotionGlobalConfig, motion, useIsPresent } from "motion/react";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { SelectMenu } from "@/components/base/select/select-menu";
import { mountInitial } from "@/motion/mountInitial";
import { ENVELOPE, SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import { useSignalActions } from "./actions";
import {
  feedScope,
  scopedEntries,
  type CovenantQuickFilterId,
  type SignalCompanionsData,
} from "./companions";
import { DigestCard } from "./DigestCard";
import {
  FeedControls,
  OrderToggle,
  type FeedFilterMeta,
  type FeedKind,
  type FeedOrder,
  type SignalMarketName,
  type SignalWindow,
} from "./FeedControls";
import { EmptyNote, FeedAlert, FeedEmpty, FeedSkeletonSwap, type EmptyContext } from "./FeedStates";
import { useDismissInboundIssuer, useInboundIssuer, useLibraryIssuer } from "./live/libraryBridge";
import { readFilteredFeed, type Failure, type FeedFilterParams } from "./live/service";
import { useOpener } from "./parts/focus";
import { FormDialog, type FormField } from "./parts/FormDialog";
import { KindKey } from "./parts/KindDot";
import { LINK, LIST_TILE } from "./parts/classes";
import { FreshnessBadge } from "./parts/FreshnessBadge";
import { PageTitle } from "./parts/PageTitle";
import { Pill } from "./parts/Pill";
import { Tags } from "./parts/Tags";
import { RunChangesRail } from "./RunChangesRail";
import { sceneHref } from "./SignalFrame";
import { useWide } from "./parts/useWide";
import { entryKey, SignalReadingPane, toggleClass, UpdateList } from "./SignalReadingPane";
import type { SignalDigestCard, SignalFreshness, SignalScene, SignalStory } from "./slice";
import { StoryCard, type FeedCardArrival, type SignalSave } from "./StoryCard";
import { writes } from "./writes";

export type FeedEntry =
  | { kind: "story"; story: SignalStory }
  | { kind: "digest"; digest: SignalDigestCard; href: string };

/**
 * A view's entries as the slice orders them; `waiting` and `older` are the ones not yet drawn.
 * With `shown`, each order holds the whole view and the page draws the first `shown` of the chosen
 * order that pass the filter; Show older then draws the rest of it. Null: the whole order is drawn.
 */
export type FeedEntries = {
  top: FeedEntry[];
  latest: FeedEntry[];
  waiting: { label: string; entries: FeedEntry[] } | null;
  older: FeedEntry[];
  shown?: number | null;
};

/**
 * A topic's or an issuer's view's own header parts: the follow state, the keywords a topic follows
 * and, for an issuer a writer gave a library key, where "Open in Library" goes: the linked issuer's
 * report where the service links the issuer (explicitly or by SEC number, ticker or name), else
 * `library`.
 */
export type FeedTopic = {
  on: boolean;
  onToggle: () => void;
  keywords: string[];
  library?: string | null;
  /** An issuer's page: its name, which the service's link may take to the issuer's report (R17-37). */
  issuer?: string;
};

function FeedHeader({
  title,
  titleRef,
  freshness,
  sourcesHref,
  topic,
}: {
  title: string;
  titleRef: Ref<HTMLHeadingElement>;
  freshness: SignalFreshness;
  sourcesHref: string | null;
  topic: FeedTopic | null;
}) {
  const linked = useLibraryIssuer(topic?.issuer ?? "");
  const library = linked?.href ?? topic?.library ?? null;
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <PageTitle titleRef={titleRef}>{title}</PageTitle>
        {topic === null ? null : (
          <Button
            color={topic.on ? "secondary" : "tertiary"}
            size="sm"
            iconLeading={<Star01 data-icon className={topic.on ? "fill-current" : undefined} />}
            aria-pressed={topic.on}
            onPress={topic.onToggle}
          >
            {topic.on ? "Following" : "Follow"}
          </Button>
        )}
        {library === null ? null : (
          <Button
            color="link-gray"
            size="sm"
            href={library}
            // A text link's own box is 20px tall; a control is 32px.
            className="min-h-8 min-w-8"
          >
            Open in Library
          </Button>
        )}
        {freshness.failing && sourcesHref ? (
          <a
            href={sourcesHref}
            className="inline-flex min-h-8 items-center rounded-ds-sm underline underline-offset-2"
            title="View failing sources"
          >
            <FreshnessBadge freshness={freshness} />
          </a>
        ) : (
          <FreshnessBadge freshness={freshness} />
        )}
      </div>
      {topic === null || topic.keywords.length === 0 ? null : (
        <div className="mt-3">
          <Tags tags={topic.keywords} label="Topic keywords" />
        </div>
      )}
    </>
  );
}

/** Client-side fallback market/window filter for offline sample scenes. */
function matchesOfflineFilters(
  entry: FeedEntry,
  windowFilter: SignalWindow | null,
  market: { tag: string; phrase: RegExp } | null,
): boolean {
  if (windowFilter === null && market === null) return true;
  if (entry.kind === "digest") return false;
  const { story } = entry;
  if (market !== null) {
    const hit =
      story.tags.some((tag) => tag.toLowerCase() === market.tag) ||
      market.phrase.test(story.headline) ||
      market.phrase.test(story.summary ?? "");
    if (!hit) return false;
  }
  if (windowFilter === "1W" && story.time !== null) {
    const daysMatch = /^(\d+)\s*d\s+ago$/i.exec(story.time.trim());
    if (daysMatch && Number(daysMatch[1]) > 7) return false;
  }
  return true;
}

type FeedFilters = {
  kind: FeedKind;
  needle: string;
  windowFilter: SignalWindow | null;
  marketFilter: SignalMarketName | null;
  issuerId: string | null;
};

function hasIssuer(entry: FeedEntry, issuerId: string) {
  return entry.kind === "story" && entry.story.issuers.some((issuer) => issuer.id === issuerId);
}

/** Stories of the chosen kind matching the selected issuer or search text. */
function visible(
  entries: FeedEntry[],
  { kind, needle: query, windowFilter, marketFilter, issuerId }: FeedFilters,
): FeedEntry[] {
  const needle = query.toLowerCase().trim();
  // Every whitespace-split term must appear, in any order, as the server's search does.
  const terms = needle.split(/\s+/u).filter((term) => term !== "");
  // The market choices are fixed labels. Match a whole phrase so CLOs does not match “close”.
  const market =
    marketFilter === null
      ? null
      : { tag: marketFilter.toLowerCase(), phrase: new RegExp(`\\b${marketFilter}\\b`, "iu") };
  return entries.filter((entry) => {
    if (!matchesOfflineFilters(entry, windowFilter, market)) return false;
    if (entry.kind === "digest") return kind === "all" && needle === "" && issuerId === null;
    const { story } = entry;
    if (kind !== "all" && story.kind !== kind) return false;
    if (issuerId !== null) return hasIssuer(entry, issuerId);
    if (needle === "") return true;
    const issuers = story.issuers.map((issuer) => issuer.name);
    const fields = [
      story.headline,
      story.summary ?? "",
      story.source.name,
      ...story.tags,
      ...issuers,
    ];
    const haystack = fields.join(" ").toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}

type FeedArrival = { kind: "reveal" | "older" | "more"; keys: ReadonlySet<string> };

function newEntryKeys(candidates: FeedEntry[], previous: FeedEntry[]) {
  const existing = new Set(previous.map(entryKey));
  return new Set(candidates.map(entryKey).filter((key) => !existing.has(key)));
}

function useFeedArrival(context: string, empty: boolean) {
  const [state, setState] = useState({
    context,
    scope: 0,
    layoutRevision: 0,
    arrival: null as FeedArrival | null,
  });
  if (state.context !== context || (empty && state.arrival !== null)) {
    // Re-listing or emptying discards old cues without triggering layout projection on retained cards.
    setState({ ...state, context, scope: state.scope + 1, arrival: null });
  }
  const record = useCallback((scope: number, arrival: FeedArrival) => {
    setState((current) => {
      if (current.scope !== scope) return current;
      if (arrival.keys.size === 0) {
        return current.arrival === null ? current : { ...current, arrival: null };
      }
      return { ...current, arrival, layoutRevision: current.layoutRevision + 1 };
    });
  }, []);
  return { ...state, record };
}

/** The entries in the order given; none means nothing is drawn yet. */
function EntryList({
  entries,
  scene,
  writer,
  save,
  onShared,
  listRef,
  arrival,
  layoutRevision,
}: {
  entries: FeedEntry[];
  scene: SignalScene;
  writer: boolean;
  save: SignalSave;
  onShared: () => void;
  listRef: Ref<HTMLDivElement>;
  arrival: FeedArrival | null;
  layoutRevision: number;
}) {
  if (entries.length === 0) return null;
  let appendIndex = 0;
  return (
    <>
      <KindKey
        stories={entries.flatMap((entry) => (entry.kind === "story" ? [entry.story] : []))}
      />
      <div ref={listRef} className={`mt-4 ${LIST_TILE}`}>
        {entries.map((entry) => {
          const key = entryKey(entry);
          const cue: FeedCardArrival | undefined = arrival?.keys.has(key)
            ? arrival.kind === "more"
              ? appendIndex++
              : arrival.kind
            : undefined;
          return entry.kind === "story" ? (
            <StoryCard
              key={entry.story.id}
              story={entry.story}
              scene={scene}
              writer={writer}
              save={save}
              onShared={onShared}
              arrival={cue}
              layoutRevision={layoutRevision}
            />
          ) : (
            <DigestCard
              key={entry.digest.id}
              digest={entry.digest}
              href={entry.href}
              arrival={cue}
              layoutRevision={layoutRevision}
            />
          );
        })}
      </div>
    </>
  );
}

/** The stories that pass the filter; when none does, the words for why: the search, the kind, or an empty view. */
function FeedResult({
  loading,
  ...result
}: Parameters<typeof ReadyFeedResult>[0] & { loading: boolean }) {
  return (
    <FeedSkeletonSwap loading={loading}>
      <ReadyFeedResult {...result} />
    </FeedSkeletonSwap>
  );
}

function ReadyFeedResult({
  hasEntries,
  kind,
  needle,
  filtered,
  empty,
  children,
  scoped,
}: {
  scoped: boolean;
  hasEntries: boolean;
  kind: FeedKind;
  needle: string;
  filtered: boolean;
  empty: EmptyContext;
  children: ReactNode;
}) {
  if (hasEntries) return children;
  if (needle !== "") {
    return (
      <EmptyNote
        title={`No story matches ${needle}`}
        hint="Check the spelling or clear the search."
      />
    );
  }
  if (kind !== "all") {
    return <EmptyNote title="No stories of this kind here" hint="Choose All to see every kind." />;
  }
  if (scoped) return <EmptyNote title="No stories in this scope" hint={null} />;
  if (filtered) {
    return (
      <EmptyNote
        title="No matching stories"
        hint="Widen the time window or clear the market filter."
      />
    );
  }
  return <FeedEmpty context={empty} />;
}

function WaitingPill({ label, onReveal }: { label: string; onReveal: () => void }) {
  const present = useIsPresent();
  if (!present && MotionGlobalConfig.skipAnimations) return null;
  return (
    <motion.div
      className={
        present
          ? "mt-4 flex justify-center"
          : "absolute inset-x-0 top-0 z-10 mt-4 flex justify-center"
      }
      data-motion={present ? "" : "leaving"}
      inert={!present}
      aria-hidden={!present || undefined}
      initial={mountInitial({ y: -8, opacity: 0 })}
      animate={{ y: 0, opacity: 1 }}
      exit={{ y: -8, opacity: 0, transition: SPRING }}
      transition={ENVELOPE}
    >
      <Pill label={label} action="Show" onAction={onReveal} />
    </motion.div>
  );
}

function FeedNotices({
  waiting,
  waitingVisible,
  onReveal,
  error,
  retry,
  shared,
}: {
  waiting: FeedEntries["waiting"];
  waitingVisible: boolean;
  onReveal: () => void;
  error: "unreachable" | "request" | "unreadable" | null;
  retry?: () => void;
  shared: number;
}) {
  const live = useSignalActions() !== null;
  const pill =
    waiting === null || waitingVisible ? null : (
      <WaitingPill label={waiting.label} onReveal={onReveal} />
    );
  return (
    <>
      {/* Always on the page, so a pill that arrives with a later read is announced. */}
      <div aria-live="polite" className="relative flow-root">
        <AnimatePresence initial={false}>{pill}</AnimatePresence>
      </div>
      {error === null ? null : <FeedAlert error={error} retry={retry} />}
      <div aria-live="polite">
        {shared === 0 ? null : (
          <div key={shared} className="mt-4">
            <Alert
              tone="success"
              title={live ? "The story was shared." : "Sample data: the story was not shared."}
            />
          </div>
        )}
      </div>
    </>
  );
}

function OlderStories({
  loading,
  more,
  onShow,
}: {
  loading: boolean;
  /** Something waits behind the button. */
  more: boolean;
  onShow: () => void;
}) {
  if (loading || !more) return null;
  return (
    <div className="mt-4 flex justify-center">
      <Button color="secondary" size="sm" onPress={onShow}>
        Show older
      </Button>
    </div>
  );
}

const EMPTY_SCREEN: { first: FeedEntry[]; rest: FeedEntry[] } = { first: [], rest: [] };

/**
 * What the list draws and what Show older would add. The filter and the search take the whole of
 * the chosen order; where the view says how many to show, the first that many of what passes are
 * drawn and the rest of it waits behind Show older, ahead of the view's `older`.
 */
function entriesOnScreen(
  entries: FeedEntries,
  order: FeedOrder,
  revealed: boolean,
  filter: FeedFilters,
): { first: FeedEntry[]; rest: FeedEntry[] } {
  const pass = (list: FeedEntry[]) => visible(list, filter);
  const waiting = revealed && entries.waiting !== null ? entries.waiting.entries : [];
  const listed = pass([...waiting, ...entries[order]]);
  // Stories shown from the pill are drawn as well as what was: nothing leaves the foot of the list.
  const count = entries.shown == null ? listed.length : entries.shown + waiting.length;
  return { first: listed.slice(0, count), rest: [...listed.slice(count), ...pass(entries.older)] };
}

/**
 * Show older is offered while something waits behind it: more of the chosen order that passes the
 * filter, or, as before the view said how many to show, any entry in `older` whatever the filter.
 */
function moreWaits(entries: FeedEntries, rest: FeedEntry[]): boolean {
  return (entries.shown ?? null) === null ? entries.older.length > 0 : rest.length > 0;
}

function restoreFeedFocus(
  focusAt: number | "title" | null,
  title: HTMLHeadingElement | null,
  list: HTMLDivElement | null,
): void {
  if (focusAt === null) return;
  const row = focusAt === "title" ? null : list?.children[focusAt];
  const target = row instanceof HTMLButtonElement ? row : row?.querySelector("h2");
  (target ?? title)?.focus();
}

function useFeedFocus(revealed: boolean, olderShown: boolean, loading: boolean) {
  const list = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const lastFocused = useRef(0);
  const [focusRequest, setFocusRequest] = useState<{
    version: number;
    target: number | "title";
  } | null>(null);
  useEffect(() => {
    if (loading || focusRequest === null || focusRequest.version === lastFocused.current) return;
    lastFocused.current = focusRequest.version;
    restoreFeedFocus(focusRequest.target, title.current, list.current);
  }, [focusRequest, revealed, olderShown, loading]);
  const setFocusAt = useCallback((target: number | "title") => {
    setFocusRequest((request) => ({ version: (request?.version ?? 0) + 1, target }));
  }, []);
  return { list, title, setFocusAt };
}

type ServerFilterState = {
  key: string;
  entries: FeedEntry[];
  snapshotStories: SignalStory[];
  meta: FeedFilterMeta | null;
  nextBefore: string | null;
  loadedOlder: boolean;
  revealRetry: FilteredReveal | null;
  loadingMore: boolean;
  error: "unreachable" | "request" | "unreadable" | null;
};

type FilteredReveal = {
  filterKey: string;
  waitingIds: ReadonlySet<string>;
  earlierCount: number;
};

function reconcileFilteredEntries(entries: FeedEntry[], freshStories: SignalStory[]): FeedEntry[] {
  const fresh = new Map(freshStories.map((story) => [story.id, story]));
  return entries.map((entry) => {
    if (entry.kind !== "story") return entry;
    const story = fresh.get(entry.story.id);
    if (!story) return entry;
    const issuers = story.ai ? story.issuers : story.issuers.map(({ id, name }) => ({ id, name }));
    return { kind: "story", story: { ...story, issuers } };
  });
}

async function readFilteredListing(
  stop: AbortSignal,
  params: FeedFilterParams,
  existingById: ReadonlyMap<string, SignalStory>,
  reveal: FilteredReveal | null,
) {
  const cards = new Map<string, SignalStory>();
  let earlierCount = 0;
  let nextBefore: string | null = null;
  let meta: FeedFilterMeta | null = null;
  let failure: Failure | null = null;
  let loadedOlder = false;
  do {
    const result = await readFilteredFeed(
      stop,
      { ...params, before: nextBefore ?? undefined },
      existingById,
    );
    if (!result.ok) {
      failure = result.failure;
      break;
    }
    loadedOlder ||= nextBefore !== null;
    const previousCount = cards.size;
    for (const story of result.cards) {
      if (!cards.has(story.id) && !reveal?.waitingIds.has(story.id)) earlierCount += 1;
      cards.set(story.id, story);
    }
    nextBefore = result.nextBefore;
    meta = {
      totalMatching: result.totalMatching,
      truncated: result.truncated,
      lanesStatus: result.lanesStatus,
    };
    // Fresh cursors recheck earlier rows without carrying forward cards from an old response.
    if (cards.size === previousCount) break;
  } while (!stop.aborted && nextBefore !== null && earlierCount < (reveal?.earlierCount ?? 0));
  if (failure?.unauthorized) {
    return { cards: [], nextBefore: null, meta: null, loadedOlder: false, failure };
  }
  return { cards: [...cards.values()], nextBefore, meta, loadedOlder, failure };
}

function useFeedView(
  scene: SignalScene,
  entries: FeedEntries,
  startOn: FeedOrder,
  issuerRoom: boolean,
  serverView: string | undefined,
  scope: {
    key: string;
    pending: boolean;
    matches: ReturnType<typeof feedScope>;
    listMode: boolean;
    loading: boolean;
  },
) {
  const actions = useSignalActions();
  const fold = actions?.reveal;
  const readUnauthorized = actions?.readUnauthorized;
  const rawInbound = useInboundIssuer();
  const dismissInboundIssuer = useDismissInboundIssuer();
  const inboundIssuer = issuerRoom ? null : rawInbound;
  const [prevInbound, setPrevInbound] = useState(inboundIssuer);
  const [order, setOrder] = useState<FeedOrder>(startOn);
  const [kind, setKind] = useState<FeedKind>("all");
  const [query, setQuery] = useState(inboundIssuer ?? "");
  const [windowFilter, setWindowFilter] = useState<SignalWindow | null>(null);
  const [marketFilter, setMarketFilter] = useState<SignalMarketName | null>(null);
  const [filterRevision, setFilterRevision] = useState(0);
  const reloadFiltered = () => {
    setFilterRevision((revision) => revision + 1);
  };
  const [issuerId, setIssuerId] = useState<string | null>(null);
  if (inboundIssuer !== prevInbound) {
    setPrevInbound(inboundIssuer);
    setIssuerId(null);
    setQuery(inboundIssuer ?? "");
  }
  const [revealed, setRevealed] = useState(false);
  const [olderShown, setOlderShown] = useState(false);
  const { waiting } = entries;
  const needle = query.trim();
  const deferredQuery = useDeferredValue(query);
  const deferredNeedle = deferredQuery.trim();
  const deferredFilters = useMemo(
    () => ({ kind, needle: deferredNeedle, windowFilter, marketFilter, issuerId }),
    [kind, deferredNeedle, windowFilter, marketFilter, issuerId],
  );
  const { matches, pending: scopePending } = scope;
  const matchesServerEntry = useCallback(
    (entry: FeedEntry) =>
      (matches === null || matches(entry)) && (issuerId === null || hasIssuer(entry, issuerId)),
    [matches, issuerId],
  );
  // An exact issuer selection uses the stable id on each returned card.
  const serverQuery = issuerId === null ? needle : "";

  const snapshotStories = scene.snapshot.feed.stories;
  const snapshotRef = useRef({ snapshotStories, existingById: new Map<string, SignalStory>() });
  const matchRef = useRef(matchesServerEntry);
  useLayoutEffect(() => {
    matchRef.current = matchesServerEntry;
  }, [matchesServerEntry]);
  useLayoutEffect(() => {
    const existingById = new Map(snapshotStories.map((story) => [story.id, story]));
    snapshotRef.current = { snapshotStories, existingById };
  }, [snapshotStories]);
  const serverFiltered =
    actions !== null &&
    serverView !== undefined &&
    (windowFilter !== null || marketFilter !== null);
  const activeFilters = serverFiltered
    ? { kind, needle, windowFilter, marketFilter, issuerId }
    : deferredFilters;
  const policy =
    scene.snapshot.policyEpoch ??
    scene.snapshot.settings.sources
      .filter(({ kind }) => kind === "Vendor email")
      .map((source) => [source.id, source.aiPermitted, source.sharedExcerptPermitted]);
  const aiAvailable = scene.snapshot.settings.ai.state === "on";
  const filterKey =
    serverFiltered && !scopePending
      ? JSON.stringify([
          serverView,
          windowFilter,
          marketFilter,
          kind,
          serverQuery,
          issuerId,
          scope.key,
          policy,
          aiAvailable,
        ])
      : null;
  const requestKey = filterKey === null ? null : JSON.stringify([filterKey, filterRevision]);
  const [serverState, setServerState] = useState<ServerFilterState | null>(null);
  const moreAbort = useRef<AbortController | null>(null);
  const pendingReveal = useRef<FilteredReveal | null>(null);
  const serverReady = requestKey !== null && serverState?.key === requestKey;
  const serverLoading = requestKey !== null && !serverReady;
  const { list, title, setFocusAt } = useFeedFocus(revealed, olderShown, serverLoading);
  if (serverState && serverState.key !== requestKey) {
    setServerState(null);
  } else if (serverState && serverState.snapshotStories !== snapshotStories) {
    setServerState({
      ...serverState,
      snapshotStories,
      entries: reconcileFilteredEntries(serverState.entries, snapshotStories),
    });
  }
  const { first, rest } = useMemo(
    () =>
      serverFiltered ? EMPTY_SCREEN : entriesOnScreen(entries, order, revealed, deferredFilters),
    [serverFiltered, entries, order, revealed, deferredFilters],
  );
  const shown = serverFiltered
    ? serverReady
      ? serverState.entries.filter(matchesServerEntry)
      : []
    : olderShown
      ? [...first, ...rest]
      : first;
  const {
    scope: arrivalScope,
    arrival,
    layoutRevision,
    record: recordArrival,
  } = useFeedArrival(
    JSON.stringify([
      scope.key,
      scope.listMode,
      scope.pending,
      scope.loading,
      activeFilters,
      order,
      requestKey,
    ]),
    shown.length === 0,
  );
  const arrivalScopeRef = useRef(arrivalScope);
  useLayoutEffect(() => {
    arrivalScopeRef.current = arrivalScope;
  }, [arrivalScope]);

  useEffect(() => {
    moreAbort.current?.abort();
    moreAbort.current = null;
    const reveal = pendingReveal.current?.filterKey === filterKey ? pendingReveal.current : null;
    pendingReveal.current = null;
    if (requestKey === null || serverView === undefined) return;
    const effectScope = arrivalScopeRef.current;
    const controller = new AbortController();
    const started = snapshotRef.current;
    void readFilteredListing(
      controller.signal,
      {
        view: serverView,
        window: windowFilter ?? undefined,
        market: marketFilter ?? undefined,
        kind: kind === "all" ? undefined : kind,
        q: serverQuery || undefined,
      },
      started.existingById,
      reveal,
    ).then(({ cards, nextBefore, meta, loadedOlder, failure }) => {
      if (controller.signal.aborted) return;
      // Motion starts CrossFade fades in a passive effect; a sync commit makes React run those
      // effects in the same task so both fades exist before the next frame.
      flushSync(() => {
        if (failure?.unauthorized) readUnauthorized?.(failure.text);
        const loaded: FeedEntry[] = cards.map((story) => ({ kind: "story", story }));
        const latest = snapshotRef.current.snapshotStories;
        const entries =
          latest === started.snapshotStories ? loaded : reconcileFilteredEntries(loaded, latest);
        setServerState({
          key: requestKey,
          snapshotStories: latest,
          entries,
          meta,
          nextBefore,
          loadedOlder,
          revealRetry: failure && !failure.unauthorized ? reveal : null,
          loadingMore: false,
          error: failure?.kind ?? null,
        });
        if (!failure && reveal !== null) {
          const revealedEntries = entries.filter(matchRef.current);
          const keys = new Set(
            revealedEntries
              .filter((entry) => entry.kind === "story" && reveal.waitingIds.has(entry.story.id))
              .map(entryKey),
          );
          recordArrival(effectScope, { kind: "reveal", keys });
          const index = revealedEntries.findIndex((entry) => keys.has(entryKey(entry)));
          setFocusAt(index < 0 ? "title" : index);
        }
      });
    });
    return () => {
      controller.abort();
      moreAbort.current?.abort();
      moreAbort.current = null;
    };
  }, [
    filterKey,
    requestKey,
    serverView,
    windowFilter,
    marketFilter,
    kind,
    serverQuery,
    readUnauthorized,
    recordArrival,
    setFocusAt,
  ]);

  const reveal = () => {
    if (filterKey === null) {
      const waitingEntries = visible(waiting?.entries ?? [], activeFilters);
      recordArrival(arrivalScope, {
        kind: "reveal",
        keys: newEntryKeys(waitingEntries, shown),
      });
      setFocusAt(waitingEntries.length > 0 ? 0 : "title");
    } else {
      const waitingIds = new Set(
        waiting?.entries.flatMap((entry) => (entry.kind === "story" ? [entry.story.id] : [])),
      );
      if (serverReady) {
        for (const entry of serverState.entries) {
          if (entry.kind === "story") waitingIds.delete(entry.story.id);
        }
      }
      pendingReveal.current = {
        filterKey,
        waitingIds,
        earlierCount: serverReady
          ? Math.max(
              serverState.revealRetry?.earlierCount ?? 0,
              serverState.loadedOlder ? serverState.entries.length : 0,
            )
          : 0,
      };
      reloadFiltered();
    }
    if (fold === undefined) setRevealed(true);
    else fold();
  };
  const showOlder = () => {
    // Focus goes to the first entry the button adds; where none passes the filter, to the title.
    setFocusAt(rest.length > 0 ? shown.length : "title");
    recordArrival(arrivalScope, { kind: "older", keys: newEntryKeys(rest, shown) });
    setOlderShown(true);
  };
  const loadMore = () => {
    if (
      !serverFiltered ||
      !serverReady ||
      serverState.nextBefore === null ||
      serverState.loadingMore
    ) {
      return;
    }
    moreAbort.current?.abort();
    const controller = new AbortController();
    moreAbort.current = controller;
    const activeKey = requestKey;
    const moreScope = arrivalScope;
    const cursor = serverState.nextBefore;
    const started = snapshotRef.current;
    setServerState((prev) =>
      prev && prev.key === activeKey ? { ...prev, loadingMore: true, error: null } : prev,
    );
    void readFilteredFeed(
      controller.signal,
      {
        view: serverView,
        window: windowFilter ?? undefined,
        market: marketFilter ?? undefined,
        kind: kind === "all" ? undefined : kind,
        q: serverQuery || undefined,
        before: cursor,
      },
      started.existingById,
    ).then((result) => {
      if (controller.signal.aborted) return;
      if (!result.ok && result.failure.unauthorized) readUnauthorized?.(result.failure.text);
      const latest = snapshotRef.current.snapshotStories;
      const seen = new Set(serverState.entries.map(entryKey));
      const added: FeedEntry[] = result.ok
        ? result.cards
            .map((story): FeedEntry => ({ kind: "story", story }))
            .filter((entry) => !seen.has(entryKey(entry)))
        : [];
      recordArrival(moreScope, { kind: "more", keys: new Set(added.map(entryKey)) });
      setServerState((prev) => {
        if (!prev || prev.key !== activeKey) return prev;
        if (!result.ok && result.failure.unauthorized) {
          return {
            ...prev,
            entries: [],
            meta: null,
            nextBefore: null,
            loadedOlder: false,
            loadingMore: false,
            error: result.failure.kind,
          };
        }
        if (!result.ok) return { ...prev, loadingMore: false, error: result.failure.kind };
        const current =
          prev.snapshotStories === latest
            ? prev.entries
            : reconcileFilteredEntries(prev.entries, latest);
        const prevKeys = new Set(current.map(entryKey));
        const freshAdded = added.filter((entry) => !prevKeys.has(entryKey(entry)));
        const next =
          started.snapshotStories === latest
            ? freshAdded
            : reconcileFilteredEntries(freshAdded, latest);
        return {
          ...prev,
          snapshotStories: latest,
          entries: [...current, ...next],
          meta: {
            totalMatching: result.totalMatching,
            truncated: result.truncated,
            lanesStatus: result.lanesStatus,
          },
          nextBefore: result.nextBefore,
          loadedOlder: true,
          loadingMore: false,
          error: null,
        };
      });
    });
  };

  const retryFiltered = () => {
    if (!serverReady) return;
    if (serverState.revealRetry) {
      pendingReveal.current = serverState.revealRetry;
      reloadFiltered();
    } else if (serverState.nextBefore !== null) {
      loadMore();
    } else {
      reloadFiltered();
    }
  };

  const saveAccepted = (id: string, saved: boolean) => {
    if (serverView === "saved") {
      reloadFiltered();
      return;
    }
    setServerState((prev) => {
      if (!prev || prev.key !== requestKey) return prev;
      const entries = prev.entries.map((entry) =>
        entry.kind === "story" && entry.story.id === id
          ? { ...entry, story: { ...entry.story, saved } }
          : entry,
      );
      return { ...prev, entries };
    });
  };
  const changeQuery = (value: string) => {
    setIssuerId(null);
    setQuery(value);
  };
  const showIssuer = (issuer: SignalStory["issuers"][number]) => {
    setIssuerId(issuer.id);
    setQuery(issuer.name);
  };
  const meta = serverReady ? serverState.meta : null;
  const locallyScoped = matches !== null || issuerId !== null;
  const filterMeta =
    meta && locallyScoped ? { ...meta, totalMatching: meta.truncated ? null : shown.length } : meta;
  return {
    inboundIssuer,
    header: { order, setOrder },
    filter: {
      kind,
      setKind,
      query,
      setQuery: changeQuery,
      needle: activeFilters.needle,
      windowFilter,
      setWindowFilter,
      marketFilter,
      setMarketFilter,
      serverFiltered,
      filterMeta,
      serverLoading: serverLoading || scopePending,
      serverError: serverFiltered && serverReady ? serverState.error : null,
      loadingMore: serverFiltered && serverReady ? serverState.loadingMore : false,
      hasMoreServer:
        serverFiltered &&
        serverReady &&
        serverState.meta?.truncated === true &&
        serverState.nextBefore !== null &&
        serverState.revealRetry === null,
    },
    listing: {
      waiting,
      shown,
      more: serverFiltered ? false : moreWaits(entries, rest),
      revealed,
      olderShown,
      arrival,
      layoutRevision,
    },
    actions: {
      reveal,
      showOlder,
      loadMore,
      retryFiltered,
      dismissInboundIssuer,
      saveAccepted,
      showIssuer,
    },
    refs: { list, title },
  };
}

function QuickNoteBar({ scene }: { scene: SignalScene }) {
  const actions = useSignalActions();
  const opener = useOpener();
  const [open, setOpen] = useState(false);
  const { groups } = scene.snapshot;
  if (actions === null || groups.length === 0) return null;
  const groupField: FormField = {
    key: "group",
    kind: "choice",
    label: "Group",
    options: groups.map((group) => ({ id: group.id, label: group.name })),
    value: groups[0]?.id ?? "",
  };
  const noteField: FormField = {
    key: "note",
    kind: "area",
    label: "Research note",
    maxLength: 4000,
    missing: "Write a note to start the thread.",
  };
  return (
    <div className="cs-sig-composer-bar mt-4 flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="min-w-0">
        <p className="text-small font-medium text-text-primary">Quick research note</p>
        <p className="text-caption text-text-small-strong">
          Start a desk thread in a research group.
        </p>
      </div>
      <Button
        color="secondary"
        size="sm"
        iconLeading={MessageSquare01}
        onPress={() => {
          opener.remember();
          setOpen(true);
        }}
      >
        New thread
      </Button>
      <FormDialog
        open={open}
        title="New research note"
        intro="Starts a live thread in the selected research group."
        fields={[groupField, noteField]}
        action="Start thread"
        onSend={({ text }) => {
          const groupId = groups.find((group) => group.id === text["group"])?.id ?? groups[0]?.id;
          if (!groupId) return Promise.resolve("Choose a research group.");
          return actions
            .write(writes.thread(groupId, null, (text["note"] ?? "").trim()))
            .then((answer) => answer.refusal);
        }}
        onClose={() => {
          setOpen(false);
        }}
        onGone={opener.restore}
      />
    </div>
  );
}

function InboundIssuerBanner({
  scene,
  issuer,
  onOpenRoom,
  onClear,
}: {
  scene: SignalScene;
  issuer: string;
  onOpenRoom: () => void;
  onClear: () => void;
}) {
  const channel = scene.snapshot.channels.issuers?.find(
    (item) => item.name.toLowerCase() === issuer.toLowerCase(),
  );
  return (
    <div
      role="status"
      className="cs-sig-filter-banner mt-4 flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-small"
    >
      <span>
        Filtered from Credit OS Library: <strong className="font-semibold">{issuer}</strong>
      </span>
      <div className="flex flex-wrap items-center gap-3">
        {channel === undefined ? null : (
          <a
            href={sceneHref(scene, `issuer/${encodeURIComponent(channel.id)}`)}
            className={LINK}
            onClick={onOpenRoom}
          >
            Open issuer room
          </a>
        )}
        <Button size="sm" color="secondary" onPress={onClear}>
          Clear filter
        </Button>
      </div>
    </div>
  );
}

export function FeedPage({
  scene,
  title: heading,
  freshness,
  entries,
  startOn,
  switchable,
  writer,
  save,
  loading,
  error,
  empty,
  topic,
  issuerRoom = false,
  serverView,
  companions,
  linkedKeys,
}: {
  scene: SignalScene;
  title: string;
  freshness: SignalFreshness;
  /** The order the view starts on; with `switchable` false it is the only order. */
  startOn: FeedOrder;
  entries: FeedEntries;
  switchable: boolean;
  writer: boolean;
  /** The saved choice by story id, kept above the list so a filter does not forget it. */
  save: SignalSave;
  /** The feed is still loading: the skeleton stands in for the list. */
  loading: boolean;
  error: "unreachable" | "request" | "unreadable" | null;
  empty: EmptyContext;
  /** Set on a topic's or an issuer's view only. */
  topic: FeedTopic | null;
  /** True on an issuer room so inbound `?issuer=` filtering and banner never render inside it. */
  issuerRoom?: boolean;
  /** Server-side `/signal/api/feed?view=` identifier for live window/market filtering. */
  serverView?: string;
  companions?: SignalCompanionsData | null;
  linkedKeys?: ReadonlyMap<string, string>;
}) {
  // In the sample Share to group writes nothing and the sentence says so; on a service it says the story was shared.
  // It counts the shares: the live wrapper below stays on the page and each share puts a fresh
  // status node inside it, so each one is announced again.
  const [shared, setShared] = useState(0);
  const desktop = useWide("(min-width: 1280px)");
  const [split, setSplit] = useState(false);
  const [previews, setPreviews] = useState(false);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [covenant, setCovenant] = useState<CovenantQuickFilterId | null>(null);
  const allIssuers = useRef<HTMLButtonElement>(null);
  const listMode = desktop && split;
  const live = useSignalActions() !== null;
  const data = issuerRoom ? null : companions;
  const scopeKeys = data?.scopeIssuerKeys ?? null;
  const scopePending = Boolean(data?.scope && scopeKeys === null);
  const covenantKeys =
    data?.covenantQuickFilters.find((item) => item.id === covenant)?.issuerKeys ?? null;
  const covenantLabel = data?.covenantQuickFilters.find((item) => item.id === covenant)?.label;
  const matches = useMemo(
    () => feedScope(scopeKeys, covenantKeys, linkedKeys),
    [scopeKeys, covenantKeys, linkedKeys],
  );
  const scoped = useMemo(() => scopedEntries(entries, matches), [entries, matches]);
  const feed = useFeedView(scene, scoped, startOn, issuerRoom, serverView, {
    key: JSON.stringify([data?.scope, scopeKeys, covenant, covenantKeys]),
    pending: scopePending,
    matches,
    listMode,
    loading,
  });
  const shown = feed.listing.shown;
  const active = shown.find((item) => entryKey(item) === selectedKey) ?? shown[0];
  const activeSave: SignalSave = feed.filter.serverFiltered
    ? {
        ...save,
        toggle(story) {
          save.toggle(story, feed.actions.saveAccepted.bind(null, story.id));
        },
      }
    : save;
  const effectiveLoading = loading || feed.filter.serverLoading;
  const effectiveError = feed.filter.serverError ?? error;
  const filtered = feed.filter.windowFilter !== null || feed.filter.marketFilter !== null;
  const rail = data && (
    <RunChangesRail
      items={data.runChanges.filter(
        (item) => !covenantKeys || covenantKeys.includes(item.issuerKey),
      )}
      filters={data.covenantQuickFilters}
      selected={covenant}
      onSelect={setCovenant}
      allRef={allIssuers}
      status={data.status}
    />
  );

  return (
    <>
      <FeedHeader
        title={heading}
        titleRef={feed.refs.title}
        topic={topic}
        freshness={freshness}
        sourcesHref={
          writer || (live && scene.snapshot.viewer.profileType !== undefined)
            ? sceneHref(scene, "settings/sources")
            : null
        }
      />
      {!issuerRoom && feed.inboundIssuer !== null && feed.filter.query === feed.inboundIssuer ? (
        <InboundIssuerBanner
          scene={scene}
          issuer={feed.inboundIssuer}
          onOpenRoom={feed.actions.dismissInboundIssuer}
          onClear={() => {
            feed.filter.setQuery("");
            feed.actions.dismissInboundIssuer();
          }}
        />
      ) : null}
      {writer && !loading ? <QuickNoteBar scene={scene} /> : null}
      <FeedControls
        kind={feed.filter.kind}
        onKind={feed.filter.setKind}
        query={feed.filter.query}
        onQuery={feed.filter.setQuery}
        windowFilter={feed.filter.windowFilter}
        onWindowFilter={feed.filter.setWindowFilter}
        marketFilter={feed.filter.marketFilter}
        onMarketFilter={feed.filter.setMarketFilter}
        filterMeta={feed.filter.filterMeta}
        filterLoading={feed.filter.serverFiltered && feed.filter.serverLoading}
        leading={
          <>
            {switchable && !feed.filter.serverFiltered && (
              <OrderToggle order={feed.header.order} onOrder={feed.header.setOrder} />
            )}
            {data && (data.options.length > 1 || data.scope) && (
              <SelectMenu
                label="Scope"
                labelHidden
                value={data.scope || "all"}
                options={data.options}
                onChange={data.onScopeChange}
              />
            )}
          </>
        }
        trailing={
          desktop && (
            <>
              {listMode && (
                <button
                  type="button"
                  className={cx(toggleClass(previews), "min-h-9")}
                  aria-pressed={previews}
                  onClick={() => {
                    setPreviews(!previews);
                  }}
                >
                  Show article previews
                </button>
              )}
              <button
                type="button"
                className={cx(toggleClass(split), "min-h-9")}
                aria-pressed={split}
                onClick={() => {
                  setSplit(!split);
                }}
              >
                Split pane
              </button>
            </>
          )
        }
        filtersDisabled={!scene.snapshot.feed.sources.approved}
        above={
          <FeedNotices
            waiting={feed.listing.waiting}
            waitingVisible={effectiveLoading || feed.listing.revealed}
            onReveal={feed.actions.reveal}
            error={effectiveError}
            retry={feed.filter.serverError === null ? undefined : feed.actions.retryFiltered}
            shared={shared}
          />
        }
      >
        <div
          className={
            listMode
              ? "grid gap-4 xl:grid-cols-2"
              : rail
                ? "grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]"
                : undefined
          }
        >
          <div className="min-w-0">
            {covenantLabel === undefined ? null : (
              <div className="mb-3 flex flex-wrap items-center gap-2 text-small text-text-secondary">
                <span>Showing issuers with: {covenantLabel}</span>
                <Button
                  color="link-gray"
                  size="sm"
                  aria-label={`Clear covenant filter: ${covenantLabel}`}
                  onPress={() => {
                    setCovenant(null);
                    allIssuers.current?.focus({ preventScroll: true });
                  }}
                >
                  Clear
                </Button>
              </div>
            )}
            <FeedResult
              loading={effectiveLoading}
              hasEntries={shown.length > 0}
              kind={feed.filter.kind}
              needle={feed.filter.needle}
              empty={empty}
              filtered={filtered}
              scoped={matches !== null}
            >
              {listMode ? (
                <UpdateList
                  entries={shown}
                  active={active}
                  previews={previews}
                  onSelect={(entry) => {
                    setSelectedKey(entryKey(entry));
                  }}
                  listRef={feed.refs.list}
                />
              ) : (
                <EntryList
                  entries={shown}
                  scene={scene}
                  writer={writer}
                  save={activeSave}
                  onShared={() => {
                    setShared(shared + 1);
                  }}
                  listRef={feed.refs.list}
                  arrival={feed.listing.arrival}
                  layoutRevision={feed.listing.layoutRevision}
                />
              )}
            </FeedResult>
            {!feed.listing.olderShown && (
              <OlderStories
                loading={effectiveLoading}
                more={feed.listing.more}
                onShow={feed.actions.showOlder}
              />
            )}
            {!effectiveLoading && feed.filter.hasMoreServer ? (
              <div className="mt-4 flex justify-center">
                <Button
                  color="secondary"
                  size="sm"
                  isDisabled={feed.filter.loadingMore}
                  onPress={feed.actions.loadMore}
                >
                  {feed.filter.loadingMore ? "Loading..." : "Load more"}
                </Button>
              </div>
            ) : null}
          </div>
          {(listMode || rail) && (
            <div className="mt-4 flex min-w-0 flex-col gap-4">
              {listMode && !effectiveLoading && active && (
                <SignalReadingPane
                  entry={active}
                  scene={scene}
                  writer={writer}
                  save={activeSave}
                  onShared={() => {
                    setShared(shared + 1);
                  }}
                  onIssuer={feed.actions.showIssuer}
                />
              )}
              {rail}
            </div>
          )}
        </div>
      </FeedControls>
    </>
  );
}
