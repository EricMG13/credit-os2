import { SearchLg } from "@untitledui/icons";
import { motion } from "motion/react";
import { mountInitial } from "@/motion/mountInitial";
import { ENVELOPE } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import { field } from "../layout";
import type { SearchHit } from "./evidenceSearchModel";
import { PublishedSource } from "./PublishedTrace";

const CAP = 50;

type Found = { lines: SearchHit[]; sources: SearchHit[]; gaps: SearchHit[]; words: string[] };

const echo = (text: string) => (text.length > 80 ? `${text.slice(0, 80)}…` : text);
const count = (n: number, one: string, many: string) => `${String(n)} ${n === 1 ? one : many}`;

/** Search the saved report without leaving Find a figure. */
export function EvidenceSearchField({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="grid min-w-0 gap-1 text-small">
      <span className="font-medium text-text-primary">Search evidence</span>
      <span className="relative block min-w-0">
        <SearchLg
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-text-tertiary"
        />
        <input
          type="search"
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
          }}
          placeholder="A figure, a phrase, a file name or a hash"
          className={cx(field, "min-h-8 pl-9 placeholder:text-text-tertiary max-[480px]:min-h-11")}
          autoComplete="off"
        />
      </span>
    </label>
  );
}

/** The result counts, announced as they change; nothing while the field is empty. */
export function EvidenceSearchStatus({ query, found }: { query: string; found: Found }) {
  const text = !query.trim()
    ? ""
    : found.lines.length + found.sources.length + found.gaps.length === 0
      ? `No match for “${echo(query.trim())}”`
      : `${count(found.lines.length + found.sources.length + found.gaps.length, "match", "matches")}: ${count(found.lines.length, "handoff line", "handoff lines")}, ${count(found.sources.length, "source", "sources")}, ${count(found.gaps.length, "gap", "gaps")}`;
  return (
    <p role="status" className="text-small text-text-secondary">
      {text}
    </p>
  );
}

/** The hit's own words with each typed word marked where it sits; the text itself is unchanged. */
function Marked({ text, words }: { text: string; words: string[] }) {
  const lower = text.toLowerCase();
  const spans: [number, number][] = [];
  for (const word of words) {
    for (let at = lower.indexOf(word); at !== -1; at = lower.indexOf(word, at + word.length))
      spans.push([at, at + word.length]);
  }
  spans.sort(([a], [b]) => a - b);
  const parts: (string | [text: string, start: number])[] = [];
  let done = 0;
  for (const [from, to] of spans) {
    if (to <= done) continue;
    const start = Math.max(from, done);
    if (start > done) parts.push(text.slice(done, start));
    parts.push([text.slice(start, to), start]);
    done = to;
  }
  if (done < text.length) parts.push(text.slice(done));
  return (
    <>
      {parts.map((part) =>
        typeof part === "string" ? (
          part
        ) : (
          <mark
            key={`${String(part[1])}:${part[0]}`}
            className="relative isolate rounded-ds-xs bg-transparent text-text-primary forced-colors:bg-[Mark] forced-colors:text-[MarkText] forced-colors:-outline-offset-1 forced-colors:outline forced-colors:outline-[CanvasText] forced-colors:[forced-color-adjust:none] print:bg-text-primary print:text-surface-card print:[print-color-adjust:exact]"
          >
            <motion.span
              aria-hidden="true"
              data-motion
              className="pointer-events-none absolute inset-0 -z-10 rounded-[inherit] bg-action-subtle-hover forced-colors:bg-transparent print:bg-transparent"
              initial={mountInitial({ clipPath: "inset(0 100% 0 0)" })}
              animate={{ clipPath: "inset(0 0% 0 0)" }}
              transition={ENVELOPE}
            />
            {part[0]}
          </mark>
        ),
      )}
    </>
  );
}

function Group({ label, hits, words }: { label: string; hits: SearchHit[]; words: string[] }) {
  if (hits.length === 0) return null;
  return (
    <section aria-label={label} className="grid min-w-0 gap-2">
      <h3 className="text-h4 font-medium text-text-primary">{`${label} (${String(hits.length)})`}</h3>
      <ul className="divide-y divide-border-hairline rounded-ds-md border border-border-hairline bg-surface-card">
        {hits.slice(0, CAP).map((hit) => (
          <li data-trace-item key={hit.key} className="flex min-w-0 items-start gap-3 px-4 py-3">
            <div className="grid min-w-0 flex-1 gap-0.5">
              {hit.trace ? (
                <p className="font-medium wrap-anywhere text-text-primary">{hit.title}</p>
              ) : (
                <a
                  href={hit.href}
                  className="inline-flex min-h-8 w-fit items-center font-medium wrap-anywhere text-text-link underline max-[480px]:min-h-11"
                >
                  {hit.title}
                </a>
              )}
              <span className="text-small wrap-anywhere text-text-secondary">
                <Marked text={hit.detail} words={words} />
              </span>
              {hit.location && <HitLocation location={hit.location} />}
            </div>
            {hit.trace && (
              <PublishedSource
                href={hit.href}
                name={hit.title}
                linkLabel={`Show sources for ${hit.title}`}
              >
                Open handoff line
              </PublishedSource>
            )}
          </li>
        ))}
      </ul>
      {hits.length > CAP && (
        <p className="text-small text-text-secondary">
          {`Showing the first ${String(CAP)} of ${String(hits.length)}, in document order.`}
        </p>
      )}
    </section>
  );
}

function HitLocation({ location }: { location: NonNullable<SearchHit["location"]> }) {
  const { period, line, sources } = location;
  return (
    <div className="text-caption wrap-anywhere text-text-secondary">
      <p>{[period, `Handoff line ${String(line)}`].filter(Boolean).join(" · ")}</p>
      {sources.map((source) => (
        <p key={source}>{source}</p>
      ))}
    </div>
  );
}

export function EvidenceSearchResults({ found }: { found: Found }) {
  return (
    <div className="grid min-w-0 gap-4">
      <Group label="Handoff lines" hits={found.lines} words={found.words} />
      <Group label="Sources" hits={found.sources} words={found.words} />
      <Group label="Gaps" hits={found.gaps} words={found.words} />
    </div>
  );
}
