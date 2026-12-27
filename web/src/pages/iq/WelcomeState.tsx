import { Button } from "@/components/base/buttons/button";
import { useResource } from "../connected/useResource";
import { watchlistsApi } from "../connected/workbench/workbenchApi";
import { getStarters, listTopics, type TopicsReply } from "./apiV2";
import { LIBRARY_UNAVAILABLE } from "./selectionAdapter";
import type { StarterItem, StartersReply } from "./selectionTypes";
import type { PickedTopic } from "./workbenchTypes";

const NO_STARTERS = (): Promise<StartersReply> => Promise.resolve({ starters: [] });
const NO_LEGACY = (): Promise<TopicsReply["issuers"]> => Promise.resolve([]);
const UNSUITABLE = /[$£€]|^(?:Stage Co|Idea Co|Issuer Co)$/i;

async function loadLegacyStarters(signal: AbortSignal): Promise<TopicsReply["issuers"]> {
  const [topics, watchlists] = await Promise.allSettled([
    listTopics("", signal),
    watchlistsApi.listCollection(signal),
  ]);
  if (signal.aborted) return [];
  for (const result of [topics, watchlists]) {
    if (result.status === "rejected") console.warn("Failed to load IQ starters", result.reason);
  }
  if (topics.status === "rejected") return [];

  const lists = watchlists.status === "fulfilled" ? (watchlists.value?.items ?? []) : [];
  const members = new Set(lists.flatMap(({ kind, items }) => (kind === "issuers" ? items : [])));
  const names = new Map<string, number>();
  for (const { name } of topics.value.issuers) names.set(name, (names.get(name) ?? 0) + 1);
  const eligible = topics.value.issuers.filter(({ name }) => {
    const label = name.trim();
    return label !== "" && !UNSUITABLE.test(label);
  });
  const priority = eligible.filter(
    ({ key, name, publicKey }) =>
      members.has(key) ||
      (publicKey && members.has(publicKey)) ||
      (members.has(name) && names.get(name) === 1),
  );
  const picked = new Set(priority.map(({ key }) => key));
  const retained = eligible.filter(({ key, hasRun }) => hasRun && !picked.has(key));
  return [...priority, ...retained].slice(0, 3);
}

export function WelcomeState({
  onSelectStarter,
  onSelectLegacyStarter,
  onAsk,
  onNote,
  loadStarters = true,
}: {
  onSelectStarter: (starter: StarterItem) => void;
  onSelectLegacyStarter?: (prompt: string, topic?: PickedTopic) => void;
  onAsk?: () => void;
  onNote?: () => void;
  loadStarters?: boolean;
}) {
  const { value, error, retry } = useResource(loadStarters ? getStarters : NO_STARTERS);
  const { value: legacyItems } = useResource(loadStarters ? NO_LEGACY : loadLegacyStarters);
  if (!loadStarters) {
    return (
      <section className="m-auto grid w-full max-w-lg justify-items-center gap-4 py-6 text-center">
        <h2 className="font-display text-h2 font-semibold">What are you researching?</h2>
        {legacyItems && legacyItems.length < 3 && (
          <p>Ask a question below, or type / for skills and @ for topics.</p>
        )}
        {Boolean(legacyItems?.length) && (
          <div className="flex flex-wrap justify-center gap-2">
            {legacyItems?.map(({ key, name, publicKey }) => (
              <button
                key={key}
                type="button"
                className="max-w-full cursor-pointer rounded-lg border border-border-control
              bg-bg-primary px-3 py-1.5 text-left text-sm text-text-primary
              wrap-anywhere whitespace-normal hover:bg-bg-primary_hover"
                onClick={() => {
                  onSelectLegacyStarter?.(`What stands out about ${name}?`, {
                    key,
                    name,
                    publicKey,
                  });
                }}
              >
                {name}
              </button>
            ))}
          </div>
        )}
      </section>
    );
  }
  const starters = value?.starters ?? [];
  return (
    <section className="m-auto grid w-full max-w-lg justify-items-center gap-4 py-6 text-center">
      <h2 className="font-display text-h2 font-semibold">What are you researching?</h2>
      {(onAsk || onNote) && (
        <div className="flex flex-wrap justify-center gap-2">
          {onAsk && (
            <Button size="sm" color="secondary" className="min-h-9" onPress={onAsk}>
              Ask a question
            </Button>
          )}
          {onNote && (
            <Button size="sm" color="secondary" className="min-h-9" onPress={onNote}>
              Start a note
            </Button>
          )}
        </div>
      )}
      {error ? (
        <p role="alert">
          {LIBRARY_UNAVAILABLE}{" "}
          <button type="button" className="cs-util-btn" onClick={retry}>
            Retry
          </button>
        </p>
      ) : !starters.length ? (
        onAsk ? (
          <p className="text-small text-text-small-strong">Type / for skills or @ for topics.</p>
        ) : (
          <p>Ask a question below, or type / for skills and @ for topics.</p>
        )
      ) : (
        <div className="flex flex-wrap justify-center gap-2">
          {starters.map((item) => (
            <button
              key={item.starterHandle}
              type="button"
              className="cs-util-btn min-h-9"
              onClick={() => {
                onSelectStarter(item);
              }}
            >
              {item.text}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
