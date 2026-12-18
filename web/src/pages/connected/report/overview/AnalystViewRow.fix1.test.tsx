// Task 6 fix round 1 (F2): a refused write shows the generic request-failure sentence, never
// the service's raw error code.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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
const generic = "The request failed. Try again.";

function serve(code: string, reply: InputsReply = empty) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url === "/auth/me") {
        const account = { id: 1, display_name: "Z", profile_type: "analyst" };
        return Promise.resolve(Response.json({ account }));
      }
      if ((init?.method ?? "GET") === "GET") return Promise.resolve(Response.json(reply));
      return Promise.resolve(Response.json({ error: code }, { status: 403 }));
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("a refused write", () => {
  it("shows the generic sentence for Reviewed, not the code", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("forbidden");
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Reviewed" }));
    expect(await screen.findByText(generic)).toBeVisible();
    expect(screen.queryByText(/forbidden/)).not.toBeInTheDocument();
  });

  it("keeps the typed note and shows the generic sentence, not the code", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("invalid_note");
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add note" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByRole("textbox", { name: /^Note\*?$/ }), {
      target: { value: "Spoke to management" },
    });
    fireEvent.click(dialog.getByLabelText("This note holds only public information"));
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(generic)).toBeVisible();
    expect(screen.queryByText(/invalid_note/)).not.toBeInTheDocument();
    expect(dialog.getByRole("textbox", { name: /^Note\*?$/ })).toHaveValue("Spoke to management");
  });
});

describe("the Reviewed toggle", () => {
  const mark = (mine: boolean) => ({
    id: "r1" as const,
    rev: 1,
    mine,
    author: { id: 1, name: "Analyst A", initials: "AA" },
    committedAt: "2026-12-17T10:00:00Z",
  });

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
    const mine = {
      id: "r1" as const,
      rev: 1,
      mine: true,
      author: { id: 1, name: "Analyst A", initials: "AA" },
      committedAt: "2026-12-17T10:00:00Z",
    };
    serve("forbidden", { ...empty, reviewed: [mine] });
    render(<AnalystViewRow folder="P2" />);
    fireEvent.click(await screen.findByRole("button", { name: "Withdraw review by Analyst A" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("textbox", { name: /^Reason\*?$/ })).toHaveFocus();
  });
});
