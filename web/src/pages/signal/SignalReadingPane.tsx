import type { ComponentProps, Ref } from "react";
import { Badge } from "@/components/base/badges/badges";
import { cx } from "@/utils/cx";
import { DigestCard } from "./DigestCard";
import type { FeedEntry } from "./FeedPage";
import { FIGURE, FOCUS, LIST_TILE } from "./parts/classes";
import { KindDot } from "./parts/KindDot";
import type { SignalStory } from "./slice";
import { StoryCard } from "./StoryCard";
export const entryKey = (entry: FeedEntry) =>
  entry.kind === "story" ? `story-${entry.story.id}` : `digest-${entry.digest.id}`;
const TARGET = `min-h-8 min-w-8 ${FOCUS}`;
const listRegion = { role: "region", "aria-label": "Updates list", tabIndex: 0 };
const timeClass = cx(FIGURE, "max-w-24 shrink-0 text-text-small-strong");
export const toggleClass = (on: boolean) =>
  cx(
    TARGET,
    "cursor-pointer rounded-ds-sm border px-3 text-small font-medium",
    on
      ? "border-pastel-blue-ink bg-surface-selected text-text-primary inset-ring-1 inset-ring-pastel-blue-ink forced-colors:border-dashed"
      : "border-border-control bg-surface-card text-text-small-strong hover:bg-surface-subtle",
  );
export function UpdateList({
  entries,
  active,
  previews,
  onSelect,
  listRef,
}: {
  entries: FeedEntry[];
  active?: FeedEntry;
  previews: boolean;
  onSelect: (entry: FeedEntry) => void;
  listRef: Ref<HTMLDivElement>;
}) {
  return (
    <div
      ref={listRef}
      {...listRegion}
      className={cx(LIST_TILE, FOCUS, "mt-4 max-h-[42rem] overflow-y-auto px-0 py-0 sm:px-0")}
    >
      {entries.map((entry) => {
        const story = entry.kind === "story" ? entry.story : null;
        const digest = entry.kind === "digest" ? entry.digest : null;
        const time = story?.time ?? digest?.date ?? "–";
        const name = story?.issuers[0]?.name ?? story?.source.name ?? digest?.digestName;
        const headline = story?.headline ?? digest?.title;
        const summary = story?.summary ?? digest?.summary;
        return (
          <button
            key={entryKey(entry)}
            type="button"
            aria-pressed={active === entry}
            onClick={onSelect.bind(null, entry)}
            className={cx(
              TARGET,
              "block w-full cursor-pointer border-s-2 px-3 py-2 text-left text-text-primary focus-visible:-outline-offset-2",
              active === entry
                ? "border-s-pastel-blue-ink bg-surface-selected forced-colors:border-s-[Highlight]"
                : "border-s-transparent hover:bg-surface-subtle",
            )}
          >
            <span className="flex items-center gap-2">
              <span title={time} className={cx(timeClass, "truncate")}>
                {time}
              </span>
              <span title={name} className="max-w-1/4 truncate text-caption text-text-small-strong">
                {name}
              </span>
              <Badge size="sm" className="shrink-0" icon={story && <KindDot kind={story.kind} />}>
                {story?.kindLabel ?? "Digest"}
              </Badge>
              <span title={headline} className="min-w-0 flex-1 truncate text-small font-medium">
                {headline}
              </span>
            </span>
            {previews && summary && (
              <span
                title={summary}
                className="mt-1 line-clamp-2 text-caption text-text-small-strong"
              >
                {summary}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
type ReadingProps = Pick<ComponentProps<typeof StoryCard>, "scene" | "writer" | "save"> & {
  entry: FeedEntry;
  onShared: () => void;
  onIssuer: (issuer: SignalStory["issuers"][number]) => void;
};
export function SignalReadingPane({ entry, onIssuer, ...props }: ReadingProps) {
  const issuer = entry.kind === "story" ? entry.story.issuers[0] : undefined;
  return (
    <aside aria-label="Reading pane" className={LIST_TILE}>
      {entry.kind === "story" ? (
        <StoryCard key={entryKey(entry)} story={entry.story} {...props} />
      ) : (
        <DigestCard digest={entry.digest} href={entry.href} />
      )}
      {issuer && (
        <button
          type="button"
          className={cx(toggleClass(false), "mt-3 mb-3")}
          onClick={onIssuer.bind(null, issuer)}
        >
          More updates on this issuer
        </button>
      )}
    </aside>
  );
}
