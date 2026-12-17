import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readAccount } from "../pages/connected/account";
import { RequestError } from "../pages/connected/api";
import { assignTopic, getUnmatched, useIqInputs } from "../pages/connected/iq/api";
import type { UnmatchedReply } from "../pages/connected/iq/api";
import { UnmatchedInputs } from "./UnmatchedInputs";

vi.mock("../pages/connected/iq/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../pages/connected/iq/api")>()),
  assignTopic: vi.fn(),
  getUnmatched: vi.fn(),
  useIqInputs: vi.fn(),
}));
vi.mock("../pages/connected/account", () => ({ readAccount: vi.fn() }));

const author = { name: "Analyst A", initials: "AA" };
const note = {
  id: 7,
  rev: 1,
  author,
  committedAt: "2026-12-17T09:00:00Z",
  mine: false,
  runAsOf: null,
  runAvailable: false,
  onThisRun: false,
  text: "Leverage is 6.2x",
  figuresUnchecked: true,
  kind: "note" as const,
  state: "published" as const,
};
const withdrawn = {
  id: 8,
  author: { name: "Analyst B", initials: "AB" },
  committedAt: "2026-12-16T09:00:00Z",
  withdrawnBy: { name: "Admin Z", initials: "AZ" },
  withdrawnAt: "2026-12-17T10:00:00Z",
  reason: "Posted on the wrong issuer",
  kind: "note" as const,
  state: "withdrawn" as const,
};
const listed = {
  topics: [{ id: 3, rev: 4, key: "name:Example P", inputs: [note] }],
  issuers: [
    { run: "P0", key: "id:x1", name: "Example P", topic: { id: 9, rev: 5, inputs: 1 } },
    { run: "N0", key: "id:x2", name: "Example N", topic: null },
  ],
} satisfies UnmatchedReply;
const rowKey = "name:Example P";

const admin = { id: 1, display_name: "Admin Z", profile_type: "admin" as const };
const analyst = { id: 2, display_name: "Analyst A", profile_type: "analyst" as const };

function withIssuers(issuers: UnmatchedReply["issuers"]): UnmatchedReply {
  return { ...listed, issuers };
}

async function open(reply: UnmatchedReply = listed) {
  vi.mocked(getUnmatched).mockResolvedValue(reply);
  render(<UnmatchedInputs />);
  await screen.findByText(rowKey);
}

function pick(key: string) {
  fireEvent.change(screen.getByRole("combobox", { name: `Issuer for ${rowKey}` }), {
    target: { value: key },
  });
}

function why(text: string) {
  fireEvent.change(screen.getByRole("textbox", { name: `Reason for ${rowKey}` }), {
    target: { value: text },
  });
}

const move = () => screen.getByRole("button", { name: `Move ${rowKey}` });

beforeEach(() => {
  vi.mocked(readAccount).mockResolvedValue(admin);
  vi.mocked(useIqInputs).mockReturnValue(true);
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

describe("UnmatchedInputs list", () => {
  it("lists each topic with its key and the author, date and text of its inputs", async () => {
    await open();
    expect(screen.getByText(rowKey)).toBeInTheDocument();
    expect(screen.getByText(/Analyst A/u)).toBeInTheDocument();
    expect(screen.getByText(/2026-12-17/u)).toBeInTheDocument();
    expect(screen.getByText("Leverage is 6.2x")).toBeInTheDocument();
  });

  it("says so when no input waits", async () => {
    vi.mocked(getUnmatched).mockResolvedValue({ topics: [], issuers: listed.issuers });
    render(<UnmatchedInputs />);
    expect(await screen.findByText("No analyst input is waiting to be matched")).toBeVisible();
  });

  it("S0-19 draws a withdrawn input with author, date, state and reason and no text", async () => {
    await open({ ...listed, topics: [{ ...listed.topics[0], inputs: [withdrawn] }] });
    expect(screen.getByText(/Analyst B/u)).toBeInTheDocument();
    expect(screen.getByText(/2026-12-16/u)).toBeInTheDocument();
    expect(screen.getByText(/withdrawn/iu)).toBeInTheDocument();
    expect(screen.getByText(/Posted on the wrong issuer/u)).toBeInTheDocument();
    expect(screen.queryByText("Leverage is 6.2x")).toBeNull();
  });

  it("is not drawn for an analyst", async () => {
    vi.mocked(readAccount).mockResolvedValue(analyst);
    const { container } = render(<UnmatchedInputs />);
    await waitFor(() => expect(readAccount).toHaveBeenCalled());
    await Promise.resolve();
    expect(container).toBeEmptyDOMElement();
    expect(getUnmatched).not.toHaveBeenCalled();
  });
});

describe("UnmatchedInputs picker and Move", () => {
  it("disables Move without a reason and without an issuer", async () => {
    await open();
    expect(move()).toBeDisabled();
    pick("id:x1");
    expect(move()).toBeDisabled();
    why("   ");
    expect(move()).toBeDisabled();
    why("Issuer confirmed");
    expect(move()).toBeEnabled();
    pick("");
    expect(move()).toBeDisabled();
  });

  it("S0-24 sends the source rev, the issuer's key and that topic's id and rev", async () => {
    vi.mocked(assignTopic).mockResolvedValue({ target: 9, rev: 6 });
    await open();
    pick("id:x1");
    why("Issuer confirmed");
    fireEvent.click(move());
    await waitFor(() => expect(assignTopic).toHaveBeenCalledTimes(1));
    expect(assignTopic).toHaveBeenCalledWith(3, {
      run: "P0",
      reason: "Issuer confirmed",
      sourceRev: 4,
      targetKey: "id:x1",
      targetTopicId: 9,
      targetRev: 5,
    });
  });

  it("S0-13 and S0-31 send both topic fields null and still send targetKey", async () => {
    vi.mocked(assignTopic).mockResolvedValue({ target: 11, rev: 1 });
    await open();
    pick("id:x2");
    why("Issuer confirmed");
    fireEvent.click(move());
    await waitFor(() => expect(assignTopic).toHaveBeenCalledTimes(1));
    expect(assignTopic).toHaveBeenCalledWith(3, {
      run: "N0",
      reason: "Issuer confirmed",
      sourceRev: 4,
      targetKey: "id:x2",
      targetTopicId: null,
      targetRev: null,
    });
  });

  it.each([
    [1, "has analyst views (1)"],
    [2, "has analyst views (2)"],
  ])("AU-4 reads %i published inputs as has analyst views", async (inputs, sentence) => {
    await open(withIssuers([{ ...listed.issuers[0], topic: { id: 9, rev: 5, inputs } }]));
    pick("id:x1");
    expect(screen.getByText(sentence)).toBeVisible();
    expect(screen.queryByText("no analyst view yet")).toBeNull();
  });

  it.each([
    ["a null topic", null],
    ["a topic with no published input", { id: 9, rev: 5, inputs: 0 }],
  ])("AU-4 reads %s as no analyst view yet", async (_name, topic) => {
    await open(withIssuers([{ ...listed.issuers[0], topic }]));
    pick("id:x1");
    expect(screen.getByText("no analyst view yet")).toBeVisible();
    expect(screen.queryByText(/has analyst views/u)).toBeNull();
  });
});

describe("UnmatchedInputs after a move", () => {
  it("S0-17 reloads and keeps listing the topics still waiting", async () => {
    const other = { id: 4, rev: 2, key: "name:Example N", inputs: [note] };
    vi.mocked(assignTopic).mockResolvedValue({ target: 9, rev: 6 });
    vi.mocked(getUnmatched)
      .mockResolvedValueOnce({ ...listed, topics: [listed.topics[0], other] })
      .mockResolvedValueOnce({ ...listed, topics: [other] });
    render(<UnmatchedInputs />);
    await screen.findByText(rowKey);
    pick("id:x1");
    why("Issuer confirmed");
    fireEvent.click(move());
    await waitFor(() => expect(screen.queryByText(rowKey)).toBeNull());
    expect(screen.getByText("name:Example N")).toBeVisible();
    expect(getUnmatched).toHaveBeenCalledTimes(2);
  });

  it("reloads on a revision_conflict and says so", async () => {
    vi.mocked(assignTopic).mockResolvedValue({
      error: "revision_conflict",
      message: "stale",
      current: { source: { id: 3, rev: 5 }, target: null },
    });
    await open();
    vi.mocked(getUnmatched).mockResolvedValue(withIssuers([listed.issuers[1]]));
    pick("id:x1");
    why("Issuer confirmed");
    fireEvent.click(move());
    expect(await screen.findByText("This changed elsewhere and has been reloaded")).toBeVisible();
    expect(getUnmatched).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["source_matched", "This topic already belongs to a current issuer. Nothing was moved"],
    ["library_unavailable", "The library cannot be read right now. Nothing was saved"],
  ] as const)("S0-23 draws %s's own sentence and not the stale-write one", async (error, text) => {
    vi.mocked(assignTopic).mockResolvedValue({ error, message: "x" });
    await open();
    pick("id:x1");
    why("Issuer confirmed");
    fireEvent.click(move());
    expect(await screen.findByText(text)).toBeVisible();
    expect(screen.queryByText("This changed elsewhere and has been reloaded")).toBeNull();
    expect(getUnmatched).toHaveBeenCalledTimes(1);
  });
});

describe("UnmatchedInputs with analyst inputs off", () => {
  beforeEach(() => {
    vi.mocked(useIqInputs).mockReturnValue(false);
  });

  it.each([
    [
      "not_this_build",
      "The analyst inputs store was not made by this build. Analyst inputs are off",
    ],
    [
      "unknown_version",
      "The analyst inputs store has a version this build does not know. Analyst inputs are off",
    ],
    [
      "not_private",
      "The analyst inputs folder or file is open to other users. Analyst inputs are off",
    ],
    ["cannot_open", "The analyst inputs store could not be opened. Analyst inputs are off"],
    [undefined, "Analyst inputs are off"],
    ["something_new", "Analyst inputs are off"],
  ])("S0-32 draws the sentence for reason %s and no list", async (reason, sentence) => {
    vi.mocked(getUnmatched).mockResolvedValue({
      error: "iq_unavailable",
      message: "off",
      ...(reason === undefined ? {} : { reason }),
    });
    render(<UnmatchedInputs />);
    expect(await screen.findByText(sentence)).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
    expect(getUnmatched).toHaveBeenCalledTimes(1);
  });

  it("S0-32 draws nothing on a 404", async () => {
    vi.mocked(getUnmatched).mockRejectedValue(new RequestError("not found", 404));
    const { container } = render(<UnmatchedInputs />);
    await waitFor(() => expect(getUnmatched).toHaveBeenCalledTimes(1));
    await Promise.resolve();
    expect(container).toBeEmptyDOMElement();
  });
});
