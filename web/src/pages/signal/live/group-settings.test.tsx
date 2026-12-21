// Settings on a service, the parts kept by group: a group's name, its removal, the topics that post
// into it, and its own thread rules. Over the service's sample (groups 3 Committee prep, 1 Leveraged
// credit, 2 Shipping desk; topics 1 Packaging, 2 Telecoms, 3 Shipping). Paths, bodies, names and
// sentences are written out by hand.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { SignalActionsContext, type SignalActions } from "../actions";
import { GroupsSection } from "../settings/GroupsSection";
import type { SignalSettingsRule } from "../slice";
import { page, settled, show, withMain, type Json } from "../test-helpers";
import { writes } from "../writes";
import {
  content,
  currentWith,
  lookAgain,
  never,
  refusal,
  serve,
  showLive,
  type Snapshot,
} from "./test-helpers";

const HINT =
  "New stories of the topics switched on are posted into the group as threads from then on. Stories already stored are not posted.";

const DIRECTORY = {
  accounts: [
    {
      id: 8,
      display_name: "Lea P",
      disabled: false,
      profile_type: "reader",
      signed_in_at: null,
    },
  ],
};

async function settings(section: string, edit?: (snapshot: Snapshot) => void) {
  const service = serve(currentWith(edit));
  showLive(`#/signal/main/settings/${section}`);
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  return service;
}
const groupOf = (snapshot: Snapshot, id: string) => {
  const group = snapshot.settings.groups.find((one) => one.id === id);
  if (group === undefined) throw new Error(`the sample holds group ${id}`);
  return group;
};
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const flip = (name: string) => {
  fireEvent.click(screen.getByRole("switch", { name }));
};
const row = (name: string) =>
  within(
    content()
      .getAllByRole("listitem")
      .find((item) => item.querySelector("p")?.textContent === name) as HTMLElement,
  );

describe("a group's row on a service", () => {
  it("names the management actions for each group", async () => {
    await settings("groups");
    for (const name of ["Committee prep", "Leveraged credit", "Shipping desk"]) {
      expect(
        row(name)
          .getAllByRole("button")
          .filter((button) =>
            /^(Edit members|Onboarding|Topics|Rename|Delete):/.test(
              button.getAttribute("aria-label") ?? "",
            ),
          )
          .map((button) => [button.textContent, button.getAttribute("aria-label")]),
      ).toEqual([
        ["Edit members", `Edit members: ${name}`],
        ["Onboarding", `Onboarding: ${name}`],
        ["Topics", `Topics: ${name}`],
        ["Rename", `Rename: ${name}`],
        ["Delete", `Delete: ${name}`],
      ]);
    }
  });

  it("lays its buttons out as one group, Delete last: a grid of two columns in a narrow row", async () => {
    await settings("groups");
    const holder = row("Shipping desk").getByRole("button", {
      name: /^Edit members:/,
    }).parentElement as HTMLElement;
    const buttons = within(holder).getAllByRole("button");
    expect(buttons.every((button) => button.parentElement === holder)).toBe(true);
    expect(holder.className).toContain("grid-cols-2");
    expect(buttons.at(-1)).toHaveTextContent("Delete");
    expect(buttons[0]).toHaveClass("col-span-2");
  });

  it("has no Topics where the service says nothing of a group's topics", async () => {
    await settings("groups", (snapshot) => {
      for (const group of snapshot.settings.groups) Reflect.deleteProperty(group, "topics");
    });
    expect(content().queryByRole("button", { name: /^Topics: / })).toBeNull();
    expect(content().getAllByRole("button", { name: /^Rename: / })).toHaveLength(3);
    // Four fill the grid evenly.
    const first = row("Shipping desk").getByRole("button", { name: /^Edit members: / });
    expect(first).not.toHaveClass("col-span-2");
    expect(row("Shipping desk").getByRole("button", { name: /^Delete: / }).className).not.toContain(
      "col-span-2",
    );
  });

  it("lists the topics that post into it, by name, and nothing where there are none", async () => {
    await settings("groups", (snapshot) => {
      groupOf(snapshot, "1").topics = ["1", "3"];
    });
    const posted = row("Leveraged credit").getByRole("list", {
      name: "Topics posted into Leveraged credit",
    });
    expect(
      within(posted)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Packaging", "Shipping"]);
    expect(row("Leveraged credit").getByText("Posts from")).toBeInTheDocument();
    expect(row("Shipping desk").queryByText("Posts from")).toBeNull();
    expect(content().getAllByRole("list", { name: /^Topics posted into / })).toHaveLength(1);
  });

  it("lets a reader join and leave groups with no management controls", async () => {
    await settings("groups", (snapshot) => {
      Object.assign(snapshot.viewer, {
        role: "reader",
        roleLabel: "Reader",
        profileType: "reader",
      });
      const group = snapshot.groups.find((one) => one.id === "1");
      if (group === undefined) throw new Error("the sample holds group 1");
      const emptyMembership = {
        isMember: false,
        canJoin: true,
        members: [],
        moreMembers: null,
        memberSummary: "No members yet",
      };
      Object.assign(group, emptyMembership);
      Object.assign(groupOf(snapshot, "1"), emptyMembership);
      snapshot.settings.groups = snapshot.settings.groups.filter((group) => group.id !== "3");
    });
    expect(screen.getByRole("tab", { name: "Groups" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: "Join: Leveraged credit" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Leave: Shipping desk" })).toBeEnabled();
    expect(row("Leveraged credit").getAllByText("No members yet")).toHaveLength(1);
    expect(
      content().queryByRole("button", {
        name: /New group|Seed starter groups|Visibility:|Topics:|Rename:|Delete:|Edit members:|Onboarding:/,
      }),
    ).toBeNull();
  });

  it("changes the group page action after a reader joins", async () => {
    const draft = currentWith((snapshot) => {
      Object.assign(snapshot.viewer, {
        role: "reader",
        roleLabel: "Reader",
        profileType: "reader",
      });
      const group = snapshot.groups.find((one) => one.id === "1");
      if (group === undefined) throw new Error("the sample holds group 1");
      Object.assign(group, {
        isMember: false,
        canJoin: true,
        description: "Desk updates",
      });
    });
    const service = serve(draft);
    service.replies.set("POST /signal/api/groups/1/join", () => {
      const group = draft.scenes[0].snapshot.groups.find((one) => one.id === "1");
      if (group === undefined) throw new Error("the sample holds group 1");
      Object.assign(group, { isMember: true, canJoin: false });
      return Response.json({ group: "1", joined: true });
    });
    showLive("#/signal/main/group/1");
    expect(await screen.findByText("Desk updates")).toBeInTheDocument();
    press("Join group");
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Leave group" })).toBeEnabled();
    });
    press("Leave group");
    await waitFor(() => {
      expect(service.writes()).toContain("POST /signal/api/groups/1/leave");
    });
  });

  it("refreshes the snapshot after leaving a private group", async () => {
    expect(writes.leaveGroup("2").fresh).toBe(true);
    const service = serve(currentWith());
    service.replies.set("POST /signal/api/groups/2/leave", () => {
      service.snapshot = currentWith((snapshot) => {
        snapshot.groups = snapshot.groups.filter((group) => group.id !== "2");
        snapshot.channels.groups = snapshot.channels.groups.filter((group) => group.id !== "2");
      });
      return Response.json({ group: "2", joined: false });
    });
    showLive("#/signal/main/group/2");
    fireEvent.click(await screen.findByRole("button", { name: "Leave group" }));
    const unavailable = await screen.findByText("This group does not exist or is not open to you.");
    expect(unavailable).toBeVisible();
    expect(screen.queryByRole("link", { name: /Shipping desk/ })).toBeNull();
  });

  it("ignores a rapid double-press when leaving a private group", async () => {
    const service = serve(currentWith());
    const path = "POST /signal/api/groups/2/leave";
    let finish!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    let calls = 0;
    service.replies.set(path, (init) => {
      calls += 1;
      if (calls > 1) return refusal(404, "no group with id 2")(init);
      service.snapshot = currentWith((snapshot) => {
        snapshot.groups = snapshot.groups.filter((group) => group.id !== "2");
        snapshot.channels.groups = snapshot.channels.groups.filter((group) => group.id !== "2");
      });
      return pending;
    });
    showLive("#/signal/main/group/2");
    const leave = await screen.findByRole("button", { name: "Leave group" });
    act(() => {
      fireEvent.click(leave);
      fireEvent.click(leave);
    });
    await waitFor(() => {
      expect(service.writes()).toContain(path);
    });
    finish(Response.json({ group: "2", joined: false }));
    const unavailable = await screen.findByText("This group does not exist or is not open to you.");
    expect(unavailable).toBeVisible();
    await settled();
    expect(service.writes().filter((call) => call === path)).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows onboarding status, edits the description, and seeds starter groups", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(groupOf(snapshot, "1"), {
        onboardingMode: "auto_join",
        description: "Updates",
      });
    });
    expect(row("Leveraged credit").getByText("Auto-join")).toBeInTheDocument();
    press("Onboarding: Leveraged credit");
    fireEvent.change(screen.getByRole("textbox", { name: /^Description/ }), {
      target: { value: "Daily updates" },
    });
    press("Save onboarding");
    await waitFor(() => {
      expect(service.writes()).toContain("POST /signal/api/groups/1/onboarding");
    });
    expect(JSON.parse(String(service.bodies[0])) as unknown).toEqual({
      onboarding_mode: "auto_join",
      description: "Daily updates",
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    let finish!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    const path = "POST /signal/api/groups/seed-starter";
    service.replies.set(path, () => pending);
    const seed = screen.getByRole("button", { name: "Seed starter groups" });
    act(() => {
      fireEvent.click(seed);
      fireEvent.click(seed);
    });
    expect(seed).toBeDisabled();
    await waitFor(() => {
      expect(service.writes()).toContain(path);
    });
    finish(Response.json({ groups: ["4", "5", "6", "7", "8"] }));
    await waitFor(() => {
      expect(seed).toBeEnabled();
    });
    expect(service.writes().filter((call) => call === path)).toHaveLength(1);
  });

  it("adds the account picked from the live directory", async () => {
    const service = await settings("groups");
    service.replies.set("GET /auth/accounts", () => Response.json(DIRECTORY));
    press("Edit members: Shipping desk");
    fireEvent.click(await screen.findByRole("button", { name: /Choose an account to add/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Lea P" }));
    press("Save members");
    await waitFor(() => {
      expect(service.writes()).toContain("POST /signal/api/groups/2/members");
    });
    expect(JSON.parse(String(service.bodies[0])) as unknown).toEqual({ name: "Lea P" });
  });

  it("refuses a manual name that conflicts with the picked account", async () => {
    const service = await settings("groups");
    service.replies.set("GET /auth/accounts", () => Response.json(DIRECTORY));
    press("Edit members: Shipping desk");
    fireEvent.click(await screen.findByRole("button", { name: /Choose an account to add/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Lea P" }));
    fireEvent.change(screen.getByRole("textbox", { name: /^Add a member/ }), {
      target: { value: "Ines Q" },
    });
    press("Save members");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose an account or enter a display name, not both.",
    );
    expect(service.writes()).toEqual(["GET /auth/accounts"]);
  });

  it("clears the signed-in Signal view when the account directory returns 401", async () => {
    const service = await settings("groups");
    service.replies.set("GET /auth/accounts", refusal(401, "sign in first"));
    press("Edit members: Shipping desk");
    expect(await screen.findByRole("alert")).toHaveTextContent("Your sign-in has ended.");
    expect(screen.queryByRole("navigation", { name: "Signal" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(service.writes()).toEqual(["GET /auth/accounts"]);
  });

  it("refreshes Signal permissions when the account directory returns 403", async () => {
    const service = await settings("groups");
    service.snapshot = currentWith((snapshot) => {
      Object.assign(snapshot.viewer, {
        role: "reader",
        roleLabel: "Reader",
        profileType: "reader",
      });
    });
    service.replies.set("GET /auth/accounts", refusal(403, "account directory unavailable"));
    const reads = service.reads();
    press("Edit members: Shipping desk");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(screen.queryByRole("button", { name: "Edit members: Shipping desk" })).toBeNull();
    });
    expect(service.reads()).toBeGreaterThan(reads);
  });
});

describe("the sample's groups, with no service", () => {
  it("draw no Topics, Rename or Delete, whatever the groups carry", () => {
    const slice = withMain((scene) => {
      for (const group of scene.snapshot.settings.groups) {
        (group as unknown as Record<string, Json>)["topics"] = ["shipping"];
      }
    });
    show("/signal/main/settings/groups", slice);
    expect(page().getAllByRole("button", { name: /^Edit members: / })).toHaveLength(3);
    expect(page().queryByRole("button", { name: /^(Topics|Rename|Delete): / })).toBeNull();
    expect(page().queryByText("Posts from")).toBeNull();
  });
});

describe("Rename", () => {
  it("opens on the group's name and sends nothing for an empty one", async () => {
    const service = await settings("groups");
    press("Rename: Shipping desk");
    const dialog = within(screen.getByRole("dialog", { name: "Rename Shipping desk" }));
    const name = dialog.getByRole("textbox", { name: /^Name/ });
    expect(name).toHaveValue("Shipping desk");
    fireEvent.change(name, { target: { value: "  " } });
    fireEvent.click(dialog.getByRole("button", { name: "Rename group" }));
    expect(name).toHaveAccessibleDescription("Error: Enter the group's name.");
    expect(service.writes()).toEqual([]);
  });

  it("refused, shows the service's sentence in the form and keeps what was typed", async () => {
    const service = await settings("groups");
    service.replies.set(
      "POST /signal/api/groups/2/rename",
      refusal(409, "a group named 'Leveraged credit' already exists"),
    );
    press("Rename: Shipping desk");
    const dialog = within(screen.getByRole("dialog", { name: "Rename Shipping desk" }));
    fireEvent.change(dialog.getByRole("textbox", { name: /^Name/ }), {
      target: { value: "Leveraged credit" },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Rename group" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent(
      "a group named 'Leveraged credit' already exists",
    );
    expect(dialog.getByRole("textbox", { name: /^Name/ })).toHaveValue("Leveraged credit");
  });
});

describe("Delete", () => {
  const question = () => screen.getByRole("dialog", { name: "Delete Shipping desk?" });

  it("asks first, naming the group; Cancel sends nothing", async () => {
    const service = await settings("groups");
    press("Delete: Shipping desk");
    expect(question()).toHaveTextContent(
      "The group is deleted for everyone. This cannot be undone.",
    );
    expect(
      within(question())
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual(["Cancel", "Delete group"]);
    fireEvent.click(within(question()).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(service.writes()).toEqual([]);
  });

  it("refused while the group holds threads, shows the service's sentence as given", async () => {
    const service = await settings("groups");
    service.replies.set(
      "DELETE /signal/api/groups/1",
      refusal(409, "a group that holds threads cannot be deleted"),
    );
    press("Delete: Leveraged credit");
    const dialog = within(screen.getByRole("dialog", { name: "Delete Leveraged credit?" }));
    fireEvent.click(dialog.getByRole("button", { name: "Delete group" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent(
      "Error: a group that holds threads cannot be deleted",
    );
    expect(
      content().getByRole("button", { name: "Delete: Leveraged credit", hidden: true }),
    ).toBeTruthy();
  });

  it("accepted, takes the row away and gives focus to New group", async () => {
    const service = await settings("groups");
    service.snapshot = currentWith((snapshot) => {
      const without = <T extends { id: string }>(list: T[]) => list.filter((one) => one.id !== "2");
      snapshot.groups = without(snapshot.groups);
      snapshot.channels.groups = without(snapshot.channels.groups);
      snapshot.settings.groups = without(snapshot.settings.groups);
    });
    // A reader's press leaves focus on the button pressed.
    screen.getByRole("button", { name: "Delete: Shipping desk" }).focus();
    press("Delete: Shipping desk");
    fireEvent.click(within(question()).getByRole("button", { name: "Delete group" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(service.writes()).toEqual(["DELETE /signal/api/groups/2"]);
    expect(content().queryByRole("button", { name: "Delete: Shipping desk" })).toBeNull();
    await settled();
    expect(content().getByRole("button", { name: "New group" })).toHaveFocus();
  });

  it("leaves its page saying the group is gone, once the service no longer lists it", async () => {
    const service = serve(currentWith());
    showLive("#/signal/main/group/2");
    await screen.findByRole("heading", { level: 1, name: "Shipping desk" });
    service.snapshot = currentWith((snapshot) => {
      const without = <T extends { id: string }>(list: T[]) => list.filter((one) => one.id !== "2");
      snapshot.groups = without(snapshot.groups);
      snapshot.channels.groups = without(snapshot.channels.groups);
      snapshot.settings.groups = without(snapshot.settings.groups);
    });
    await lookAgain();
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "This group does not exist or is not open to you.",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to For you" })).toBeInTheDocument();
  });
});

describe("Admin group moderation", () => {
  const question = () =>
    screen.getByRole("dialog", { name: "Remove Leveraged credit and its threads?" });

  it("asks about the full cascade and Cancel sends nothing", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(snapshot.viewer, { profileType: "admin" });
    });
    press("Remove group and threads: Leveraged credit");
    expect(question()).toHaveTextContent(
      "This removes the group and all of its threads, comments, reactions and read marks. This cannot be undone.",
    );
    fireEvent.click(within(question()).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(service.writes()).toEqual([]);
  });

  it("sends the confirmed full-cascade action and refreshes after a refusal", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(snapshot.viewer, { profileType: "admin" });
    });
    service.replies.set(
      "POST /signal/api/admin/groups/1/remove",
      refusal(409, "the group could not be removed"),
    );
    const reads = service.reads();
    press("Remove group and threads: Leveraged credit");
    fireEvent.click(within(question()).getByRole("button", { name: "Remove group and threads" }));
    expect(await within(question()).findByRole("alert")).toHaveTextContent(
      "Error: the group could not be removed",
    );
    await waitFor(() => {
      expect(service.reads()).toBe(reads + 1);
    });
    expect(service.writes()).toEqual(["POST /signal/api/admin/groups/1/remove"]);
    expect(JSON.parse(service.bodies[0] as string) as unknown).toEqual({ with_threads: true });
  });

  it("closes the moderation question after refresh shows the actor is no longer Admin", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(snapshot.viewer, { profileType: "admin" });
    });
    const reads = service.reads();
    service.snapshot = currentWith((snapshot) => {
      Object.assign(snapshot.viewer, { profileType: "analyst" });
    });
    service.replies.set(
      "POST /signal/api/admin/groups/1/remove",
      refusal(403, "only an Admin can do this"),
    );
    press("Remove group and threads: Leveraged credit");
    fireEvent.click(within(question()).getByRole("button", { name: "Remove group and threads" }));
    await waitFor(() => {
      expect(service.reads()).toBe(reads + 1);
      expect(
        screen.queryByRole("dialog", { name: "Remove Leveraged credit and its threads?" }),
      ).toBeNull();
    });
    expect(
      screen.queryByRole("button", { name: "Remove group and threads: Leveraged credit" }),
    ).toBeNull();
    expect(service.writes()).toEqual(["POST /signal/api/admin/groups/1/remove"]);
  });

  it("does not offer moderation to an Analyst or a sample", async () => {
    await settings("groups", (snapshot) => {
      Object.assign(snapshot.viewer, { profileType: "analyst" });
    });
    expect(screen.queryByRole("button", { name: /^Remove group and threads: / })).toBeNull();
    cleanup();
    const slice = withMain(() => undefined);
    show("/signal/main/settings/groups", slice);
    expect(screen.queryByRole("button", { name: /^Remove group and threads: / })).toBeNull();
  });
});

describe("Topics", () => {
  const dialog = () => within(screen.getByRole("dialog", { name: "Topics for Leveraged credit" }));
  /** Each topic's switch, found by its name, with whether it is on; there are no other switches. */
  const states = () => {
    expect(dialog().getAllByRole("switch")).toHaveLength(3);
    return ["Packaging", "Telecoms", "Shipping"].map((name) => [
      name,
      dialog().getByRole<HTMLInputElement>("switch", { name }).checked,
    ]);
  };

  it("lists every topic by name, the group's own switched on, with the sentence under them", async () => {
    await settings("groups", (snapshot) => {
      groupOf(snapshot, "1").topics = ["2"];
    });
    press("Topics: Leveraged credit");
    expect(dialog().getByRole("group", { name: "Topics" })).toBeInTheDocument();
    expect(states()).toEqual([
      ["Packaging", false],
      ["Telecoms", true],
      ["Shipping", false],
    ]);
    expect(dialog().getByText(HINT)).toBeInTheDocument();
    expect(
      dialog()
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual(["Cancel", "Save"]);
  });

  it("sends an empty set when every topic is switched off", async () => {
    const service = await settings("groups", (snapshot) => {
      groupOf(snapshot, "1").topics = ["2"];
    });
    press("Topics: Leveraged credit");
    flip("Telecoms");
    fireEvent.click(dialog().getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(service.writes()).toEqual(["POST /signal/api/groups/1/topics"]);
    });
    expect(service.bodies.map((body) => JSON.parse(body as string) as unknown)).toEqual([
      { topics: [] },
    ]);
  });

  it("refused, shows the service's sentence in the form and keeps the switches as set", async () => {
    const service = await settings("groups");
    service.replies.set(
      "POST /signal/api/groups/1/topics",
      refusal(409, "a group follows at most 20 topics"),
    );
    press("Topics: Leveraged credit");
    flip("Packaging");
    flip("Shipping");
    fireEvent.click(dialog().getByRole("button", { name: "Save" }));
    expect(await dialog().findByRole("alert")).toHaveTextContent(
      "Error: a group follows at most 20 topics",
    );
    expect(states()).toEqual([
      ["Packaging", true],
      ["Telecoms", false],
      ["Shipping", true],
    ]);
  });

  it("says there are no topics yet, with the way to Settings, Topics, and nothing to save", () => {
    const group = currentWith().scenes[0].snapshot.settings.groups[0];
    if (group === undefined) throw new Error("the sample has a first group");
    const actions: SignalActions = {
      write: vi.fn(() => Promise.resolve({ refusal: null, reply: {} })),
      reveal: () => undefined,
      refresh: () => undefined,
    };
    render(
      <SignalActionsContext value={actions}>
        <GroupsSection
          writer
          groups={[{ ...group, topics: [], rules: null }]}
          topics={[]}
          topicsHref="#/signal/main/settings/topics"
          visibility={(one) => one.visibility}
          onVisibility={() => undefined}
        />
      </SignalActionsContext>,
    );
    press(`Topics: ${group.name}`);
    const empty = within(screen.getByRole("dialog", { name: `Topics for ${group.name}` }));
    expect(empty.getByText(/^No topics yet\. A topic is made in Settings, Topics\./)).toBeTruthy();
    expect(empty.getByRole("link", { name: "Open Topics" })).toHaveAttribute(
      "href",
      "#/signal/main/settings/topics",
    );
    expect(empty.queryByRole("switch")).toBeNull();
    expect(empty.getAllByRole("button").map((button) => button.textContent)).toEqual(["Cancel"]);
    expect(actions.write).not.toHaveBeenCalled();
  });
});

describe("Thread rules on a service", () => {
  const RULES = [
    "Comments can be edited for 15 minutes",
    "Authors can remove their own comments",
    "Archive a thread after 90 days without a comment",
  ];
  const block = (name: string) => within(content().getByRole("group", { name }));

  it("draws one block per group under the group's name, with that group's three switches", async () => {
    await settings("thread-rules");
    expect(
      content()
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Committee prep", "Leveraged credit", "Shipping desk"]);
    for (const name of ["Committee prep", "Leveraged credit", "Shipping desk"]) {
      expect(block(name).getAllByRole("switch")).toHaveLength(3);
      const on = RULES.map(
        (rule) => block(name).getByRole<HTMLInputElement>("switch", { name: rule }).checked,
      );
      expect(on).toEqual([true, true, false]);
    }
    expect(
      block("Leveraged credit").getByText('An edited comment is marked "edited".'),
    ).toBeTruthy();
    // The sentence of the one list for every group is not said here.
    expect(screen.queryByText("These apply to every group.")).toBeNull();
    expect(content().getByRole("heading", { level: 2, name: "Thread rules" })).toBeInTheDocument();
  });

  it("draws a group's own state, not another's", async () => {
    await settings("thread-rules", (snapshot) => {
      const rules = groupOf(snapshot, "2").rules as SignalSettingsRule[];
      for (const rule of rules) rule.on = rule.id === "archive-quiet";
    });
    const checked = (name: string) =>
      block(name)
        .getAllByRole("switch")
        .map((one) => (one as HTMLInputElement).checked);
    expect(checked("Shipping desk")).toEqual([false, false, true]);
    expect(checked("Leveraged credit")).toEqual([true, true, false]);
  });

  it("puts a switch back when the service refuses it, and says the sentence above the page", async () => {
    const service = await settings("thread-rules");
    service.replies.set("POST /signal/api/groups/2/rules", refusal(403, "writers only"));
    const quiet = () => block("Shipping desk").getByRole("switch", { name: RULES[2] });
    fireEvent.click(quiet());
    expect(quiet()).toBeChecked();
    expect(await screen.findByRole("alert")).toHaveTextContent("Error: writers only");
    await waitFor(() => {
      expect(quiet()).not.toBeChecked();
    });
    expect(service.writes()).toEqual(["POST /signal/api/groups/2/rules"]);
    // The same rule of another group was not touched.
    expect(block("Leveraged credit").getByRole("switch", { name: RULES[2] })).not.toBeChecked();
  });

  it("says there are no rules yet where no group carries any", async () => {
    await settings("thread-rules", (snapshot) => {
      for (const group of snapshot.settings.groups) Reflect.deleteProperty(group, "rules");
    });
    expect(content().getByText("No thread rules yet.")).toBeInTheDocument();
    expect(content().queryByRole("switch")).toBeNull();
    expect(content().queryByText("These apply to every group.")).toBeNull();
  });
});

describe("Thread rules in the sample", () => {
  it("stay one list for every group, with its sentence, and change in memory", () => {
    show("/signal/main/settings/thread-rules");
    expect(page().getByText("These apply to every group.")).toBeInTheDocument();
    expect(page().queryByRole("heading", { level: 3 })).toBeNull();
    expect(page().getAllByRole("switch")).toHaveLength(4);
  });

  it("are drawn by group where the sample's groups carry their own, and change in memory", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const slice = withMain((scene) => {
      const [first, second] = scene.snapshot.settings.groups;
      const rule = { id: "archive-quiet", label: "Archive a quiet thread", hint: null, on: false };
      (first as unknown as Record<string, Json>)["rules"] = [rule];
      (second as unknown as Record<string, Json>)["rules"] = [{ ...rule, on: true }];
    });
    show("/signal/main/settings/thread-rules", slice);
    const block = (name: string) => within(page().getByRole("group", { name }));
    const own = block("Leveraged credit").getByRole("switch", { name: "Archive a quiet thread" });
    expect(own).not.toBeChecked();
    expect(block("Shipping desk").getByRole("switch")).toBeChecked();
    // The third group carries none, so it has no block.
    expect(page().getAllByRole("heading", { level: 3 })).toHaveLength(2);
    fireEvent.click(own);
    expect(own).toBeChecked();
    expect(block("Shipping desk").getByRole("switch")).toBeChecked();
    expect(fetch).not.toHaveBeenCalled();
    expect(page().queryByText("These apply to every group.")).toBeNull();
  });
});

describe("group visibility optimistic updates", () => {
  const selectButton = (group: string) =>
    screen.getByRole("button", { name: new RegExp(`Visibility: ${group}`) });
  const chooseVisibility = (group: string, label: string) => {
    fireEvent.click(selectButton(group));
    fireEvent.click(screen.getByRole("option", { name: label }));
  };

  it("blocks onboarding during a visibility write and preserves auto-join if refused", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(groupOf(snapshot, "1"), {
        onboardingMode: "auto_join",
        description: "Updates",
      });
    });
    let finish!: (response: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    const visibilityPath = "POST /signal/api/groups/1/visibility";
    service.replies.set(visibilityPath, () => pending);
    chooseVisibility("Leveraged credit", "Members only");
    await waitFor(() => {
      expect(service.writes()).toContain(visibilityPath);
    });
    const onboarding = () => screen.getByRole("button", { name: "Onboarding: Leveraged credit" });
    expect(onboarding()).toBeDisabled();
    finish(Response.json({ error: "group visibility could not be saved" }, { status: 409 }));
    await waitFor(() => {
      expect(onboarding()).toBeEnabled();
    });

    press("Onboarding: Leveraged credit");
    const dialog = within(screen.getByRole("dialog", { name: "Onboarding for Leveraged credit" }));
    expect(dialog.getByRole("button", { name: /Sign-up onboarding/ })).toHaveTextContent(
      "Auto-join new accounts",
    );
    fireEvent.change(dialog.getByRole("textbox", { name: /^Description/ }), {
      target: { value: "Desk updates" },
    });
    press("Save onboarding");
    await waitFor(() => {
      expect(service.writes()).toEqual([visibilityPath, "POST /signal/api/groups/1/onboarding"]);
    });
    expect(JSON.parse(String(service.bodies.at(-1))) as unknown).toEqual({
      onboarding_mode: "auto_join",
      description: "Desk updates",
    });
  });

  it("blocks saving an open onboarding dialog while a visibility write is pending", async () => {
    const group = groupOf(currentWith().scenes[0].snapshot, "1");
    group.onboardingMode = "auto_join";
    const actions: SignalActions = {
      write: vi.fn(() => Promise.resolve({ refusal: null, reply: {} })),
      reveal: () => undefined,
      refresh: () => undefined,
    };
    const section = (pending: boolean) => (
      <SignalActionsContext value={actions}>
        <GroupsSection
          writer
          groups={[group]}
          topics={[]}
          topicsHref="#/signal/main/settings/topics"
          visibility={(one) => (pending ? "Members only" : one.visibility)}
          visibilityPending={() => pending}
          onVisibility={() => undefined}
        />
      </SignalActionsContext>
    );
    const { rerender } = render(section(false));
    press("Onboarding: Leveraged credit");
    rerender(section(true));
    const dialog = within(screen.getByRole("dialog", { name: "Onboarding for Leveraged credit" }));
    press("Save onboarding");
    expect(await dialog.findByRole("alert")).toHaveTextContent(
      "Wait for the visibility change to finish, then save onboarding.",
    );
    expect(actions.write).not.toHaveBeenCalled();
  });

  it("uses refreshed Members only visibility when saving an open onboarding dialog", async () => {
    const service = await settings("groups", (snapshot) => {
      Object.assign(groupOf(snapshot, "1"), {
        onboardingMode: "auto_join",
        description: "Updates",
      });
    });
    expect(content().getByText("Auto-join")).toBeVisible();
    press("Onboarding: Leveraged credit");
    const reads = service.reads();
    service.snapshot = currentWith((snapshot) => {
      Object.assign(groupOf(snapshot, "1"), {
        visibility: "Members only",
        onboardingMode: "none",
        description: "Updates",
      });
    });
    await lookAgain();
    await waitFor(() => {
      expect(service.reads()).toBeGreaterThan(reads);
      expect(content().queryByText("Auto-join")).toBeNull();
    });
    press("Save onboarding");
    await waitFor(() => {
      expect(service.writes()).toContain("POST /signal/api/groups/1/onboarding");
    });
    expect(JSON.parse(String(service.bodies.at(-1))) as unknown).toEqual({
      onboarding_mode: "none",
      description: "Updates",
    });
  });

  it("keeps optimistic selections for two different groups visible simultaneously", async () => {
    const service = serve(currentWith());
    service.replies.set("POST /signal/api/groups/1/visibility", never);
    service.replies.set("POST /signal/api/groups/2/visibility", never);
    showLive("#/signal/main/settings/groups");
    await screen.findByRole("heading", { level: 1, name: "Settings" });

    chooseVisibility("Leveraged credit", "Members only");
    chooseVisibility("Shipping desk", "Visible to everyone");

    expect(selectButton("Leveraged credit")).toHaveTextContent("Members only");
    expect(selectButton("Shipping desk")).toHaveTextContent("Visible to everyone");
  });

  it("keeps the latest selection visible when an earlier toggle settles first", async () => {
    const service = serve(currentWith());
    let resolveFirst!: (response: Response) => void;
    let resolveSecond!: (response: Response) => void;
    let callCount = 0;
    service.replies.set("POST /signal/api/groups/3/visibility", () => {
      callCount += 1;
      return new Promise<Response>((resolve) => {
        if (callCount === 1) resolveFirst = resolve;
        else resolveSecond = resolve;
      });
    });
    showLive("#/signal/main/settings/groups");
    await screen.findByRole("heading", { level: 1, name: "Settings" });

    chooseVisibility("Committee prep", "Visible to everyone");
    chooseVisibility("Committee prep", "Members only");
    expect(selectButton("Committee prep")).toHaveTextContent("Members only");

    await waitFor(() => {
      expect(resolveFirst).toBeTypeOf("function");
    });
    service.snapshot = currentWith((snapshot) => {
      groupOf(snapshot, "3").visibility = "Visible to everyone";
    });
    await act(async () => {
      resolveFirst(Response.json({ visibility: "everyone" }));
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(selectButton("Committee prep")).toHaveTextContent("Members only");

    await waitFor(() => {
      expect(resolveSecond).toBeTypeOf("function");
    });
    service.snapshot = currentWith((snapshot) => {
      groupOf(snapshot, "3").visibility = "Members only";
    });
    await act(async () => {
      resolveSecond(Response.json({ visibility: "invited" }));
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(selectButton("Committee prep")).toHaveTextContent("Members only");
  });
});
