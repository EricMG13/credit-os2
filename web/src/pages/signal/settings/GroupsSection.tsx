// Settings, Groups (mock settings frame 1): each group a row with its avatar and member line, its
// members' avatars (or "Add a member to start"), a Select for who can see it, and Edit members.
// In the sample the visibility is changed in memory only, and New group and Edit members, which
// would write, are disabled with the reason in view. On a service the visibility is written, each
// of the two opens a form, and a row also has Rename and Delete, and Topics where the service says
// which topics post their new stories into the group (the row then lists them).
import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Plus, Users01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { Select } from "@/components/base/select/select";
import { RequestError, request } from "@/pages/connected/api";
import { AvatarLabelGroup } from "../parts/Avatar";
import { AvatarGroup } from "../parts/AvatarGroup";
import { Tags } from "../parts/Tags";
import type { SignalSettingsGroup, SignalSettingsTopic } from "../slice";
import { usePageWrite, useSignalActions } from "../actions";
import { useOpener } from "../parts/focus";
import { FormDialog, type FormField, type FormValues } from "../parts/FormDialog";
import { GroupMembershipButton } from "../parts/GroupMembershipButton";
import { ONBOARDING_MODES, VISIBILITY, writes } from "../writes";
import { SignalViewerContext } from "../viewer";
import { readDirectory } from "./AccountsSection";
import { Section } from "./Section";
import { SampleReason, useSampleOff } from "./SampleReason";

const REASON_ID = "signal-groups-write-reason";
const LINK =
  "inline-flex min-h-6 items-center font-semibold text-text-link outline-focus-ring focus-visible:outline-2";

/**
 * The row's buttons, Delete last. In a narrow row an even grid of two columns on a line of its own
 * (the first spans both when the count is odd); from 28rem one line under the select; from 62rem, where
 * the row has room, one line beside it. The row is the container, not the window.
 */
const ACTIONS = "grid basis-full grid-cols-2 gap-2 @md:flex @md:gap-x-1 @[62rem]:basis-auto";
// In the grid each cell has a hairline outline, so the two columns read as equal buttons; in a line they are plain text buttons.
const ACTION = "w-full ring-1 ring-secondary ring-inset @md:w-auto @md:ring-0";

const NEW_GROUP: readonly FormField[] = [
  { key: "name", kind: "text", label: "Name", missing: "Enter the group's name." },
  {
    key: "visibility",
    kind: "choice",
    label: "Who can see it",
    options: VISIBILITY.map((v) => v.label),
    value: VISIBILITY[0].label,
  },
];
const MEMBERS: readonly FormField[] = [
  { key: "add", kind: "text", label: "Add a member", hint: "The display name they use in Signal." },
  { key: "remove", kind: "text", label: "Remove a member", hint: "The member's display name." },
];

/** What a form is for: a new group (no group), or one of a group's own. */
type Purpose = "members" | "onboarding" | "rename" | "delete" | "topics" | "moderate";
type Form = { open: boolean; groupId: string | null; purpose: Purpose };
type Sent = Promise<string | null>;
/** The parts of the form dialog that differ by purpose. */
type FormParts = {
  title: string;
  intro?: ReactNode;
  fields: readonly FormField[];
  action?: string;
  destructive?: boolean;
  send: (values: FormValues) => Sent;
};

const typed = (values: FormValues, key: string) => (values.text[key] ?? "").trim();
const modeOf = (values: FormValues) =>
  ONBOARDING_MODES.find((mode) => mode.id === values.text["onboarding"])?.id ?? "none";

function onboardingFields(group?: SignalSettingsGroup): FormField[] {
  const membersOnly = group?.visibility === VISIBILITY[1].label;
  return [
    {
      key: "description",
      kind: "text",
      label: "Description",
      maxLength: 160,
      value: group?.description ?? "",
    },
    {
      key: "onboarding",
      kind: "choice",
      label: "Sign-up onboarding",
      hint: "Sign-up onboarding applies to groups set to Visible to everyone.",
      options: membersOnly ? [ONBOARDING_MODES[0]] : ONBOARDING_MODES,
      value: membersOnly ? "none" : (group?.onboardingMode ?? "none"),
    },
  ];
}

function useMemberDirectory(
  open: boolean,
  readUnauthorized?: (text: string) => void,
  refresh?: () => void,
) {
  const [names, setNames] = useState<string[]>([]);
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    setNames([]);
  }
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void request<unknown>("/auth/accounts", { signal: controller.signal })
      .then(readDirectory)
      .then(({ accounts }) => {
        const active = accounts.filter((account) => !account.disabled).slice(0, 1000);
        if (!controller.signal.aborted) {
          setNames([...new Set(active.map((account) => account.display_name))]);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setNames([]);
        if (error instanceof RequestError && error.status === 401) {
          readUnauthorized?.("Your sign-in has ended.");
          return;
        }
        if (error instanceof RequestError && error.status === 403) {
          refresh?.();
          return;
        }
        // Local work-PC and offline sessions continue with the display-name input.
        console.warn("Signal account directory unavailable. Use the display-name field.", error);
      });
    return () => {
      controller.abort();
    };
  }, [open, readUnauthorized, refresh]);
  return open ? names : [];
}

/** Which topics post their new stories into the group: every topic by name, the group's own switched on. */
function topicsForm(
  group: SignalSettingsGroup,
  topics: SignalSettingsTopic[],
  topicsHref: string,
  send: (ids: string[]) => Sent,
): FormParts {
  const title = `Topics for ${group.name}`;
  if (topics.length === 0) {
    return {
      title,
      intro: (
        <>
          No topics yet. A topic is made in Settings, Topics.{" "}
          <a href={topicsHref} className={LINK}>
            Open Topics
          </a>
        </>
      ),
      fields: [],
      send: () => Promise.resolve(null),
    };
  }
  const held = new Set(group.topics ?? []);
  return {
    title,
    fields: [
      {
        key: "topics",
        kind: "switches",
        label: "Topics",
        options: topics.map((topic) => topic.name),
        value: topics.filter((topic) => held.has(topic.id)).map((topic) => topic.name),
        hint: "New stories of the topics switched on are posted into the group as threads from then on. Stories already stored are not posted.",
      },
    ],
    action: "Save",
    send: ({ chosen }) => {
      const names = chosen["topics"] ?? [];
      return send(topics.filter((topic) => names.includes(topic.name)).map((topic) => topic.id));
    },
  };
}

/** The form a service's New group (`group` null) and a row's Edit members, Topics, Rename and Delete open. */
function GroupForm({
  form,
  group,
  visibilityPending,
  topics,
  topicsHref,
  onClose,
  onGone,
}: {
  form: Form;
  group: SignalSettingsGroup | null;
  visibilityPending: boolean;
  topics: SignalSettingsTopic[];
  topicsHref: string;
  onClose: () => void;
  onGone: () => void;
}) {
  const actions = useSignalActions();
  const viewer = useContext(SignalViewerContext);
  const { purpose } = form;
  const directoryOpen =
    actions !== null &&
    viewer?.profileType !== undefined &&
    form.open &&
    purpose === "members" &&
    group !== null;
  const directory = useMemberDirectory(directoryOpen, actions?.readUnauthorized, actions?.refresh);
  if (
    actions === null ||
    (form.groupId !== null && group === null) ||
    (purpose === "moderate" && viewer?.profileType !== "admin")
  ) {
    return null;
  }
  const sent = (request: Parameters<typeof actions.write>[0]): Sent =>
    actions.write(request).then((answer) => answer.refusal);
  // A member added and a member removed are two writes; the second is not sent if the first is refused.
  const members = async (groupId: string, add: string, remove: string) => {
    if (add === "" && remove === "") return "Enter a name to add or to remove.";
    const added = add === "" ? null : await sent(writes.member(groupId, add, true));
    if (added !== null || remove === "") return added;
    return sent(writes.member(groupId, remove, false));
  };
  const parts = (): FormParts => {
    if (group === null) {
      return {
        title: "New group",
        fields: [...NEW_GROUP, ...onboardingFields()],
        action: "Add group",
        send: (values) => {
          const seen =
            VISIBILITY.find((v) => v.label === values.text["visibility"])?.key ?? "everyone";
          const mode = seen === "everyone" ? modeOf(values) : "none";
          const desc = typed(values, "description");
          return sent(
            writes.group(
              typed(values, "name"),
              seen,
              mode === "none" ? undefined : mode,
              desc || undefined,
            ),
          );
        },
      };
    }
    switch (purpose) {
      case "members":
        return {
          title: `Members of ${group.name}`,
          intro: group.memberSummary,
          fields:
            directory.length === 0
              ? MEMBERS
              : [
                  {
                    key: "account",
                    kind: "choice",
                    label: "Choose an account to add",
                    options: [{ id: "", label: "Choose an account" }, ...directory],
                    value: "",
                  },
                  ...MEMBERS,
                ],
          action: "Save members",
          send: (values) => {
            const manual = typed(values, "add");
            const picked = typed(values, "account");
            const chosen = directory.includes(picked) ? picked : "";
            if (manual !== "" && chosen !== "" && manual !== chosen) {
              return Promise.resolve("Choose an account or enter a display name, not both.");
            }
            return members(group.id, manual || chosen, typed(values, "remove"));
          },
        };
      case "onboarding": {
        const membersOnly = group.visibility === VISIBILITY[1].label;
        return {
          title: `Onboarding for ${group.name}`,
          fields: onboardingFields(group),
          action: "Save onboarding",
          send: (values) => {
            if (visibilityPending) {
              return Promise.resolve(
                "Wait for the visibility change to finish, then save onboarding.",
              );
            }
            const mode = membersOnly ? "none" : modeOf(values);
            return sent(writes.groupOnboarding(group.id, mode, typed(values, "description")));
          },
        };
      }
      case "rename":
        return {
          title: `Rename ${group.name}`,
          fields: [
            {
              key: "name",
              kind: "text",
              label: "Name",
              value: group.name,
              missing: "Enter the group's name.",
            },
          ],
          action: "Rename group",
          send: (values) => sent(writes.renameGroup(group.id, typed(values, "name"))),
        };
      case "delete":
        return {
          title: `Delete ${group.name}?`,
          intro: "The group is deleted for everyone. This cannot be undone.",
          fields: [],
          action: "Delete group",
          destructive: true,
          send: () => sent(writes.dropGroup(group.id)),
        };
      case "moderate":
        return {
          title: `Remove ${group.name} and its threads?`,
          intro:
            "This removes the group and all of its threads, comments, reactions and read marks. This cannot be undone.",
          fields: [],
          action: "Remove group and threads",
          destructive: true,
          send: async () => {
            const answer = await actions.write(writes.moderateGroup(group.id));
            if (answer.refusal !== null) actions.refresh();
            return answer.refusal;
          },
        };
      case "topics":
        return topicsForm(group, topics, topicsHref, (ids) =>
          sent(writes.groupTopics(group.id, ids)),
        );
    }
  };
  const { send, ...drawn } = parts();
  return <FormDialog open={form.open} {...drawn} onSend={send} onClose={onClose} onGone={onGone} />;
}

/** The topics that post into the group, by name, in Settings' order; none where the group has none. */
function PostsFrom({
  group,
  topics,
}: {
  group: SignalSettingsGroup;
  topics: SignalSettingsTopic[];
}) {
  const held = new Set(group.topics ?? []);
  const names = topics.filter((topic) => held.has(topic.id)).map((topic) => topic.name);
  if (names.length === 0) return null;
  return (
    <div className="flex basis-full flex-wrap items-center gap-2 text-small text-text-tertiary">
      <span>Posts from</span>
      <Tags tags={names} label={`Topics posted into ${group.name}`} />
    </div>
  );
}

function Row({
  group,
  topics,
  writer,
  visibility,
  visibilityPending,
  onVisibility,
  onOpen,
}: {
  group: SignalSettingsGroup;
  topics: SignalSettingsTopic[];
  writer: boolean;
  visibility: string;
  visibilityPending: boolean;
  onVisibility: (value: string) => void;
  onOpen: (purpose: Purpose) => void;
}) {
  const live = useSignalActions() !== null;
  return (
    <li className="@container flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-border-hairline py-4">
      <div className="min-w-48 flex-1">
        <AvatarLabelGroup
          size="md"
          initials={null}
          icon={Users01}
          title={group.name}
          subtitle={group.memberSummary}
        />
        {group.description ? (
          <p className="mt-1 text-small text-text-secondary">{group.description}</p>
        ) : null}
      </div>
      {group.members.length === 0 ? (
        writer ? (
          <span className="text-small text-text-tertiary">Add a member to start</span>
        ) : null
      ) : (
        <>
          <AvatarGroup monograms={group.members.map((m) => m.initials)} more={group.moreMembers} />
          <ul aria-label={`Members of ${group.name}`} className="sr-only">
            {group.members.map((m) => (
              <li key={m.name}>{m.name}</li>
            ))}
          </ul>
        </>
      )}
      {group.onboardingMode === "auto_join" || group.onboardingMode === "selectable" ? (
        <Badge size="sm">
          {group.onboardingMode === "auto_join" ? "Auto-join" : "Sign-up option"}
        </Badge>
      ) : null}
      <GroupMembershipButton group={group} compact />
      {writer ? (
        <Management
          group={group}
          visibility={visibility}
          visibilityPending={visibilityPending}
          onVisibility={onVisibility}
          onOpen={onOpen}
        />
      ) : null}
      {live ? <PostsFrom group={group} topics={topics} /> : null}
    </li>
  );
}

function Management({
  group,
  visibility,
  visibilityPending,
  onVisibility,
  onOpen,
}: Pick<
  Parameters<typeof Row>[0],
  "group" | "visibility" | "visibilityPending" | "onVisibility" | "onOpen"
>) {
  const off = useSampleOff(REASON_ID);
  const live = useSignalActions() !== null;
  const viewer = useContext(SignalViewerContext);
  const admin = live && viewer?.profileType === "admin";
  // On a service only: the sample has nothing to write to, and draws no control that would.
  const more: [Purpose, string][] = [
    ["onboarding", "Onboarding"],
    ["topics", "Topics"],
    ["rename", "Rename"],
    ["delete", "Delete"],
  ];
  const offered = more.filter(
    ([purpose]) =>
      live &&
      (purpose !== "topics" || group.topics !== null) &&
      (purpose !== "onboarding" || group.onboardingMode !== undefined),
  );
  if (admin) offered.push(["moderate", "Remove group and threads"]);
  return (
    <>
      <Select
        aria-label={`Visibility: ${group.name}`}
        className="w-50"
        items={group.visibilityOptions.map((id) => ({ id, label: id }))}
        value={visibility}
        onChange={(key) => {
          onVisibility(String(key));
        }}
      >
        {(item) => <Select.Item id={item.id} label={item.label} />}
      </Select>
      <div className={ACTIONS}>
        <Button
          color="tertiary"
          aria-label={`Edit members: ${group.name}`}
          className={cx(ACTION, offered.length % 2 === 0 && "col-span-2 @md:col-span-1")}
          {...off}
          onPress={() => {
            onOpen("members");
          }}
        >
          Edit members
        </Button>
        {offered.map(([purpose, word]) => (
          <Button
            key={purpose}
            color="tertiary"
            aria-label={`${word}: ${group.name}`}
            className={ACTION}
            isDisabled={purpose === "onboarding" && visibilityPending}
            onPress={() => {
              onOpen(purpose);
            }}
          >
            {word}
          </Button>
        ))}
      </div>
    </>
  );
}

export function GroupsSection({
  groups,
  topics,
  writer,
  topicsHref,
  visibility,
  visibilityPending = () => false,
  onVisibility,
}: {
  groups: SignalSettingsGroup[];
  writer: boolean;
  /** Settings' topics, which a group's Topics form lists by name. */
  topics: SignalSettingsTopic[];
  /** Settings, Topics: where a topic is made. */
  topicsHref: string;
  visibility: (group: SignalSettingsGroup) => string;
  visibilityPending?: (group: SignalSettingsGroup) => boolean;
  onVisibility: (group: SignalSettingsGroup, value: string) => void;
}) {
  const off = useSampleOff(REASON_ID);
  const page = usePageWrite();
  const [seeding, setSeeding] = useState(false);
  const seedingRef = useRef(false);
  const seed = async () => {
    if (page === null || seedingRef.current) return;
    seedingRef.current = true;
    setSeeding(true);
    try {
      await page.send(writes.seedStarterGroups());
    } finally {
      seedingRef.current = false;
      setSeeding(false);
    }
  };
  // A deleted group's row goes with its Delete: New group then takes focus.
  const first = useRef<HTMLButtonElement>(null);
  const opener = useOpener(() => first.current);
  const [form, setForm] = useState<Form>({ open: false, groupId: null, purpose: "members" });
  const liveGroup =
    form.groupId === null ? null : (groups.find((group) => group.id === form.groupId) ?? null);
  const open = (groupId: string | null, purpose: Purpose = "members") => {
    opener.remember();
    setForm({ open: true, groupId, purpose });
  };
  return (
    <Section
      title="Groups"
      hint="A group has a thread for every story shared to it."
      action={
        writer ? (
          <div className="flex flex-wrap items-center gap-2">
            {page !== null ? (
              <Button color="secondary" isDisabled={seeding} onPress={() => void seed()}>
                Seed starter groups
              </Button>
            ) : null}
            <Button
              ref={first}
              color="primary"
              iconLeading={Plus}
              {...off}
              onPress={() => {
                open(null);
              }}
            >
              New group
            </Button>
          </div>
        ) : undefined
      }
    >
      {writer ? (
        <>
          <SampleReason id={REASON_ID}>
            Sample data: groups and their members cannot be changed here.
          </SampleReason>
          <GroupForm
            key={form.groupId === null ? "new" : `${form.purpose} ${form.groupId}`}
            form={form}
            group={liveGroup}
            visibilityPending={liveGroup !== null && visibilityPending(liveGroup)}
            topics={topics}
            topicsHref={topicsHref}
            onClose={() => {
              setForm((current) => (current === form ? { ...current, open: false } : current));
            }}
            onGone={opener.restore}
          />
        </>
      ) : null}
      {groups.length === 0 ? (
        <p className="text-small text-text-tertiary">No groups yet.</p>
      ) : (
        <ul>
          {groups.map((group) => (
            <Row
              key={group.id}
              group={group}
              topics={topics}
              writer={writer}
              visibility={visibility(group)}
              visibilityPending={visibilityPending(group)}
              onVisibility={(value) => {
                onVisibility(group, value);
              }}
              onOpen={(purpose) => {
                open(group.id, purpose);
              }}
            />
          ))}
        </ul>
      )}
    </Section>
  );
}
