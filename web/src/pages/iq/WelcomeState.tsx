import { useResource } from "../connected/useResource";
import { watchlistsApi } from "../connected/workbench/workbenchApi";
import { listTopics } from "./apiV2";
import type { PickedTopic } from "./workbenchTypes";

const UNSUITABLE = /[$£€]|^(?:Stage Co|Idea Co|Issuer Co)$/i;

async function loadStarters(signal: AbortSignal) {
  const [topics, watchlists] = await Promise.allSettled([
    listTopics("", signal),
    watchlistsApi.list(signal),
  ]);
  if (signal.aborted) return [];
  for (const result of [topics, watchlists]) {
    if (result.status === "rejected") console.warn("Failed to load IQ starters", result.reason);
  }
  if (topics.status === "rejected") return [];

  const lists = watchlists.status === "fulfilled" ? (watchlists.value ?? []) : [];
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
}: {
  onSelectStarter: (prompt: string, topic?: PickedTopic) => void;
}) {
  const { value: items } = useResource(loadStarters);
  return (
    <section className="m-auto grid w-full max-w-lg justify-items-center gap-4 py-6 text-center">
      <h2 className="font-display text-h2 font-semibold">What are you researching?</h2>
      {items && items.length < 3 && (
        <p>Ask a question below, or type / for skills and @ for topics.</p>
      )}
      {Boolean(items?.length) && (
        <div className="flex flex-wrap justify-center gap-2">
          {items?.map(({ key, name, publicKey }) => (
            <button
              key={key}
              type="button"
              className="max-w-full cursor-pointer rounded-lg border border-border-control
            bg-bg-primary px-3 py-1.5 text-left text-sm text-text-primary
            wrap-anywhere whitespace-normal hover:bg-bg-primary_hover"
              onClick={() => {
                onSelectStarter(`What stands out about ${name}?`, { key, name, publicKey });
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
