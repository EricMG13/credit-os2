import { RememberFeedThread } from "./threadOrigin";
// One story as the mock draws it (`.st`): a media object with the publication's monogram, then the
// kind, source and time, the headline, the summary, and the lines the story has. A missing link, time,
// AI line or strength is left out; nothing says "n.a." on a story (component map section 5).
import { useContext, useRef, useState } from "react";
import { Bookmark, MessageSquare01, Share07 } from "@untitledui/icons";
import { MotionGlobalConfig, motion } from "motion/react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { ChangeMark } from "@/motion/ChangeMark";
import { mountInitial } from "@/motion/mountInitial";
import { ENVELOPE, SPRING, staggerFade } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import { AiMark, Announcement } from "./parts/Announcement";
import { Avatar } from "./parts/Avatar";
import { AvatarGroup } from "./parts/AvatarGroup";
import { FOCUS, LINK, TARGET } from "./parts/classes";
import { focusAgainIfLost } from "./parts/focus";
import { MarketTable } from "./parts/MarketTable";
import { KindDot } from "./parts/KindDot";
import { MediaObject } from "./parts/MediaObject";
import { OpenSourceButton } from "./parts/OpenSourceButton";
import { BadgeGroup } from "./parts/BadgeGroup";
import { Rating } from "./parts/Rating";
import { StageProgress } from "./parts/StageProgress";
import { Tags } from "./parts/Tags";
import { useSignalActions } from "./actions";
import { LibraryUnfurlCard, useMatchingLibraryIssuers } from "./live/libraryBridge";
import { sceneHref } from "./SignalFrame";
import { ShareDialog } from "./ShareDialog";
import type { SignalScene, SignalStory } from "./slice";
import { writes } from "./writes";

/** The predecessor's safe-link test: only an http or https address is drawn as a link. */
export const isWebLink = (url: string) => /^https?:\/\//i.test(url);
const isHttpsLink = (url: string) => /^https:\/\//i.test(url);
const ROW = "mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-small text-text-tertiary";

/** The kind, source and time line above a headline. */
export const BYLINE = "mb-0.5 flex flex-wrap items-center gap-2 text-small text-text-tertiary";
/** The badge's gap to its dot, as the kit's dot badge sets it at this size. */
const DOTTED = "gap-1 pl-1.5";
/** A story's or an issue's headline, and the link it is when there is a page to open. */
export const HEADLINE = "text-h4 font-medium text-text-primary";
export const HEADLINE_LINK = `inline-flex items-center rounded-ds-xs text-text-primary hover:underline ${TARGET} ${FOCUS}`;

/** The control that opened the share dialog, found by its label inside the card. */
function openerIn(card: HTMLElement | null, label: string) {
  return Array.from(card?.querySelectorAll("button") ?? []).find(
    (b) => b.getAttribute("aria-label") === label,
  );
}

/** The saved choice by story id, kept above every list so a filter or a page change does not forget it; in memory only. */
export type SignalSave = {
  on: (story: { id: string; saved: boolean }) => boolean;
  toggle: (story: { id: string; saved: boolean }, onAccepted?: (saved: boolean) => void) => void;
};

/** `inGroup`: the card sits in a group view, where "Open thread" is the way in, so a writer's Comment and Share to group are left out. */
type Props = {
  story: SignalStory;
  scene: SignalScene;
  writer: boolean;
  save: SignalSave;
  arrival?: FeedCardArrival;
  layoutRevision?: number;
} & (
  | { inGroup: true }
  /** `onShared`: the story was shared (on a service), or Share was pressed in the sample, where nothing is written; the page says which. */
  | { inGroup?: false; onShared: () => void }
);

export type FeedCardArrival = "reveal" | "older" | number;

export function feedCardMotion(arrival: FeedCardArrival | undefined, layoutRevision: number) {
  return {
    layoutDependency: MotionGlobalConfig.skipAnimations ? 0 : layoutRevision,
    initial: arrival === undefined ? false : { opacity: 0 },
    transition: {
      layout: SPRING,
      opacity: typeof arrival === "number" ? staggerFade(arrival) : ENVELOPE,
    },
  } as const;
}

type ShareFrom = "share" | "comment";

const commentLabelOf = (story: SignalStory) =>
  `${story.commentCount === null ? "Comment" : `Comment ${story.commentCount}`}: ${story.headline}`;
const shareLabelOf = (story: SignalStory) => `Share to group: ${story.headline}`;

/** The kind, source and time line above the headline. */
function Byline({ story, vendorLogin }: { story: SignalStory; vendorLogin: boolean }) {
  const gap = story.kind === "market" || story.kind === "vendor_email" ? "" : DOTTED;
  return (
    <div className={BYLINE}>
      {story.ai?.kind === true ? (
        <Badge
          size="sm"
          className={`border border-dashed border-text-tertiary ring-transparent ${gap}`}
          icon={<KindDot kind={story.kind} />}
        >
          <span role="img" aria-label={`Kind chosen by AI: ${story.kindLabel}`}>
            {story.kindLabel}
          </span>
        </Badge>
      ) : (
        <Badge size="sm" className={gap} icon={<KindDot kind={story.kind} />}>
          {story.kindLabel}
        </Badge>
      )}
      {vendorLogin ? (
        <Badge size="sm" color="brand">
          Vendor login
        </Badge>
      ) : null}
      <span>{story.source.name}</span>
      {story.time === null ? null : <span className="tabular-nums">{story.time}</span>}
    </div>
  );
}

/**
 * The headline, a link when the story has a web link, and the summary. A market post's summary is
 * its table written on one line, so the table stands in its place.
 */
function HeadlineBlock({ story, link }: { story: SignalStory; link: string | null }) {
  const { headline } = story;
  return (
    <>
      <h2 tabIndex={-1} className={HEADLINE}>
        {link === null ? (
          headline
        ) : (
          <a href={link} target="_blank" rel="noopener noreferrer" className={HEADLINE_LINK}>
            {headline}
          </a>
        )}
      </h2>
      {story.market !== null ? (
        <MarketTable market={story.market} headline={headline} />
      ) : story.summary === null || story.summary.trim() === "" ? null : (
        <p className="max-w-[72ch] text-text-secondary">{story.summary}</p>
      )}
    </>
  );
}

/**
 * The watchlist issuers the story belongs to, each a link to the issuer's page: a row of its own,
 * apart from the tags (an issuer is not a tag).
 */
function AboutRow({ story, scene }: { story: SignalStory; scene: SignalScene }) {
  if (story.issuers.length === 0) return null;
  const ordered = [...story.issuers].sort((a, b) => Number(!!a.doubt) - Number(!!b.doubt));
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-2 text-small text-text-tertiary">
      <span aria-hidden="true">About:</span>
      <ul aria-label="About" className="flex flex-wrap items-center gap-x-2">
        {ordered.map((issuer, index) => (
          <li key={issuer.id} className="inline-flex flex-wrap items-center gap-x-1">
            <a
              href={sceneHref(scene, `issuer/${encodeURIComponent(issuer.id)}`)}
              className={`rounded-ds-xs hover:underline ${LINK}`}
            >
              {issuer.name}
            </a>
            {issuer.doubt ? (
              <span className="rounded-ds-xs border border-border-hairline px-2 text-text-secondary">
                AI: may be another meaning
              </span>
            ) : null}
            {index < ordered.length - 1 ? <span aria-hidden="true">,</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * The rating moves, stage, strength and AI line: only a model writes them, so they sit together under
 * one "AI" label. A line alone keeps its own pill label, as before. Each is left out when the story
 * lacks it; the "also in" row is not the model's and stays outside the group.
 */
function SignalRows({ story }: { story: SignalStory }) {
  const moves =
    story.ratingMoves.length === 0 ? null : (
      <div className={ROW}>
        {story.ratingMoves.map((move, index) => (
          <BadgeGroup key={index} {...move} />
        ))}
      </div>
    );
  const stage = story.stage === null ? null : <StageProgress stage={story.stage} />;
  const strength =
    story.strength === null ? null : (
      <div className={ROW}>
        <Rating marks={story.strength.marks} word={story.strength.word} />
      </div>
    );
  const also =
    story.alsoIn === null ? null : (
      <div className={ROW}>
        <AvatarGroup
          monograms={story.alsoIn.monograms}
          more={story.alsoIn.more}
          sources={story.alsoIn.sources}
        />
        <span>{story.alsoIn.label}</span>
      </div>
    );
  const written = story.ai !== null || story.strength !== null;
  const alone = moves === null && stage === null && strength === null;
  const line =
    story.ai === null ? null : (
      <div className={ROW}>
        <Announcement marked={!written || alone}>{story.ai.line}</Announcement>
      </div>
    );
  if (!written || alone) {
    return (
      <>
        {moves}
        {stage}
        {line}
        {strength}
        {also}
      </>
    );
  }
  return (
    <>
      <div
        role="group"
        aria-label="Written by AI"
        className="mt-3 border-l-2 border-border-hairline pl-3"
      >
        <AiMark />
        {moves}
        {stage}
        {strength}
        {line}
      </div>
      {also}
    </>
  );
}

/** The shared-by row and the tags. */
function ShareRows({ story }: { story: SignalStory }) {
  return (
    <>
      {story.sharedBy === null ? null : (
        <div className={ROW}>
          <Avatar size="xs" initials={story.sharedBy.initials} />
          <span>{story.sharedBy.label}</span>
        </div>
      )}
      {story.tags.length === 0 ? null : (
        <div className="mt-3">
          <Tags tags={story.tags} written={story.ai?.tags} />
        </div>
      )}
    </>
  );
}

/** A writer's Comment (opens the share dialog, or the thread when there is one) and Share to group. */
function WriterActions({
  story,
  scene,
  onShare,
}: {
  story: SignalStory;
  scene: SignalScene;
  onShare: (from: ShareFrom) => void;
}) {
  const remember = useContext(RememberFeedThread);
  const threadHref =
    story.threadRef &&
    sceneHref(
      scene,
      `group/${encodeURIComponent(story.threadRef.groupId)}/thread/${encodeURIComponent(story.threadRef.threadId)}`,
    );
  const commentLabel = commentLabelOf(story);
  const commentBody = (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      Comment
      {story.commentCount === null ? null : <Badge size="sm">{story.commentCount}</Badge>}
    </span>
  );
  return (
    <>
      {threadHref === null ? (
        <Button
          size="sm"
          color="tertiary"
          iconLeading={MessageSquare01}
          aria-label={commentLabel}
          onPress={() => {
            onShare("comment");
          }}
        >
          {commentBody}
        </Button>
      ) : (
        <Button
          size="sm"
          color="tertiary"
          iconLeading={MessageSquare01}
          href={threadHref}
          onPress={(event) => {
            if (
              event.target instanceof HTMLElement &&
              !event.metaKey &&
              !event.ctrlKey &&
              !event.shiftKey &&
              !event.altKey
            )
              remember?.(threadHref, event.target);
          }}
          aria-label={commentLabel}
        >
          {commentBody}
        </Button>
      )}
      <Button
        size="sm"
        color="tertiary"
        iconLeading={Share07}
        aria-label={shareLabelOf(story)}
        onPress={() => {
          onShare("share");
        }}
      >
        Share to group
      </Button>
    </>
  );
}

/** The action row: Save, the writer's Comment and Share, and Open source. */
function Actions({
  story,
  scene,
  link,
  saved,
  save,
  writerActions,
  onShare,
}: {
  story: SignalStory;
  scene: SignalScene;
  link: string | null;
  saved: boolean;
  save: SignalSave;
  writerActions: boolean;
  onShare: (from: ShareFrom) => void;
}) {
  return (
    <div className="mt-3 -ml-3.5 flex flex-wrap items-center gap-1">
      <Button
        size="sm"
        color="tertiary"
        aria-pressed={saved}
        aria-label={`${saved ? "Saved" : "Save"}: ${story.headline}`}
        className={cx(saved && "text-text-link")}
        iconLeading={<Bookmark data-icon className={cx(saved && "fill-current")} />}
        onPress={() => {
          save.toggle(story);
        }}
      >
        {saved ? "Saved" : "Save"}
      </Button>
      {writerActions ? <WriterActions story={story} scene={scene} onShare={onShare} /> : null}
      {link === null ? null : (
        <OpenSourceButton url={link} headline={story.headline} className="ml-3.5" />
      )}
    </div>
  );
}

export function StoryCard(props: Props) {
  const { story, scene, writer, save, arrival, layoutRevision = 0 } = props;
  const { initial, layoutDependency, transition } = feedCardMotion(arrival, layoutRevision);
  const inGroup = props.inGroup === true;
  const onShared = props.inGroup === true ? null : props.onShared;
  const vendorLoginUrl =
    typeof story.displayOnlyUrl === "string" && isHttpsLink(story.displayOnlyUrl)
      ? story.displayOnlyUrl
      : null;
  const link =
    story.url !== null && isWebLink(story.url)
      ? story.url
      : story.isVendorEmail === true || story.kind === "vendor_email"
        ? vendorLoginUrl
        : null;
  const { headline } = story;
  // Save is in memory only: nothing is written; a reload shows the slice's own state again.
  const saved = save.on(story);
  // The share dialog opens from Share to group, or from Comment on a story with no thread yet; focus
  // goes back to whichever control opened it.
  const [sharing, setSharing] = useState(false);
  const opener = useRef<ShareFrom>("share");
  const card = useRef<HTMLElement>(null);
  const share = (from: ShareFrom) => {
    opener.current = from;
    setSharing(true);
  };
  const actions = useSignalActions();
  const shared = () => {
    setSharing(false);
    onShared?.();
  };
  const send = (groupId: string, note: string) => {
    if (actions === null) {
      shared();
      return undefined;
    }
    return actions.write(writes.thread(groupId, story.id, note)).then(({ refusal }) => {
      if (refusal === null) shared();
      return refusal;
    });
  };
  const libraryIssuers = useMatchingLibraryIssuers(story.issuers.map((issuer) => issuer.name));
  return (
    <motion.article
      ref={card}
      className="relative cs-sig-card py-6"
      data-motion
      layout="position"
      layoutDependency={layoutDependency}
      initial={mountInitial(initial)}
      animate={{ opacity: 1 }}
      transition={transition}
    >
      <MediaObject tile={story.source.monogram} source={story.source}>
        <Byline story={story} vendorLogin={vendorLoginUrl !== null} />
        <HeadlineBlock story={story} link={link} />
        <SignalRows story={story} />
        <AboutRow story={story} scene={scene} />
        {libraryIssuers.map((issuer) => (
          <LibraryUnfurlCard
            key={issuer.href}
            issuer={issuer}
            compact={!inGroup}
            showIssuer={story.issuers.length !== 1}
          />
        ))}
        <ShareRows story={story} />
        <Actions
          story={story}
          scene={scene}
          link={link}
          saved={saved}
          save={save}
          writerActions={writer && !inGroup}
          onShare={share}
        />
      </MediaObject>
      <ChangeMark key={story.id} signal={story.id} appear={arrival === "reveal"} />
      {writer && onShared !== null ? (
        <ShareDialog
          open={sharing}
          headline={headline}
          groups={scene.snapshot.groups.map((g) => ({ id: g.id, name: g.name }))}
          onShare={send}
          onCancel={() => {
            setSharing(false);
          }}
          onGone={() => {
            const label = opener.current === "share" ? shareLabelOf(story) : commentLabelOf(story);
            focusAgainIfLost(() => openerIn(card.current, label));
          }}
        />
      ) : null}
    </motion.article>
  );
}
