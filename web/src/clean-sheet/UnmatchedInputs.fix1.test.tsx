import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readAccount } from "../pages/connected/account";
import { getUnmatched, useIqInputs } from "../pages/connected/iq/api";
import type { UnmatchedReply } from "../pages/connected/iq/api";
import { UnmatchedInputs } from "./UnmatchedInputs";

vi.mock("../pages/connected/iq/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../pages/connected/iq/api")>()),
  assignTopic: vi.fn(),
  getUnmatched: vi.fn(),
  useIqInputs: vi.fn(),
}));
vi.mock("../pages/connected/account", () => ({ readAccount: vi.fn() }));

const admin = { id: 1, display_name: "Admin Z", profile_type: "admin" as const };
const withdrawn = {
  id: 8,
  author: { name: "Analyst B", initials: "AB" },
  committedAt: "2026-12-16T09:00:00Z",
  withdrawnBy: { name: "Analyst B", initials: "AB" },
  withdrawnAt: "2026-12-17T10:00:00Z",
  reason: null,
  kind: "reviewed" as const,
  state: "withdrawn" as const,
};
const listed = {
  topics: [{ id: 3, rev: 4, key: "name:Example P", inputs: [withdrawn] }],
  issuers: [],
} satisfies UnmatchedReply;

beforeEach(() => {
  vi.mocked(readAccount).mockResolvedValue(admin);
  vi.mocked(useIqInputs).mockReturnValue(true);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("UnmatchedInputs read refusals", () => {
  it.each(["library_unavailable", "iq_unavailable"] as const)(
    "shows the failed state with Retry, not a write sentence, for %s on the read",
    async (error) => {
      vi.mocked(getUnmatched).mockResolvedValueOnce({ error, message: "x" });
      render(<UnmatchedInputs />);
      expect(await screen.findByRole("alert")).toHaveTextContent("The request failed. Try again.");
      expect(screen.queryByText(/Nothing was saved/u)).toBeNull();
      expect(screen.queryByText(/switched off/u)).toBeNull();
      expect(console.error).toHaveBeenCalled();
      vi.mocked(getUnmatched).mockResolvedValue({ topics: [], issuers: [] });
      fireEvent.click(screen.getByRole("button", { name: /retry/iu }));
      await waitFor(() => expect(getUnmatched).toHaveBeenCalledTimes(2));
    },
  );
});

describe("UnmatchedInputs withdrawn input without a reason", () => {
  it("draws no reason line and no invented words", async () => {
    vi.mocked(getUnmatched).mockResolvedValue(listed);
    render(<UnmatchedInputs />);
    const line = await screen.findByText(/withdrawn by Analyst B/u);
    expect(line.textContent).toBe("Analyst B, 2026-12-16: withdrawn by Analyst B, 2026-12-17.");
    expect(screen.queryByText(/No reason given/u)).toBeNull();
  });
});
