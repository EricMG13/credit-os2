import { useCallback, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { request } from "../../connected/api";
import { useResource } from "../../connected/useResource";
import type { SignalSource } from "../slice";
import { writes } from "../writes";
import { Section } from "./Section";

type Moderate = (write: ReturnType<typeof writes.approveSource>, note: string) => Promise<void>;

export function ModerationActions(
  props: {
    revision?: string;
    onModerate: Moderate;
  } & (
    | {
        /** Name each button for its source (a table row's buttons). */
        named: true;
        source: Pick<SignalSource, "id" | "state" | "name">;
      }
    | {
        /** The proposals list sits under the source's name, so its buttons need none. */
        named?: false;
        source: Pick<SignalSource, "id" | "state">;
      }
  ),
) {
  const { source, revision, onModerate } = props;
  const named = props.named === true ? props.source.name : undefined;
  const approve =
    revision === undefined
      ? writes.approveSource(source.id)
      : writes.reviewSource(source.id, revision, "approved");
  const pause =
    revision === undefined
      ? writes.pauseSource(source.id)
      : writes.reviewSource(source.id, revision, "paused");
  return (
    <>
      <Button
        color="secondary"
        size="sm"
        aria-label={named === undefined ? undefined : `Approve: ${named}`}
        isDisabled={source.state === "Approved"}
        onPress={() => void onModerate(approve, "Source approved.")}
      >
        Approve
      </Button>
      <Button
        color="secondary"
        size="sm"
        aria-label={named === undefined ? undefined : `Pause: ${named}`}
        isDisabled={source.state === "Paused"}
        onPress={() => void onModerate(pause, "Source paused.")}
      >
        Pause
      </Button>
    </>
  );
}

type Proposal = { id: string; name: string; kind: string; by: string; revision: string };

function isProposal(value: unknown): value is Proposal {
  return (
    typeof value === "object" &&
    value !== null &&
    "id" in value &&
    typeof value.id === "string" &&
    /^[1-9][0-9]{0,17}$/.test(value.id) &&
    "name" in value &&
    typeof value.name === "string" &&
    "kind" in value &&
    typeof value.kind === "string" &&
    "revision" in value &&
    typeof value.revision === "string" &&
    /^[a-f0-9]{32}$/.test(value.revision) &&
    "by" in value &&
    typeof value.by === "string"
  );
}

async function readProposals(
  after: string,
  signal: AbortSignal,
): Promise<{ sources: Proposal[]; more: boolean }> {
  const { sources, more } = await request<{ sources?: unknown; more?: unknown }>(
    `/signal/api/admin/sources/pending?after=${after}`,
    {
      signal,
    },
  );
  if (!Array.isArray(sources) || !sources.every(isProposal) || typeof more !== "boolean")
    throw new Error("Pending sources could not be loaded.");
  return { sources, more };
}

/** The Admin’s pending filter on the Sources screen, independent of the bounded snapshot table. */
export function PendingSources({ onModerate }: { onModerate: Moderate }) {
  const [pages, setPages] = useState(["0"]);
  const after = pages.at(-1) ?? "0";
  const load = useCallback((signal: AbortSignal) => readProposals(after, signal), [after]);
  const { value, error, retry } = useResource(load);
  const next = value?.sources.at(-1)?.id;
  const moderate: Moderate = async (write, note) => {
    await onModerate(write, note);
    retry();
  };
  return (
    <Section
      title="Pending sources"
      action={
        <Button color="link-color" href="#/signal/main/settings/sources">
          View all sources
        </Button>
      }
    >
      <div className="grid gap-3">
        {error ? (
          <p role="alert">
            Pending sources could not be loaded.{" "}
            <Button color="link-color" onPress={retry}>
              Try again
            </Button>
          </p>
        ) : value === undefined ? (
          <p role="status">Loading pending sources…</p>
        ) : value.sources.length === 0 ? (
          <p>
            {pages.length === 1
              ? "No sources are awaiting review."
              : "No pending sources on this page."}
          </p>
        ) : (
          <ul className="divide-y divide-border-hairline">
            {value.sources.map((source) => (
              <li
                key={source.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2"
              >
                <div>
                  <strong className="text-small text-text-primary">{source.name}</strong>
                  <p className="text-caption text-text-secondary">
                    {source.kind} · Proposed by {source.by}
                  </p>
                </div>
                <div className="flex gap-2">
                  <ModerationActions
                    source={{ id: source.id, state: "Proposed" }}
                    revision={source.revision}
                    onModerate={moderate}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="flex gap-2">
          {pages.length > 1 && (
            <Button
              color="secondary"
              size="sm"
              onPress={() => {
                setPages((prev) => prev.slice(0, -1));
              }}
            >
              Previous proposals
            </Button>
          )}
          {value?.more && next && (
            <Button
              color="secondary"
              size="sm"
              onPress={() => {
                setPages((prev) => [...prev, next]);
              }}
            >
              Next proposals
            </Button>
          )}
        </div>
      </div>
    </Section>
  );
}
