// The HyperUI vertical timeline look (a hairline rule down the left, a dot per item), drawn for
// long prose: it holds a section's full paragraphs once "Read more" opens them.
import type { ReactElement, ReactNode } from "react";

export function ProseTimeline({
  label,
  items,
}: {
  label: string;
  items: readonly { key: string; content: ReactNode }[];
}): ReactElement | null {
  if (items.length === 0) return null;
  return (
    <ol
      data-timeline
      aria-label={label}
      className="relative m-0 flex list-none flex-col gap-4 p-0 before:absolute before:inset-y-1 before:left-1 before:w-px before:bg-border-hairline"
    >
      {items.map((item) => (
        <li key={item.key} className="relative min-w-0 pl-6">
          <span
            data-timeline-dot
            aria-hidden="true"
            className="absolute left-0 top-2 size-2 rounded-full bg-border-control"
          />
          {item.content}
        </li>
      ))}
    </ol>
  );
}
