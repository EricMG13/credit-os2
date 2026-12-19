// Controller-owned answer key for IQ slice 0, Task 6 (plan 2026-12-14-iq-slice-0.md, spec
// 2026-12-14-iq.md section 7). Implementers MUST NOT edit this file.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as IqApi from "../../iq/api";
import type { InputsReply, PublishedInput } from "../../iq/api";
import { AnalystViewRow } from "./AnalystViewRow";

const iq = vi.hoisted((): { enabled: boolean | undefined } => ({ enabled: true }));
vi.mock("../../iq/api", async (original) => ({
  ...(await original<typeof IqApi>()),
  useIqInputs: () => iq.enabled,
}));

type Seen = { url: string; method: string; body: Record<string, unknown> | null };
type Reply = { status?: number; json: unknown };
type Writes = (seen: Seen) => Reply;

const authorA = { name: "Analyst A", initials: "AA" };
const authorB = { name: "Analyst B", initials: "AB" };
const committedAt = "2026-12-17T09:00:00Z";
const reviewedLine = "Analyst A reviewed this run on 17 December 2026";
const stale = "This changed elsewhere and has been reloaded";

function note(over: Partial<PublishedInput> = {}): PublishedInput {
  return {
    id: 7,
    rev: 2,
    author: authorB,
    committedAt,
    mine: false,
    runAsOf: "2025-06-30",
    runAvailable: true,
    onThisRun: false,
    text: "Spoke to management",
    figuresUnchecked: false,
    ...over,
  };
}

function inputs(over: Partial<InputsReply> = {}): InputsReply {
  return {
    run: { folder: "P2", asOf: "2025-09-30", latest: true },
    canWrite: true,
    canNote: true,
    notes: [],
    withdrawn: [],
    reviewed: [],
    ...over,
  };
}

let seen: Seen[] = [];
let profile = "analyst";

function serve(reads: () => Reply, writes: Writes = () => ({ json: {} })) {
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body =
      typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : null;
    seen.push({ url, method, body });
    let reply: Reply;
    if (url === "/auth/me") {
      reply = { json: { account: { id: 1, display_name: "Z", profile_type: profile } } };
    } else if (method === "GET") reply = reads();
    else reply = writes({ url, method, body });
    return Promise.resolve(Response.json(reply.json, { status: reply.status ?? 200 }));
  });
  vi.stubGlobal("fetch", fetch);
}

const reads = () => seen.filter((one) => one.url.startsWith("/connected/iq/inputs?")).length;
const writesSeen = () => seen.filter((one) => one.method === "POST");

function show(folder = "P2") {
  render(
    <div>
      <p>The rest of the Overview</p>
      <AnalystViewRow folder={folder} />
    </div>,
  );
}

beforeEach(() => {
  seen = [];
  profile = "analyst";
  iq.enabled = true;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("empty and read-only states", () => {
  it("S0-1: an analyst sees the empty words, Reviewed and Add note", async () => {
    serve(() => ({ json: inputs() }));
    show();
    expect(await screen.findByText("No analyst has commented yet")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Analyst view" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reviewed" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add note" })).toBeInTheDocument();
    expect(seen[0]?.url).toBe("/connected/iq/inputs?run=P2");
  });

  it("S0-1: a reader sees the words and no button", async () => {
    serve(() => ({ json: inputs({ canWrite: false, canNote: false }) }));
    show();
    expect(await screen.findByText("No analyst has commented yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reviewed" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add note" })).not.toBeInTheDocument();
  });

  it("is not drawn, and asks for nothing, when analyst inputs are off", async () => {
    iq.enabled = false;
    serve(() => ({ json: inputs() }));
    show();
    await Promise.resolve();
    expect(screen.queryByRole("region", { name: "Analyst view" })).not.toBeInTheDocument();
    expect(screen.getByText("The rest of the Overview")).toBeInTheDocument();
    expect(reads()).toBe(0);
  });
});

describe("what is listed", () => {
  it("S0-2: the reviewer is listed with name and date", async () => {
    serve(() => ({
      json: inputs({
        reviewed: [{ id: 3, rev: 1, author: authorA, committedAt, mine: false }],
      }),
    }));
    show();
    expect(await screen.findByText(reviewedLine)).toBeVisible();
    expect(screen.queryByText("No analyst has commented yet")).not.toBeInTheDocument();
  });

  it("S0-4: a note shows name, date and the date of the run it was written on", async () => {
    serve(() => ({ json: inputs({ notes: [note()] }) }));
    show();
    expect(await screen.findByText("Spoke to management")).toBeVisible();
    const item = screen.getByText("Spoke to management").closest("li");
    expect(item).not.toBeNull();
    const row = within(item as HTMLElement);
    expect(row.getByText("Analyst B")).toBeVisible();
    expect(row.getByText("17 December 2026")).toBeVisible();
    expect(row.getByText("written on the run of 30 June 2025")).toBeVisible();
    expect(row.queryByText("figures not checked")).not.toBeInTheDocument();
  });

  it("lists notes newest first", async () => {
    serve(() => ({
      json: inputs({
        notes: [
          note({ id: 9, text: "Newer note", committedAt: "2026-12-18T09:00:00Z" }),
          note({ id: 8, text: "Older note" }),
        ],
      }),
    }));
    show();
    const items = await screen.findAllByRole("listitem");
    expect(items.map((one) => one.textContent)).toEqual([
      expect.stringContaining("Newer note"),
      expect.stringContaining("Older note"),
    ]);
  });

  it("S0-5: a note with figures says figures not checked", async () => {
    serve(() => ({
      json: inputs({ notes: [note({ text: "Leverage is 6.2x", figuresUnchecked: true })] }),
    }));
    show();
    expect(await screen.findByText("Leverage is 6.2x")).toBeVisible();
    expect(screen.getByText("figures not checked")).toBeVisible();
  });

  it("S0-8: on Q1 the reviewer is listed and no Add note is offered", async () => {
    serve(() => ({
      json: inputs({
        run: { folder: "Q1", asOf: "2025-09-30", latest: true },
        canNote: false,
        reviewed: [{ id: "r1", rev: 1, author: authorA, committedAt, mine: false }],
      }),
    }));
    show("Q1");
    expect(await screen.findByText(reviewedLine)).toBeVisible();
    expect(screen.getByRole("button", { name: "Reviewed" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add note" })).not.toBeInTheDocument();
  });

  it("S0-9: a withdrawn input shows author, date and reason, and no text", async () => {
    serve(() => ({
      json: inputs({
        withdrawn: [
          {
            id: 7,
            author: authorB,
            committedAt,
            withdrawnBy: authorB,
            withdrawnAt: "2026-12-18T10:00:00Z",
            reason: "wrong issuer",
          },
        ],
      }),
    }));
    show();
    expect(await screen.findByText("wrong issuer")).toBeVisible();
    expect(screen.getByText(/Analyst B/)).toBeVisible();
    expect(screen.getByText(/17 December 2026/)).toBeVisible();
    expect(screen.queryByText("Spoke to management")).not.toBeInTheDocument();
  });

  it("S0-11: a note by an account that is now disabled still names its author", async () => {
    serve(() => ({ json: inputs({ notes: [note({ author: authorB })] }) }));
    show();
    expect(await screen.findByText("Analyst B")).toBeVisible();
    expect(screen.getByText("17 December 2026")).toBeVisible();
  });

  it("S0-12: a note whose run is gone says so and keeps the stored date", async () => {
    serve(() => ({ json: inputs({ notes: [note({ runAvailable: false })] }) }));
    show();
    expect(await screen.findByText("run no longer available (30 June 2025)")).toBeVisible();
    expect(screen.queryByText(/written on the run of/)).not.toBeInTheDocument();
  });

  it("draws a note's text as a text node, never as HTML", async () => {
    serve(() => ({ json: inputs({ notes: [note({ text: "<b>x</b>" })] }) }));
    show();
    const text = await screen.findByText("<b>x</b>");
    expect(text.textContent).toHaveLength(8);
    expect(text.querySelector("b")).toBeNull();
  });
});

describe("the failed state", () => {
  it("says so with Retry, logs it, and leaves the rest of the Overview alone", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    let failing = true;
    serve(() => (failing ? { status: 500, json: { error: "store failed" } } : { json: inputs() }));
    show();
    expect(await screen.findByText("Analyst views could not be loaded")).toBeVisible();
    expect(screen.getByText("The rest of the Overview")).toBeVisible();
    expect(logged).toHaveBeenCalled();
    failing = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No analyst has commented yet")).toBeVisible();
  });
});

describe("Reviewed", () => {
  it("sends the run, then reloads", async () => {
    let list = inputs();
    serve(
      () => ({ json: list }),
      () => {
        list = inputs({ reviewed: [{ id: 3, rev: 1, author: authorA, committedAt, mine: true }] });
        return { status: 201, json: list.reviewed[0] };
      },
    );
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Reviewed" }));
    expect(await screen.findByText(reviewedLine)).toBeVisible();
    expect(writesSeen()).toEqual([
      { url: "/connected/iq/inputs", method: "POST", body: { kind: "reviewed", run: "P2" } },
    ]);
    expect(reads()).toBe(2);
  });
});

describe("Add note", () => {
  async function open() {
    fireEvent.click(await screen.findByRole("button", { name: "Add note" }));
    const dialog = await screen.findByRole("dialog");
    return {
      dialog: within(dialog),
      text: within(dialog).getByRole("textbox", { name: /^Note\*?$/ }),
      tick: within(dialog).getByLabelText("This note holds only public information"),
      save: within(dialog).getByRole("button", { name: "Save" }),
    };
  }

  it("keeps Save disabled until the text is 1 to 2,000 characters and ticked", async () => {
    serve(() => ({ json: inputs() }));
    show();
    const form = await open();
    expect(form.save).toBeDisabled();
    fireEvent.change(form.text, { target: { value: "Spoke to management" } });
    expect(form.save).toBeDisabled();
    fireEvent.click(form.tick);
    expect(form.save).toBeEnabled();
    fireEvent.change(form.text, { target: { value: "x".repeat(2000) } });
    expect(form.save).toBeEnabled();
    fireEvent.change(form.text, { target: { value: "x".repeat(2001) } });
    expect(form.save).toBeDisabled();
    fireEvent.change(form.text, { target: { value: "" } });
    expect(form.save).toBeDisabled();
  });

  it("sends the note with the tick, closes, and reloads", async () => {
    let list = inputs();
    serve(
      () => ({ json: list }),
      () => {
        list = inputs({ notes: [note({ id: 11, text: "Leverage is 6.2x", mine: true })] });
        return { status: 201, json: list.notes[0] };
      },
    );
    show();
    const form = await open();
    fireEvent.change(form.text, { target: { value: "Leverage is 6.2x" } });
    fireEvent.click(form.tick);
    fireEvent.click(form.save);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(await screen.findByText("Leverage is 6.2x")).toBeVisible();
    expect(writesSeen()).toEqual([
      {
        url: "/connected/iq/inputs",
        method: "POST",
        body: { kind: "note", run: "P2", text: "Leverage is 6.2x", publicConfirmed: true },
      },
    ]);
  });

  it.each([
    ["library_unavailable", "The library cannot be read right now. Nothing was saved"],
    ["private_case", "A note cannot be added to a private case. Nothing was saved"],
    ["iq_unavailable", "Analyst inputs are switched off on this service. Nothing was saved"],
  ])("S0-23: %s draws its own sentence and keeps the text", async (error, words) => {
    serve(
      () => ({ json: inputs() }),
      () => ({ status: 409, json: { error, message: "server words" } }),
    );
    show();
    const form = await open();
    fireEvent.change(form.text, { target: { value: "Spoke to management" } });
    fireEvent.click(form.tick);
    fireEvent.click(form.save);
    expect(await form.dialog.findByText(new RegExp(words))).toBeVisible();
    expect(screen.queryByText(new RegExp(stale))).not.toBeInTheDocument();
    expect(form.dialog.getByRole("textbox", { name: /^Note\*?$/ })).toHaveValue(
      "Spoke to management",
    );
    expect(reads()).toBe(1);
  });
});

describe("Withdraw", () => {
  async function withdraw(label: string, reason: string) {
    fireEvent.click(await screen.findByRole("button", { name: label }));
    const dialog = within(await screen.findByRole("dialog"));
    if (reason) {
      fireEvent.change(dialog.getByRole("textbox", { name: /^Reason\*?$/ }), {
        target: { value: reason },
      });
    }
    fireEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    return dialog;
  }

  it("is offered to the author, not to another analyst", async () => {
    serve(() => ({
      json: inputs({
        notes: [note({ id: 7, mine: true }), note({ id: 8, text: "Other note", mine: false })],
      }),
    }));
    show();
    expect(await screen.findByRole("button", { name: "Withdraw note by Analyst B" })).toBeVisible();
    expect(screen.getAllByRole("button", { name: /^Withdraw note/ })).toHaveLength(1);
  });

  it("is offered to an Admin on any note", async () => {
    profile = "admin";
    serve(() => ({
      json: inputs({ notes: [note({ id: 8, text: "Other note", mine: false })] }),
    }));
    show();
    expect(await screen.findByRole("button", { name: "Withdraw note by Analyst B" })).toBeVisible();
  });

  it("asks for a reason and sends the revision, then reloads", async () => {
    serve(
      () => ({ json: inputs({ notes: [note({ mine: true })] }) }),
      () => ({
        json: {
          id: 7,
          author: authorB,
          committedAt,
          withdrawnBy: authorB,
          withdrawnAt: committedAt,
          reason: "wrong issuer",
        },
      }),
    );
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw note by Analyst B" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    fireEvent.change(dialog.getByRole("textbox", { name: /^Reason\*?$/ }), {
      target: { value: "wrong issuer" },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => {
      expect(reads()).toBe(2);
    });
    expect(writesSeen()).toEqual([
      {
        url: "/connected/iq/inputs/7/withdraw",
        method: "POST",
        body: { rev: 2, reason: "wrong issuer" },
      },
    ]);
  });

  it("S0-8: withdrawing r1 sends the block's own folder as run", async () => {
    serve(
      () => ({
        json: inputs({
          run: { folder: "Q1", asOf: "2025-09-30", latest: true },
          canNote: false,
          reviewed: [{ id: "r1", rev: 1, author: authorA, committedAt, mine: true }],
        }),
      }),
      () => ({
        json: {
          id: "r1",
          author: authorA,
          committedAt,
          withdrawnBy: authorA,
          withdrawnAt: committedAt,
          reason: null,
        },
      }),
    );
    show("Q1");
    await withdraw("Withdraw review by Analyst A", "");
    await waitFor(() => {
      expect(writesSeen()).toHaveLength(1);
    });
    expect(writesSeen()[0]).toEqual({
      url: "/connected/iq/inputs/r1/withdraw",
      method: "POST",
      body: { rev: 1, run: "Q1" },
    });
  });

  it("S0-9: a revision_conflict reloads, says so, and draws nothing from the reply", async () => {
    serve(
      () => ({ json: inputs({ notes: [note({ mine: true })] }) }),
      () => ({
        status: 409,
        json: {
          error: "revision_conflict",
          message: "Spoke to management, wrong issuer",
          current: { id: 7, rev: 3, state: "withdrawn" },
        },
      }),
    );
    show();
    await withdraw("Withdraw note by Analyst B", "wrong issuer");
    expect(await screen.findByText(stale)).toBeVisible();
    expect(reads()).toBe(2);
    expect(screen.queryByText("Spoke to management, wrong issuer")).not.toBeInTheDocument();
  });
});
