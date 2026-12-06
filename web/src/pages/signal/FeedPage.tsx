// A feed page: its view title row (title, freshness, Top or Latest), the kind tabs and search, the
// pill for new stories, then the entries on one card with hairlines between them, then Show older.
// An entry is a story or a digest card. Order, filter, search, the pill and Show older all act on
// in-memory state over the entries the slice supplied. On a service
// the pill's Show is the one exception: the service's page folds the waiting stories into the list
// it supplies, so the next ones to arrive wait behind a pill of their own.
import { useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { MessageSquare01, Star01 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { SelectMenu } from "@/components/base/select/select-menu";
import { useSignalActions } from "./actions";
import { scopedEntries, type CovenantQuickFilterId, type SignalCompanionsData } from "./companions";
import { DigestCard } from "./DigestCard";
import { FeedControls, OrderToggle, type FeedKind, type FeedOrder } from "./FeedControls";
import { EmptyNote, FeedAlert, FeedEmpty, FeedSkeleton, type EmptyContext } from "./FeedStates";
import { useDismissInboundIssuer, useInboundIssuer, useLibraryIssuer } from "./live/libraryBridge";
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
import { StoryCard, type SignalSave } from "./StoryCard";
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
  order,
  onOrder,
  topic,
}: {
  title: string;
  titleRef: Ref<HTMLHeadingElement>;
  freshness: SignalFreshness;
  sourcesHref: string | null;
  order: FeedOrder;
  /** Absent where the view has one order only (Latest and Saved draw no switch). */
  onOrder: ((order: FeedOrder) => void) | null;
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
            className="rounded-ds-sm underline underline-offset-2"
            title="View failing sources"
          >
            <FreshnessBadge freshness={freshness} />
          </a>
        ) : (
          <FreshnessBadge freshness={freshness} />
        )}
        {onOrder === null ? null : (
          <div className="ml-auto">
            <OrderToggle order={order} onOrder={onOrder} />
          </div>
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

/** Stories of the chosen kind whose headline, summary, source name, tag or issuer holds the query; a digest card is under All with no query only. */
function visible(
  entries: FeedEntry[],
  kind: FeedKind,
  query: string,
  issuerId: string | null = null,
): FeedEntry[] {
  const needle = query.toLowerCase();
  return entries.filter((entry) => {
    if (entry.kind === "digest") return kind === "all" && needle === "" && issuerId === null;
    const { story } = entry;
    if (kind !== "all" && story.kind !== kind) return false;
    if (issuerId !== null) return story.issuers.some((issuer) => issuer.id === issuerId);
    if (needle === "") return true;
    const issuers = story.issuers.map((issuer) => issuer.name);
    return [story.headline, story.summary ?? "", story.source.name, ...story.tags, ...issuers].some(
      (text) => text.toLowerCase().includes(needle),
    );
  });
}

/** The entries in the order given; none means nothing is drawn yet. */
function EntryList({
  entries,
  scene,
  writer,
  save,
  onShared,
  listRef,
}: {
  entries: FeedEntry[];
  scene: SignalScene;
  writer: boolean;
  save: SignalSave;
  onShared: () => void;
  listRef: Ref<HTMLDivElement>;
}) {
  if (entries.length === 0) return null;
  return (
    <>
      <KindKey
        stories={entries.flatMap((entry) => (entry.kind === "story" ? [entry.story] : []))}
      />
      <div ref={listRef} className={`mt-4 ${LIST_TILE}`}>
        {entries.map((entry) =>
          entry.kind === "story" ? (
            <StoryCard
              key={entry.story.id}
              story={entry.story}
              scene={scene}
              writer={writer}
              save={save}
              onShared={onShared}
            />
          ) : (
            <DigestCard key={entry.digest.id} digest={entry.digest} href={entry.href} />
          ),
        )}
      </div>
    </>
  );
}

/** The stories that pass the filter; when none does, the words for why: the search, the kind, or an empty view. */
function FeedResult({
  hasEntries,
  kind,
  needle,
  empty,
  loading,
  children,
  scoped,
}: {
  scoped: boolean;
  hasEntries: boolean;
  kind: FeedKind;
  needle: string;
  empty: EmptyContext;
  loading: boolean;
  children: ReactNode;
}) {
  if (loading) return <FeedSkeleton />;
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
  return <FeedEmpty context={empty} />;
}

function FeedNotices({
  waiting,
  waitingVisible,
  onReveal,
  error,
  shared,
}: {
  waiting: FeedEntries["waiting"];
  waitingVisible: boolean;
  onReveal: () => void;
  error: "unreachable" | "request" | "unreadable" | null;
  shared: number;
}) {
  const live = useSignalActions() !== null;
  return (
    <>
      {/* Always on the page, so a pill that arrives with a later read is announced. */}
      <div aria-live="polite">
        {waiting === null || waitingVisible ? null : (
          <div className="mt-4 flex justify-center">
            <Pill label={waiting.label} action="Show" onAction={onReveal} />
          </div>
        )}
      </div>
      {error === null ? null : <FeedAlert error={error} />}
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

/**
 * What the list draws and what Show older would add. The filter and the search take the whole of
 * the chosen order; where the view says how many to show, the first that many of what passes are
 * drawn and the rest of it waits behind Show older, ahead of the view's `older`.
 */
function entriesOnScreen(
  entries: FeedEntries,
  order: FeedOrder,
  revealed: boolean,
  filter: { kind: FeedKind; needle: string; issuerId: string | null },
): { first: FeedEntry[]; rest: FeedEntry[] } {
  const pass = (list: FeedEntry[]) => visible(list, filter.kind, filter.needle, filter.issuerId);
  const waiting = revealed && entries.waiting !== null ? entries.waiting.entries : [];
  const listed = pass([...waiting, ...entries[order]]);
  // Stories shown from the pill are drawn as well as what was: nothing leaves the foot of the list.
  const count = entries.shown == null ? listed.length : entries.shown + waiting.length;
  return { first: listed.slice(0, count), rest: [...listed.slice(count), ...pass(entries.older)] };
}

function focusIndex(
  entries: FeedEntry[],
  kind: FeedKind,
  needle: string,
  activeIssuerId: string | null,
) {
  return visible(entries, kind, needle, activeIssuerId).length > 0 ? 0 : "title";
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
  if (focusAt === "title") title?.focus();
  else {
    const target = list?.children[focusAt];
    (target instanceof HTMLButtonElement ? target : target?.querySelector("h2"))?.focus();
  }
}

function useFeedFocus(revealed: boolean, olderShown: boolean) {
  const list = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const lastFocused = useRef(0);
  const [focusRequest, setFocusRequest] = useState<{
    version: number;
    target: number | "title";
  } | null>(null);
  useEffect(() => {
    if (focusRequest === null || focusRequest.version === lastFocused.current) return;
    lastFocused.current = focusRequest.version;
    restoreFeedFocus(focusRequest.target, title.current, list.current);
  }, [focusRequest, revealed, olderShown]);
  const setFocusAt = (target: number | "title") => {
    setFocusRequest((request) => ({ version: (request?.version ?? 0) + 1, target }));
  };
  return { list, title, setFocusAt };
}

function useFeedView(entries: FeedEntries, startOn: FeedOrder, issuerRoom: boolean) {
  const fold = useSignalActions()?.reveal;
  const rawInbound = useInboundIssuer();
  const dismissInboundIssuer = useDismissInboundIssuer();
  const inboundIssuer = issuerRoom ? null : rawInbound;
  const [prevInbound, setPrevInbound] = useState(inboundIssuer);
  const [order, setOrder] = useState<FeedOrder>(startOn);
  const [kind, setKind] = useState<FeedKind>("all");
  const [query, setQuery] = useState(inboundIssuer ?? "");
  const [issuerId, setIssuerId] = useState<string | null>(null);
  if (inboundIssuer !== prevInbound) {
    setPrevInbound(inboundIssuer);
    setIssuerId(null);
    setQuery(inboundIssuer ?? "");
  }
  const [revealed, setRevealed] = useState(false);
  const [olderShown, setOlderShown] = useState(false);
  const { list, title, setFocusAt } = useFeedFocus(revealed, olderShown);
  const { waiting } = entries;
  const needle = query.trim();
  const { first, rest } = entriesOnScreen(entries, order, revealed, { kind, needle, issuerId });
  const shown = olderShown ? [...first, ...rest] : first;

  const reveal = () => {
    setFocusAt(focusIndex(waiting?.entries ?? [], kind, needle, issuerId));
    if (fold === undefined) setRevealed(true);
    else fold();
  };
  const showOlder = () => {
    // Focus goes to the first entry the button adds; where none passes the filter, to the title.
    setFocusAt(rest.length > 0 ? shown.length : "title");
    setOlderShown(true);
  };

  const changeQuery = (value: string) => {
    setIssuerId(null);
    setQuery(value);
  };
  const showIssuer = (issuer: SignalStory["issuers"][number]) => {
    setIssuerId(issuer.id);
    setQuery(issuer.name);
  };
  return {
    inboundIssuer,
    header: { order, setOrder },
    filter: { kind, setKind, query, setQuery: changeQuery, needle },
    listing: { waiting, shown, more: moreWaits(entries, rest), revealed, olderShown },
    actions: { reveal, showOlder, dismissInboundIssuer, showIssuer },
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
        <p className="text-caption text-text-tertiary">Start a desk thread in a research group.</p>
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
  const [selected, setSelected] = useState<FeedEntry | null>(null);
  const [covenant, setCovenant] = useState<CovenantQuickFilterId | null>(null);
  const listMode = desktop && split;
  const live = useSignalActions() !== null;
  const data = issuerRoom ? null : companions;
  const filter = data?.covenantQuickFilters.find((item) => item.id === covenant);
  const covenantKeys = filter ? new Set(filter.issuerKeys) : null;
  const feed = useFeedView(
    scopedEntries(entries, data?.scopeIssuerKeys, covenantKeys, linkedKeys),
    startOn,
    issuerRoom,
  );
  const shown = feed.listing.shown;
  const active =
    shown.find((item) => entryKey(item) === (selected && entryKey(selected))) ?? shown[0];
  const rail = data && (
    <RunChangesRail
      items={data.runChanges.filter((item) => !covenantKeys || covenantKeys.has(item.issuerKey))}
      filters={data.covenantQuickFilters}
      selected={covenant}
      onSelect={setCovenant}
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
        order={feed.header.order}
        onOrder={switchable ? feed.header.setOrder : null}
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
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        {data && (data.options.length > 1 || data.scope) && (
          <SelectMenu
            label="Scope"
            labelHidden
            value={data.scope || "all"}
            options={data.options}
            onChange={data.onScopeChange}
          />
        )}
        {desktop && (
          <div className="ml-auto flex flex-wrap gap-2">
            {listMode && (
              <button
                type="button"
                className={toggleClass(previews)}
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
              className={toggleClass(split)}
              aria-pressed={split}
              onClick={() => {
                setSplit(!split);
              }}
            >
              Split pane
            </button>
          </div>
        )}
      </div>
      <FeedControls
        kind={feed.filter.kind}
        onKind={feed.filter.setKind}
        query={feed.filter.query}
        onQuery={feed.filter.setQuery}
        above={
          <FeedNotices
            waiting={feed.listing.waiting}
            waitingVisible={loading || feed.listing.revealed}
            onReveal={feed.actions.reveal}
            error={error}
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
            <FeedResult
              loading={loading}
              hasEntries={shown.length > 0}
              kind={feed.filter.kind}
              needle={feed.filter.needle}
              empty={empty}
              scoped={Boolean(data?.scope || covenantKeys)}
            >
              {listMode ? (
                <UpdateList
                  entries={shown}
                  active={active}
                  previews={previews}
                  onSelect={setSelected}
                  listRef={feed.refs.list}
                />
              ) : (
                <EntryList
                  entries={shown}
                  scene={scene}
                  writer={writer}
                  save={save}
                  onShared={() => {
                    setShared(shared + 1);
                  }}
                  listRef={feed.refs.list}
                />
              )}
            </FeedResult>
            {!feed.listing.olderShown && (
              <OlderStories
                loading={loading}
                more={feed.listing.more}
                onShow={feed.actions.showOlder}
              />
            )}
          </div>
          {(listMode || rail) && (
            <div className="mt-4 flex min-w-0 flex-col gap-4">
              {listMode && active && (
                <SignalReadingPane
                  entry={active}
                  scene={scene}
                  writer={writer}
                  save={save}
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
