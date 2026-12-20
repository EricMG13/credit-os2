import { call } from "./api";

export type SkillItem = {
  id: string;
  stage: number;
  name: string;
  blurb: string;
  mode: "read" | "draft_run" | "files" | "plan";
  topicScope: "one" | "many";
  requiresEvidenceCheck: boolean;
  viewFirstPoints: readonly string[];
  available: boolean;
  slice: number;
  unavailableReason: string | null;
};

type TopicItem = { key: string; name: string; count?: number; label?: "public" | "private" };
type TopicGroup = { status: "ready" | "unavailable"; items: readonly TopicItem[] };

export type TopicsReply = {
  issuers: readonly {
    key: string;
    name: string;
    asOf: string | null;
    hasRun: boolean;
    runLabel?: "public" | "private" | null;
    ticker?: string | null;
    aliases?: readonly string[];
    badge?: string | null;
  }[];
  watchlists: readonly TopicItem[];
  sectors: TopicGroup;
  industries: TopicGroup;
  markets: { available: boolean; reason: string | null; items: readonly TopicItem[] };
};

export function listSkills(o: {
  stage?: number;
  query?: string;
  signal?: AbortSignal;
}): Promise<{ skills: readonly SkillItem[] }> {
  const q = new URLSearchParams();
  if (o.stage !== undefined) q.set("stage", String(o.stage));
  q.set("q", o.query ?? "");
  return call(`/connected/iq/skills?${q.toString()}`, { signal: o.signal });
}

export function listTopics(query: string, signal?: AbortSignal): Promise<TopicsReply> {
  return call(`/connected/iq/topics?q=${encodeURIComponent(query)}`, { signal });
}
