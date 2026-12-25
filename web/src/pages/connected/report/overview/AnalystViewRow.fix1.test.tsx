// Analyst view writes (Task 6, pre-merge fixes): a refused write draws a fixed client sentence by
// error code (never the service's raw code or text), a 401 or 403 says to sign in again, and the
// note and reason boxes mirror the service's length and character rules.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type * as IqApi from "../../iq/api";
import type { InputsReply } from "../../iq/api";
import { AnalystViewRow } from "./AnalystViewRow";

vi.mock("../../iq/api", async (original) => ({
  ...(await original<typeof IqApi>()),
  useIqInputs: () => true,
}));

const empty: InputsReply = {
  run: { folder: "P2", asOf: "2025-09-30", latest: true },
  canWrite: true,
  canNote: true,
  notes: [],
  withdrawn: [],
  reviewed: [],
};

function serve(code: string, reply: InputsReply = empty, status = 403) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url === "/auth/me") {
        const account = { id: 1, display_name: "Z", profile_type: "analyst" };
        return Promise.resolve(Response.json({ account }));
      }
      if ((init?.method ?? "GET") === "GET") return Promise.resolve(Response.json(reply));
      return Promise.resolve(Response.json({ error: code }, { status }));
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const mark = (mine: boolean) => ({
  id: "r1" as const,
  rev: 1,
  mine,
  author: { id: 1, name: "Analyst A", initials: "AA" },
  committedAt: "2026-12-17T10:00:00Z",
});

const signIn = "Your sign-in may have ended. Sign in again, then try again.";

async function openNote() {
  fireEvent.click(await screen.findByRole("button", { name: "Add note" }));
  const dialog = within(await screen.findByRole("dialog"));
  return {
    dialog,
    box: dialog.getByRole("textbox", { name: /^Note\*?$/ }),
    save: dialog.getByRole("button", { name: "Save" }),
  };
}

describe("a refused write", () => {
  it("shows the sign-in sentence for a 403 on Reviewed, not the code", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("forbidden");
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Reviewed" }));
    expect(await screen.findByText(signIn)).toBeVisible();
    expect(screen.queryByText(/forbidden/)).not.toBeInTheDocument();
  });

  it("shows the sign-in sentence for a 401", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("unauthorized", empty, 401);
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Reviewed" }));
    expect(await screen.findByText(signIn)).toBeVisible();
  });

  it.each([
    ["invalid_note", "The note could not be saved. Check its length and characters."],
    ["public_not_confirmed", "Confirm that this note holds only public information."],
  ])(
    "keeps the typed note and shows a fixed sentence for %s, not the code",
    async (code, sentence) => {
      vi.spyOn(console, "error").mockImplementation(() => undefined);
      serve(code, empty, 400);
      render(<AnalystViewRow folder="P2" />);
      const { dialog, box, save } = await openNote();
      fireEvent.change(box, { target: { value: "Spoke to management" } });
      fireEvent.click(dialog.getByLabelText("This note holds only public information"));
      fireEvent.click(save);
      expect(await screen.findByText(sentence)).toBeVisible();
      expect(screen.queryByText(new RegExp(code))).not.toBeInTheDocument();
      expect(box).toHaveValue("Spoke to management");
    },
  );

  it.each(["constructor", "__proto__", "toString"])(
    "draws the generic sentence for an error code named like an object property (%s)",
    async (code) => {
      vi.spyOn(console, "error").mockImplementation(() => undefined);
      serve(code, empty, 400);
      render(<AnalystViewRow folder="P2" />);
      fireEvent.click(await screen.findByRole("button", { name: "Reviewed" }));
      expect(await screen.findByText("The request failed. Try again.")).toBeVisible();
    },
  );

  it("shows a fixed sentence for reason_required on a withdrawal", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("reason_required", { ...empty, reviewed: [mark(true)] }, 400);
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByRole("textbox", { name: /^Reason\*?$/ }), {
      target: { value: "Wrong run" },
    });
    fireEvent.click(dialog.getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("A reason is needed to withdraw this.")).toBeVisible();
    expect(screen.queryByText(/reason_required/)).not.toBeInTheDocument();
  });
});

describe("the note box mirrors the server's rule", () => {
  it.each([
    ["a control character", "bad\u0007note"],
    ["a tab", "bad\tnote"],
    ["a zero-width character", "bad\u200bnote"],
    ["a lone surrogate", "bad\ud800note"],
  ])("disables Save and says why for %s", async (_name, value) => {
    serve("x");
    render(<AnalystViewRow folder="P2" />);
    const { dialog, box, save } = await openNote();
    fireEvent.change(box, { target: { value } });
    fireEvent.click(dialog.getByLabelText("This note holds only public information"));
    expect(save).toBeDisabled();
    expect(
      dialog.getByText(
        "The note holds a tab or an invisible character that cannot be saved. Remove it.",
      ),
    ).toBeVisible();
  });

  it("allows line feeds and counts characters after trimming", async () => {
    serve("x");
    render(<AnalystViewRow folder="P2" />);
    const { dialog, box, save } = await openNote();
    fireEvent.click(dialog.getByLabelText("This note holds only public information"));
    fireEvent.change(box, { target: { value: "  line one\nline two  " } });
    expect(save).toBeEnabled();
    fireEvent.change(box, { target: { value: "   " } });
    expect(save).toBeDisabled();
    fireEvent.change(box, { target: { value: `  ${"a".repeat(2000)}  ` } });
    expect(save).toBeEnabled();
    fireEvent.change(box, { target: { value: "a".repeat(2001) } });
    expect(save).toBeDisabled();
  });

  it("shows a length alert when a note exceeds 2,000 characters", async () => {
    serve("x");
    render(<AnalystViewRow folder="P2" />);
    const { dialog, box, save } = await openNote();
    fireEvent.change(box, { target: { value: "a".repeat(2001) } });
    expect(save).toBeDisabled();
    expect(dialog.getByText("A note is at most 2,000 characters.")).toBeVisible();
  });

  it("limits Reason to 500 trimmed code points and refuses bad characters", async () => {
    serve("x", { ...empty, reviewed: [mark(true)] });
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const dialog = within(await screen.findByRole("dialog"));
    const reason = dialog.getByRole("textbox", { name: /^Reason\*?$/ });
    expect(reason).not.toHaveAttribute("maxlength");
    fireEvent.change(reason, { target: { value: `  ${"💬".repeat(500)}  ` } });
    expect(dialog.getByRole("button", { name: "Withdraw" })).toBeEnabled();
    fireEvent.change(reason, { target: { value: "a".repeat(501) } });
    expect(dialog.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    expect(dialog.getByText("A reason is at most 500 characters.")).toBeVisible();
    fireEvent.change(reason, { target: { value: "bad\u0007reason" } });
    expect(dialog.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    expect(
      dialog.getByText(
        "The reason holds a tab or an invisible character that cannot be saved. Remove it.",
      ),
    ).toBeVisible();
  });
});

describe("the Reviewed toggle", () => {
  it("is not pressed when the signed-in analyst has not reviewed this run", async () => {
    serve("forbidden", { ...empty, reviewed: [{ ...mark(false), id: "r2" as const }] });
    render(<AnalystViewRow folder="P2" />);
    expect(await screen.findByRole("button", { name: "Reviewed" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("is pressed when the signed-in analyst has reviewed this run", async () => {
    serve("forbidden", { ...empty, reviewed: [mark(true)] });
    render(<AnalystViewRow folder="P2" />);
    expect(await screen.findByRole("button", { name: "Reviewed" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

describe("a dialog opens with its text box focused", () => {
  it("focuses the Note box", async () => {
    serve("forbidden");
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add note" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("textbox", { name: /^Note\*?$/ })).toHaveFocus();
  });

  it("focuses the Reason box", async () => {
    serve("forbidden", { ...empty, reviewed: [mark(true)] });
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("textbox", { name: /^Reason\*?$/ })).toHaveFocus();
  });
});

describe("in-flight guards and deterministic note ordering", () => {
  function serveDeferred(reply: InputsReply = empty) {
    let resolveWrite!: (reply: Response) => void;
    let current = reply;
    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url === "/auth/me")
        return Promise.resolve(Response.json({ account: { id: 1, profile_type: "analyst" } }));
      if ((init?.method ?? "GET") === "GET") return Promise.resolve(Response.json(current));
      return new Promise<Response>((resolve) => {
        resolveWrite = resolve;
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    return {
      fetchMock,
      resolve: (body: object, status = 200, nextReply?: InputsReply) => {
        if (nextReply !== undefined) current = nextReply;
        resolveWrite(Response.json(body, { status }));
      },
    };
  }

  const noteItem = (id: number, text: string) => ({
    ...mark(false),
    id,
    runAsOf: "2025-09-30",
    runAvailable: true,
    onThisRun: true,
    text,
    figuresUnchecked: false,
  });

  it("guards Reviewed against double submission while in flight", async () => {
    const { fetchMock, resolve } = serveDeferred();
    render(<AnalystViewRow folder="P2" />);
    const button = await screen.findByRole("button", { name: "Reviewed" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(button).toBeDisabled();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
    resolve({ ...mark(true), id: 1 }, 200, { ...empty, reviewed: [mark(true)] });
    expect(await screen.findByText(/reviewed this run/)).toBeVisible();
  });

  it("guards Cancel, Escape, and backdrop while busy and skips late onDone", async () => {
    const { fetchMock, resolve } = serveDeferred();
    const { unmount } = render(<AnalystViewRow folder="P2" />);
    const { dialog, box, save } = await openNote();
    fireEvent.change(box, { target: { value: "Spoke to management" } });
    fireEvent.click(dialog.getByLabelText("This note holds only public information"));
    fireEvent.click(save);
    expect(dialog.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(save).toBeDisabled();
    const dialogNode = screen.getByRole("dialog");
    fireEvent.keyDown(dialogNode, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const overlay = dialogNode.closest(".fixed.inset-0");
    if (!overlay) throw new Error("Expected modal overlay");
    fireEvent.pointerDown(overlay, { pointerType: "mouse", button: 0 });
    fireEvent.click(overlay, { button: 0 });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    unmount();
    resolve(noteItem(2, "Spoke to management"));
    await new Promise<void>((done) => {
      setTimeout(done, 0);
    });
    expect(fetchMock.mock.calls.filter(([u]) => u.includes("/inputs?"))).toHaveLength(1);
  });

  it("guards WriteDialog against two synchronous submit events before re-render", async () => {
    const { fetchMock, resolve } = serveDeferred();
    render(<AnalystViewRow folder="P2" />);
    const { dialog, box } = await openNote();
    fireEvent.change(box, { target: { value: "Spoke to management" } });
    fireEvent.click(dialog.getByLabelText("This note holds only public information"));
    const form = box.closest("form");
    if (!form) throw new Error("Expected dialog form");
    act(() => {
      fireEvent.submit(form);
      fireEvent.submit(form);
    });
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
    resolve(noteItem(2, "Spoke to management"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("breaks equal committedAt ties by descending id instead of localeCompare", async () => {
    serve("x", { ...empty, notes: [noteItem(5, "First id 5"), noteItem(9, "Second id 9")] });
    render(<AnalystViewRow folder="P2" />);
    const items = await screen.findAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining("Second id 9"),
      expect.stringContaining("First id 5"),
    ]);
  });

  const staleBody = (state: "published" | "withdrawn") => ({
    error: "revision_conflict",
    message: "x",
    current: { id: "r1", rev: 2, state },
  });

  it("ignores a stale Reviewed POST when switching to another folder", async () => {
    const { fetchMock, resolve } = serveDeferred();
    const p3Reads = () => fetchMock.mock.calls.filter(([u]) => u.endsWith("?run=P3"));
    const { rerender } = render(<AnalystViewRow folder="P2" />);
    const button = await screen.findByRole("button", { name: "Reviewed" });
    fireEvent.click(button);
    expect(button).toBeDisabled();
    rerender(<AnalystViewRow folder="P3" />);
    const nextButton = await screen.findByRole("button", { name: "Reviewed" });
    expect(nextButton).toBeEnabled();
    expect(p3Reads()).toHaveLength(1);
    resolve(staleBody("published"), 409);
    await new Promise<void>((done) => {
      setTimeout(done, 0);
    });
    expect(screen.queryByRole("status")).toBeNull();
    expect(nextButton).toBeEnabled();
    expect(p3Reads()).toHaveLength(1);
  });

  it("ignores a stale WithdrawDialog POST on r1 when switching to another folder", async () => {
    const { fetchMock, resolve } = serveDeferred({ ...empty, reviewed: [mark(true)] });
    const p3Reads = () => fetchMock.mock.calls.filter(([u]) => u.endsWith("?run=P3"));
    const { rerender } = render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const oldDialog = within(await screen.findByRole("dialog"));
    fireEvent.change(oldDialog.getByRole("textbox", { name: /^Reason\*?$/ }), {
      target: { value: "Old run" },
    });
    fireEvent.click(oldDialog.getByRole("button", { name: "Withdraw" }));
    rerender(<AnalystViewRow folder="P3" />);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const newDialog = within(await screen.findByRole("dialog"));
    const newReason = newDialog.getByRole("textbox", { name: /^Reason\*?$/ });
    fireEvent.change(newReason, { target: { value: "New run" } });
    resolve(staleBody("withdrawn"), 409);
    await new Promise<void>((done) => {
      setTimeout(done, 0);
    });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(newReason).toHaveValue("New run");
    expect(screen.queryByRole("status")).toBeNull();
    expect(p3Reads()).toHaveLength(1);
  });
});
