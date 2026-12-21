// Every write the Signal service takes from the screens, as the request to make. Paths are the
// service's own under its API; the live page puts them under /signal/api, which the application's
// server answers. A path segment can contain lowercase letters, digits, and hyphens.
import type { SignalWrite } from "./actions";
import type { SignalGroup } from "./slice";

type OnboardingMode = NonNullable<SignalGroup["onboardingMode"]>;

const part = encodeURIComponent;
const post = (path: string, body?: Record<string, unknown>): SignalWrite =>
  body === undefined ? { method: "POST", path } : { method: "POST", path, body };
const remove = (path: string): SignalWrite => ({ method: "DELETE", path });
/** A state the service holds as present or absent: POST sets it, DELETE takes it away. */
const held = (on: boolean, path: string): SignalWrite => (on ? post(path) : remove(path));

/** A topic's rule: the kinds are the service's keys, not the labels the page draws. */
export type TopicRule = { name: string; keywords: string[]; kinds: string[] };

/**
 * An issuer of the watchlist as a writer gives it. An edit replaces all three, so each is sent: no
 * aliases is an empty list, and no SEC number is null. The form sends no library key, and the
 * service keeps the stored one: an Admin links only in the issuers list (R17-35).
 */
export type IssuerForm = {
  name: string;
  aliases: string[];
  cik: string | null;
};

/** The kinds of story and source a writer chooses among: the label the page draws and the key the service takes. */
export const KINDS = [
  { key: "news", label: "News" },
  { key: "regulator", label: "Regulatory cases" },
  { key: "ratings", label: "Rating actions" },
  { key: "research", label: "Research" },
] as const;

/** Who can see a group: the delivered label and the word the service takes. */
export const VISIBILITY = [
  { key: "everyone", label: "Visible to everyone" },
  { key: "invited", label: "Members only" },
] as const;

export const ONBOARDING_MODES = [
  { id: "none", label: "Not shown at sign-up" },
  { id: "selectable", label: "Selectable at sign-up" },
  { id: "auto_join", label: "Auto-join new accounts" },
] as const;

export const writes = {
  save: (story: string, on: boolean) => held(on, `/stories/${part(story)}/save`),
  follow: (topic: string, on: boolean) => held(on, `/topics/${part(topic)}/follow`),
  /** A story shared to a group, a note thread, or both: the note becomes the first comment. */
  thread: (group: string, story: string | null, note: string) =>
    post(`/groups/${part(group)}/threads`, {
      ...(story === null ? {} : { story }),
      ...(note === "" ? {} : { note }),
    }),
  comment: (thread: string, text: string) => post(`/threads/${part(thread)}/comments`, { text }),
  reply: (comment: string, text: string) => post(`/comments/${part(comment)}/replies`, { text }),
  react: (comment: string, word: string, on: boolean) =>
    held(on, `/comments/${part(comment)}/reactions/${part(word.toLowerCase())}`),
  /** Its author's, while the service still takes it (the comment's `canEdit`, `canRemove`). */
  editComment: (comment: string, text: string) => post(`/comments/${part(comment)}/edit`, { text }),
  dropComment: (comment: string) => remove(`/comments/${part(comment)}`),
  /** `seen` is the build time of the snapshot the thread was drawn from: nothing later is marked read. */
  readThread: (thread: string, seen: string | null = null) =>
    post(`/threads/${part(thread)}/read`, seen === null ? undefined : { seen }),
  group: (
    name: string,
    visibility: string,
    onboardingMode?: OnboardingMode,
    description?: string,
  ) =>
    post("/groups", {
      name,
      visibility,
      onboarding_mode: onboardingMode,
      description,
    }),
  joinGroup: (group: string) => post(`/groups/${part(group)}/join`),
  // Leaving a private group removes access, so the reread drops held view state.
  leaveGroup: (group: string): SignalWrite => ({
    ...post(`/groups/${part(group)}/leave`),
    fresh: true,
  }),
  groupOnboarding: (group: string, onboardingMode: OnboardingMode, description: string) =>
    post(`/groups/${part(group)}/onboarding`, { onboarding_mode: onboardingMode, description }),
  seedStarterGroups: () => post("/groups/seed-starter"),
  renameGroup: (group: string, name: string) => post(`/groups/${part(group)}/rename`, { name }),
  /** Refused while the group holds threads or a digest names it. */
  dropGroup: (group: string) => remove(`/groups/${part(group)}`),
  /** The topics whose new stories are posted into the group: the whole set, replacing the last. */
  groupTopics: (group: string, topics: string[]) =>
    post(`/groups/${part(group)}/topics`, { topics }),
  visibility: (group: string, visibility: string) =>
    post(`/groups/${part(group)}/visibility`, { visibility }),
  member: (group: string, name: string, on: boolean) =>
    post(`/groups/${part(group)}/members${on ? "" : "/remove"}`, { name }),
  /** A thread rule is a group's own. */
  rule: (group: string, rule: string, on: boolean) =>
    post(`/groups/${part(group)}/rules`, { rule, on }),
  notification: (event: string, channel: string, on: boolean) =>
    post("/notifications", { event, channel, on }),
  /** `id` null adds a topic; otherwise the topic is changed. */
  topic: (id: string | null, rule: TopicRule) =>
    post(id === null ? "/topics" : `/topics/${part(id)}/edit`, rule),
  dropTopic: (id: string) => remove(`/topics/${part(id)}`),
  followIssuer: (issuer: string, on: boolean) => held(on, `/issuers/${part(issuer)}/follow`),
  /** `id` null adds an issuer; otherwise every field of the issuer is replaced. */
  issuer: (id: string | null, form: IssuerForm) =>
    post(id === null ? "/issuers" : `/issuers/${part(id)}/edit`, form),
  dropIssuer: (id: string) => remove(`/issuers/${part(id)}`),
  source: (name: string, kind: string, url: string) => post("/sources", { name, kind, url }),
  importSource: (
    source: string,
    rawBody: Blob | ArrayBuffer | Uint8Array<ArrayBuffer>,
    contentType = "application/xml",
  ): SignalWrite => ({
    method: "POST",
    path: `/sources/${part(source)}/import`,
    rawBody,
    contentType,
  }),
  reviewSource: (source: string, revision: string, state: "approved" | "paused") =>
    post(`/admin/sources/${part(source)}/review`, { revision, state }),
  approveSource: (source: string) => post(`/admin/sources/${part(source)}/approve`),
  pauseSource: (source: string) => post(`/admin/sources/${part(source)}/pause`),
  moderateThread: (thread: string) => remove(`/admin/threads/${part(thread)}`),
  moderateComment: (comment: string) => remove(`/admin/comments/${part(comment)}`),
  moderateGroup: (group: string) =>
    post(`/admin/groups/${part(group)}/remove`, { with_threads: true }),
  /** `id` null adds a digest; `form` holds the strings the service delivered, as chosen. */
  digest: (id: string | null, form: Record<string, unknown>) =>
    post(id === null ? "/digests" : `/digests/${part(id)}/edit`, form),
  dropDigest: (id: string) => remove(`/digests/${part(id)}`),
  runDigest: (id: string) => post(`/digests/${part(id)}/run`),
  /** Explicitly mark every issue in the digest read. */
  readDigest: (id: string) => post(`/digests/${part(id)}/read`),
  readDigestIssue: (digest: string, issue: string) =>
    post(`/digests/${part(digest)}/issues/${part(issue)}/read`),
};
