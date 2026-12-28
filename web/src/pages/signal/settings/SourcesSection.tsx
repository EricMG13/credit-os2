// Settings, Sources (mock settings frame 3): the kit's dense Table, one row per source. Source,
// State and Health sort by the delivered ranks (a source with no health sorts last either way);
// Failing shows its reason under the badge. Proposing a source writes: in the sample it is disabled
// with its reason in view; on a service it opens a form, and the owner approves from the command line.
import { useRef, useState, type ChangeEvent } from "react";
import type { SortDescriptor } from "react-aria-components";
import { Globe01, Plus } from "@untitledui/icons";
import { Table } from "@/components/application/table/table";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import { SourceLogo } from "../parts/SourceLogo";
import { WeekBars } from "../parts/WeekBars";
import type { SignalSource } from "../slice";
import { usePageWrite, useSignalActions } from "../actions";
import { useSignalViewer } from "../viewer";
import { useOpener } from "../parts/focus";
import { FormDialog, type FormField } from "../parts/FormDialog";
import { KINDS, writes } from "../writes";
import { Section } from "./Section";
import { PendingSources, ModerationActions } from "./PendingSources";
import { SampleReason, useSampleOff } from "./SampleReason";

const REASON_ID = "signal-sources-write-reason";
const COLUMNS = ["name", "state", "health"] as const;
const IMPORT_MAX_BYTES = 2 * 1024 * 1024;

function canImportSource(source: SignalSource): boolean {
  return (
    source.state === "Approved" &&
    source.kind !== "Market data" &&
    !source.kind.toLowerCase().startsWith("market")
  );
}

function importReplyNote(reply: unknown): string {
  if (typeof reply === "object" && reply !== null && !Array.isArray(reply)) {
    const record = reply as Record<string, unknown>;
    if (Object.hasOwn(record, "new") && Object.hasOwn(record, "folded")) {
      const added = record["new"];
      const folded = record["folded"];
      if (
        typeof added === "number" &&
        Number.isInteger(added) &&
        typeof folded === "number" &&
        Number.isInteger(folded)
      ) {
        return `Imported ${String(added)} new (${String(folded)} folded).`;
      }
    }
  }
  return "Feed imported.";
}

function order(sources: SignalSource[], sort: SortDescriptor | undefined): SignalSource[] {
  const column = COLUMNS.find((c) => c === sort?.column);
  if (column === undefined || sort === undefined) return sources;
  const sign = sort.direction === "descending" ? -1 : 1;
  return [...sources].sort((a, b) => {
    if (column === "health" && (a.health === null || b.health === null)) {
      return Number(a.health === null) - Number(b.health === null);
    }
    return sign * (a.sort[column] - b.sort[column]);
  });
}

function Small({ children }: { children: string }) {
  return (
    <small className="mt-1 block text-caption font-normal text-text-tertiary">{children}</small>
  );
}

/** Called, not drawn as an element: a null result is the cell's missing health (n.a.). */
function health(source: SignalSource) {
  if (source.health === null) return null;
  // Keyed by slot, not by text. When the note repeats the reason, the sentence is drawn once.
  const notes = [
    ["reason", source.reason],
    ["note", source.healthNote === source.reason ? null : source.healthNote],
  ] as const;
  return (
    <>
      <StatusBadge set="Signal source states" state={source.health} />
      {notes.map(([slot, text]) => (text === null ? null : <Small key={slot}>{text}</Small>))}
    </>
  );
}

/**
 * A source's tile beside its name, drawn in every row once the service says any listed source has
 * a logo (so the names stay in line): the logo where the page has it, else a plain mark. The list
 * carries no letters for a source, so the mark is an icon. Decoration: the name is beside it.
 */
function SourceTile({ source }: { source: SignalSource }) {
  return (
    <span
      aria-hidden="true"
      data-source-tile
      className="flex size-6 shrink-0 items-center justify-center overflow-hidden rounded-ds-xs bg-surface-subtle text-text-tertiary"
    >
      <SourceLogo source={source} inset="p-0.5">
        <Globe01 className="size-3.5" />
      </SourceLogo>
    </span>
  );
}

const PROPOSAL: readonly FormField[] = [
  { key: "name", kind: "text", label: "Name", missing: "Enter the source's name." },
  { key: "kind", kind: "choice", label: "Kind", options: KINDS.map((k) => k.label), value: "News" },
  {
    key: "url",
    kind: "text",
    label: "Feed address",
    hint: "The https address of the source's feed.",
    missing: "Enter the address of the source's feed.",
  },
];

/** Propose a source: the button, and on a service the form it opens. */
function Propose() {
  const actions = useSignalActions();
  const off = useSampleOff(REASON_ID);
  const opener = useOpener();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        color="primary"
        iconLeading={Plus}
        {...off}
        onPress={() => {
          opener.remember();
          setOpen(true);
        }}
      >
        Propose a source
      </Button>
      {actions === null ? null : (
        <FormDialog
          open={open}
          title="Propose a source"
          intro="A proposed source brings no stories until an Admin approves it."
          fields={PROPOSAL}
          action="Propose"
          onSend={({ text }) => {
            const kind = KINDS.find((k) => k.label === text["kind"])?.key ?? "news";
            const request = writes.source(
              (text["name"] ?? "").trim(),
              kind,
              (text["url"] ?? "").trim(),
            );
            return actions.write(request).then((answer) => answer.refusal);
          }}
          onClose={() => {
            setOpen(false);
          }}
          onGone={opener.restore}
        />
      )}
    </>
  );
}

export function SourcesSection({
  sources,
  weeksHeading,
  more,
  writer,
  pendingOnly = false,
}: {
  sources: SignalSource[];
  weeksHeading: string;
  /** The service's sentence for a cut list, drawn under the table; null when the list is whole. */
  more: string | null;
  writer: boolean;
  pendingOnly?: boolean;
}) {
  const [sort, setSort] = useState<SortDescriptor | undefined>();
  const [importingId, setImportingId] = useState<string | null>(null);
  const importingRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const importSourceIdRef = useRef<string | null>(null);
  const page = usePageWrite();
  const actions = useSignalActions();
  const { profileType } = useSignalViewer();
  const canModerate = profileType === "admin" && page !== null;
  const canImport = writer && page !== null;
  const hasActions = canModerate || canImport;
  const failing = sources.filter((source) => source.health === "Failing");
  const tiles = sources.some((source) => source.logo);

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    const sourceId = importSourceIdRef.current;
    importSourceIdRef.current = null;
    if (importingRef.current) return;
    if (file === undefined || sourceId === null || page === null) return;
    if (file.size === 0) {
      page.note("Feed file is empty.");
      return;
    }
    if (file.size > IMPORT_MAX_BYTES) {
      page.note("Feed file is larger than 2 MiB.");
      return;
    }
    importingRef.current = true;
    setImportingId(sourceId);
    try {
      const answer = await page.send(writes.importSource(sourceId, file));
      if (answer.status === 401 || answer.status === 403) actions?.refresh();
      if (answer.refusal === null && answer.stale !== true) {
        page.note(importReplyNote(answer.reply));
      }
    } finally {
      importingRef.current = false;
      setImportingId(null);
    }
  };

  const moderateSource = async (request: ReturnType<typeof writes.approveSource>, note: string) => {
    if (page === null) return;
    const answer = await page.send(request);
    if (answer.status === 401 || answer.status === 403) actions?.refresh();
    if (answer.refusal === null && answer.stale !== true) page.note(note);
  };

  if (pendingOnly && canModerate) return <PendingSources onModerate={moderateSource} />;

  return (
    <Section
      wide
      title="Sources"
      hint="Stories come only from approved sources. Anyone who writes can propose one; an Admin approves."
      action={writer ? <Propose /> : undefined}
    >
      <input
        ref={fileInputRef}
        type="file"
        accept=".xml,.rss,.atom,application/xml,text/xml,application/rss+xml,application/atom+xml"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          void handleFileChange(event);
        }}
      />
      <SampleReason id={REASON_ID}>Sample data: sources cannot be proposed here.</SampleReason>
      {canModerate && more !== null && (
        <Button color="link-color" href="#/signal/main/settings/pending-sources">
          Review pending sources
        </Button>
      )}
      {failing.length > 0 && (
        <section
          aria-label="Failing sources"
          className="mb-4 rounded-ds-md border border-border-subtle p-3"
        >
          <h3 className="text-small font-semibold">Coverage affected by failed checks</h3>
          <ul className="mt-2 grid gap-2">
            {failing.map((source) => (
              <li key={source.id} className="text-small">
                <strong>{source.name}</strong> · {source.kind}.{" "}
                {source.reason ?? source.healthNote ?? "The latest check failed."}
                {source.lastItem && ` Last item received ${source.lastItem}.`}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-small text-text-secondary">
            Check the publisher for updates while the feed is incomplete.
          </p>
        </section>
      )}
      {sources.length === 0 ? (
        <p className="text-small text-text-tertiary">No sources yet.</p>
      ) : (
        // The table keeps a width its columns can be read at (600px; 760px with its fifth column).
        // Where the section is narrower it scrolls sideways inside a named region the keyboard can
        // reach (as the issuer table does), and the sentence above it says so: it is drawn only
        // while the section is under 600px wide, which is when the table does not fit.
        <div className="@container">
          <p className="mb-2 text-small text-text-tertiary @min-[600px]:hidden">
            Scroll horizontally to see every column.
          </p>
          <div
            role="region"
            aria-label="Sources table"
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            tabIndex={0}
            className="overflow-x-auto rounded-ds-lg bg-surface-card ring-1 ring-border-subtle outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2 [&>div]:overflow-x-visible"
          >
            <Table
              aria-label="Sources"
              size="sm"
              className="min-w-150 2xl:min-w-190"
              sortDescriptor={sort}
              onSortChange={setSort}
            >
              <Table.Header>
                <Table.Head
                  id="name"
                  isRowHeader
                  allowsSorting
                  className="max-2xl:w-1/3"
                  label="Source"
                />
                <Table.Head id="state" allowsSorting label="State" />
                <Table.Head id="health" allowsSorting label="Health" />
                {/* Its own column only from 1536px, where five columns fit beside the section list. */}
                <Table.Head id="check" className="max-2xl:hidden" label="Last check and item" />
                <Table.Head id="weeks" label={weeksHeading} />
                {hasActions ? (
                  <Table.Head id="actions" label={canModerate ? "Admin actions" : "Import"} />
                ) : null}
              </Table.Header>
              <Table.Body
                items={order(sources, sort)}
                dependencies={[canModerate, canImport, importingId]}
              >
                {(source) => (
                  <Table.Row id={source.id}>
                    <Table.Cell>
                      <span className="flex items-center gap-2">
                        {tiles ? <SourceTile source={source} /> : null}
                        <b className="block font-medium text-text-primary">{source.name}</b>
                      </span>
                      <Small>{source.kind}</Small>
                      <div data-last-check className="2xl:hidden">
                        <Small>{`Last check ${source.lastCheck ?? "n.a."}`}</Small>
                        {source.lastCheck === null ? null : (
                          <Small>{`Last item ${source.lastItem ?? "n.a."}`}</Small>
                        )}
                      </div>
                    </Table.Cell>
                    <Table.Cell>
                      <StatusBadge set="Signal source states" state={source.state} />
                      {source.stateNote === null ? null : <Small>{source.stateNote}</Small>}
                    </Table.Cell>
                    <Table.Cell>{health(source)}</Table.Cell>
                    <Table.Cell className="max-2xl:hidden">
                      {source.lastCheck === null ? null : (
                        <>
                          {source.lastCheck}
                          <Small>{`Last item ${source.lastItem ?? "n.a."}`}</Small>
                        </>
                      )}
                    </Table.Cell>
                    <Table.Cell>
                      {source.weeks.length === 0 ? null : <WeekBars weeks={source.weeks} />}
                    </Table.Cell>
                    {hasActions ? (
                      <Table.Cell>
                        <div className="flex flex-wrap gap-2">
                          {canModerate ? (
                            <ModerationActions named source={source} onModerate={moderateSource} />
                          ) : null}
                          {canImport && canImportSource(source) ? (
                            <Button
                              color="secondary"
                              size="sm"
                              aria-label={`Import feed: ${source.name}`}
                              isDisabled={importingId !== null}
                              isLoading={importingId === source.id}
                              onPress={() => {
                                importSourceIdRef.current = source.id;
                                fileInputRef.current?.click();
                              }}
                            >
                              Import feed
                            </Button>
                          ) : null}
                        </div>
                      </Table.Cell>
                    ) : null}
                  </Table.Row>
                )}
              </Table.Body>
            </Table>
          </div>
          {more === null ? null : <p className="mt-3 text-small text-text-tertiary">{more}</p>}
        </div>
      )}
    </Section>
  );
}
