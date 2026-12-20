// Audit S14.3: topic keywords and digest name are required (E-SG-09, E-SG-10), and the automatic
// read marks do not take a shown refusal away (S14.1 review L1). Expected words are the SPEC's.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { currentWith, lookAgain, refusal, serve, showLive, type Snapshot } from "./test-helpers";

const DIGESTS = "#/signal/main/settings/digests";
const HINT = "Add each keyword with Enter or Add. A topic needs at least one.";
const TOPICS = "#/signal/main/settings/topics";

async function newTopic() {
  const service = serve(currentWith());
  showLive(TOPICS);
  fireEvent.click(await screen.findByRole("button", { name: "New topic" }));
  const dialog = within(await screen.findByRole("dialog", { name: "New topic" }));
  const fill = (label: RegExp, value: string) => {
    fireEvent.change(dialog.getByRole("textbox", { name: label }), { target: { value } });
  };
  return { service, dialog, fill };
}

describe("E-SG-09: a topic needs at least one keyword", () => {
  it.each([
    ["none", ""],
    ["whitespace only", "   "],
    ["a comma alone", " , "],
  ])("with %s, saving shows the sentence and sends nothing", async (_case, keywords) => {
    const { service, dialog, fill } = await newTopic();
    expect(dialog.getByText(HINT)).toBeVisible();
    fill(/^Name/, "Empty kw");
    fill(/^Keywords/, keywords);
    fireEvent.click(dialog.getByRole("button", { name: "Add topic" }));
    expect(await dialog.findByText("Enter at least one keyword.")).toBeVisible();
    expect(service.writes()).toEqual([]);
  });
});

describe("E-SG-10: the digest section and its name", () => {
  it("the heading stays Digests while the name is edited; the lists and hint read as the SPEC", async () => {
    serve(currentWith());
    showLive(DIGESTS);
    const section = within(await screen.findByRole("region", { name: "Digests" }));
    const name = section.getByRole("textbox", { name: /^Name/ });
    fireEvent.change(name, { target: { value: "Weekly" } });
    expect(screen.getByRole("region", { name: "Digests" })).toBeVisible();
    expect(
      section.getByText("All stories, a group's topics, a single topic, or an issuer."),
    ).toBeVisible();
  });

  it("the list is headed Your digests", async () => {
    serve(
      currentWith((s: Snapshot) => {
        expect(s.digests.length).toBeGreaterThan(0);
      }),
    );
    showLive(DIGESTS);
    expect(await screen.findByRole("list", { name: "Your digests" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Your digests" })).toBeVisible();
  });

  it("saving with an empty name shows the sentence on the field and sends nothing", async () => {
    const service = serve(currentWith());
    showLive(DIGESTS);
    const save = await screen.findByRole("button", { name: "Save digest" });
    const name = screen.getByRole("textbox", { name: /^Name/ });
    fireEvent.change(name, { target: { value: "  " } });
    fireEvent.click(save);
    expect(await screen.findByText("Enter the digest's name.")).toBeVisible();
    expect(service.writes()).toEqual([]);
    fireEvent.change(name, { target: { value: "Weekly" } });
    expect(screen.queryByText("Enter the digest's name.")).toBeNull();
  });
});

describe("S14.1 L1: an automatic read does not clear a shown refusal", () => {
  it("a new digest issue's read mark leaves the refusal in view", async () => {
    const issue3 = "POST /signal/api/digests/1/issues/3/read";
    const active = (snapshot: Snapshot) => {
      snapshot.settings.ai = { ...snapshot.settings.ai, state: "on", notice: null };
      snapshot.digests.forEach((digest) => Object.assign(digest, { paused: null }));
      snapshot.channels.digests.forEach((one) =>
        Object.assign(one, { paused: false, unread: one.id === "1" }),
      );
    };
    const later = (snapshot: Snapshot) => {
      active(snapshot);
      const digest = snapshot.digests.find((one) => one.id === "1");
      const previous = digest?.issues[0];
      const card = snapshot.feed.digests.find((one) => one.id === "d2");
      if (digest === undefined || previous === undefined || card === undefined)
        throw new Error("sample");
      card.unread = false;
      digest.issues.unshift({
        ...previous,
        id: "3",
        title: "Daily shipping: 25 November",
        date: "Wed 25 Nov 2026",
      });
      snapshot.feed.digests.unshift({
        ...card,
        id: "d3",
        issueId: "3",
        title: "Daily shipping: 25 November",
        date: "Wed 25 Nov",
        unread: true,
      });
    };
    const service = serve(currentWith(active));
    service.replies.set("POST /signal/api/topics/2/follow", refusal(409, "topic is closed"));
    showLive("#/signal/main/digest/1");
    await screen.findByRole("heading", { name: "Daily shipping: 24 November", level: 1 });
    await waitFor(() => {
      expect(service.writes()).toEqual(["POST /signal/api/digests/1/issues/2/read"]);
    });
    fireEvent.click(screen.getByRole("button", { name: /^(Follow|Unfollow) Telecoms$/ }));
    expect(await screen.findByText("topic is closed")).toBeInTheDocument();
    service.snapshot = currentWith(later);
    await lookAgain();
    await screen.findByRole("heading", { name: "Daily shipping: 25 November", level: 1 });
    await waitFor(() => {
      expect(service.writes()).toContain(issue3);
    });
    expect(screen.getByText("topic is closed")).toBeInTheDocument();
  });
});

describe("E-SG-10: the name sentence goes with the blank name", () => {
  it("Edit on a named digest fills the name and takes the sentence away", async () => {
    serve(
      currentWith((s: Snapshot) => {
        expect(s.digests.length).toBeGreaterThan(0);
      }),
    );
    showLive(DIGESTS);
    const save = await screen.findByRole("button", { name: "Save digest" });
    fireEvent.change(screen.getByRole("textbox", { name: /^Name/ }), { target: { value: "" } });
    fireEvent.click(save);
    expect(await screen.findByText("Enter the digest's name.")).toBeVisible();
    fireEvent.click(screen.getAllByRole("button", { name: /^Edit: / }).slice(0, 1)[0] ?? save);
    expect(screen.getByRole("textbox", { name: /^Name/ })).not.toHaveValue("");
    expect(screen.queryByText("Enter the digest's name.")).toBeNull();
  });
});

describe("S14 M1: a refused form focuses the first empty field", () => {
  it("a refused Add topic focuses Keywords and shows the hint beside the error", async () => {
    const { dialog, fill } = await newTopic();
    fill(/^Name/, "Focus kw");
    fireEvent.click(dialog.getByRole("button", { name: "Add topic" }));
    const keywords = await dialog.findByRole("textbox", { name: /^Keywords/ });
    await waitFor(() => {
      expect(document.activeElement).toBe(keywords);
    });
    expect(dialog.getByText(/Enter at least one keyword\./)).toBeVisible();
    expect(dialog.getByText(new RegExp(HINT))).toBeVisible();
  });

  it("a refused Save digest focuses Name", async () => {
    serve(currentWith());
    showLive(DIGESTS);
    const save = await screen.findByRole("button", { name: "Save digest" });
    const name = screen.getByRole("textbox", { name: /^Name/ });
    fireEvent.change(name, { target: { value: "" } });
    fireEvent.click(save);
    await screen.findByText("Enter the digest's name.");
    expect(document.activeElement).toBe(name);
  });
});
