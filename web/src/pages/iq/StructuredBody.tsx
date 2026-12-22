import { Fragment, memo, useMemo, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { parseStructuredText } from "./structuredText";
import type { Block, Inline } from "./structuredText";
import type { StructuredBodyProps, ViewMode } from "./workbenchTypes";

const PROSE = "whitespace-pre-wrap wrap-anywhere text-body";
const HEADINGS = { h2: "text-h3", h3: "text-h4", h4: "text-body" };
const CELL = "border-b border-[var(--cs-border)] px-3 py-2 align-top whitespace-nowrap";
const SCROLL = "overflow-x-auto focus-visible:outline-2 focus-visible:outline-[var(--cs-accent)]";
const CODE_SCROLL = `${SCROLL} py-1 text-small`;
const SCROLL_ROLE = "region";

export function CopyTextButton({ text }: { text: string }) {
  const [feedback, setFeedback] = useState<{ text: string; copied: boolean }>();
  const copied = feedback?.text === text ? feedback.copied : undefined;
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback({ text, copied: true });
    } catch {
      setFeedback({ text, copied: false });
    }
  }
  return (
    <>
      <Button
        size="sm"
        color="tertiary"
        onPress={() => {
          void copy();
        }}
      >
        {copied === true ? "Copied" : "Copy"}
      </Button>
      <span role="status" className={copied === false ? "text-caption" : "sr-only"}>
        {copied ? "Copied to clipboard." : copied === false && "Select the text to copy it."}
      </span>
    </>
  );
}

function renderInline(nodes: Inline[]) {
  return nodes.map(({ kind, text }, index) => {
    if (kind === "bold") return <strong key={index}>{text}</strong>;
    if (kind === "italic") return <em key={index}>{text}</em>;
    if (kind === "code") return <code key={index}>{text}</code>;
    return <Fragment key={index}>{text}</Fragment>;
  });
}

function Table({ block }: { block: Extract<Block, { kind: "table" }> }) {
  const { header, rows, align } = block;
  return (
    <div role={SCROLL_ROLE} aria-label="Answer table" tabIndex={0} className={SCROLL}>
      <table className="min-w-full text-small tabular-nums">
        <thead className="bg-[var(--cs-surface-muted)]">
          <tr>
            {header.map((cell, index) => (
              <th key={index} scope="col" className={CELL} style={{ textAlign: align[index] }}>
                {renderInline(cell)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((cell, column) => (
                <td key={column} className={CELL} style={{ textAlign: align[column] }}>
                  {renderInline(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function renderBlock(block: Block, viewMode: ViewMode) {
  switch (block.kind) {
    case "heading": {
      const Heading = block.level;
      return (
        <Heading className={`${HEADINGS[Heading]} font-semibold`}>
          {renderInline(block.content)}
        </Heading>
      );
    }
    case "paragraph":
      return <p className={PROSE}>{renderInline(block.content)}</p>;
    case "quote":
      return (
        <blockquote className={`${PROSE} border-s-2 border-[var(--cs-accent)] ps-3`}>
          {renderInline(block.content)}
        </blockquote>
      );
    case "list": {
      const items = block.items.map(({ depth, num, content }, index) => (
        <li key={index} value={num} style={{ marginInlineStart: `${String(depth)}rem` }}>
          {renderInline(content)}
        </li>
      ));
      return block.start === undefined ? (
        <ul className="list-disc space-y-1 ps-6">{items}</ul>
      ) : (
        <ol start={block.start} className="list-decimal space-y-1 ps-6">
          {items}
        </ol>
      );
    }
    case "table":
      return <Table block={block} />;
    case "code":
      return (
        <div className="min-w-0 rounded-lg bg-[var(--cs-surface-muted)] px-3 py-2">
          {(block.language || viewMode === "owner") && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-caption">
              {block.language && <span className="wrap-anywhere">{block.language}</span>}
              {viewMode === "owner" && <CopyTextButton text={block.text} />}
            </div>
          )}
          <pre role={SCROLL_ROLE} aria-label="Code block" tabIndex={0} className={CODE_SCROLL}>
            <code>{block.text}</code>
          </pre>
        </div>
      );
    case "rule":
      return <hr className="border-[var(--cs-border)]" />;
  }
}

export const StructuredBody = memo(function StructuredBody(props: StructuredBodyProps) {
  const { body, viewMode = "admin-audit" } = props;
  const blocks = useMemo(() => parseStructuredText(body), [body]);
  return (
    <div className="flex min-w-0 flex-col gap-3 wrap-anywhere text-body">
      {blocks.map((block, index) => (
        <Fragment key={index}>{renderBlock(block, viewMode)}</Fragment>
      ))}
    </div>
  );
});
