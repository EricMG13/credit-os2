// R17-41 Low: after Unlink the row's Library select takes focus (the Unlink button it was on has
// gone); the select's text is the row text's 14 px (text-small); a non-Admin's "Library:" line is
// its own block. Hand-written expectations.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SignalActionsContext } from "../actions";
import type { SignalSettingsIssuer } from "../slice";
import { IssuersSection } from "./IssuersSection";

const ISSUERS: SignalSettingsIssuer[] = [
  {
    id: "1",
    name: "Alpha Holdings",
    aliases: [],
    cik: null,
    libraryKey: null,
    source: null,
    aiMatch: null,
  },
];
const LIBRARY = [
  { key: "id:alpha", name: "Alpha Holdings plc", pathway: "custom", asOf: "2024-09-30" },
];
const LINKED = {
  linked: [{ id: 1, name: "Alpha Holdings", libraryKey: "id:alpha", how: "automatic" }],
  via: { "1": "CIK" },
  unmatched: [],
  library: LIBRARY,
};
const UNLINKED = {
  linked: [],
  via: {},
  unmatched: [
    { id: 1, name: "Alpha Holdings", aliases: [], cik: null, why: "An Admin unlinked it." },
  ],
  library: LIBRARY,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("after Unlink", () => {
  it("moves focus to the row's Library select and sets its text at 14 px", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_path: string, init?: RequestInit) =>
        Promise.resolve(Response.json(init?.method === "POST" ? UNLINKED : LINKED)),
      ),
    );
    render(
      <SignalActionsContext.Provider value={{ write: vi.fn(), reveal: vi.fn(), refresh: vi.fn() }}>
        <IssuersSection issuers={ISSUERS} filings={null} admin />
      </SignalActionsContext.Provider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Unlink: Alpha Holdings" }));
    const select = await screen.findByRole("button", { name: /Library issuer for Alpha Holdings/ });
    await waitFor(() => {
      expect(select).toHaveFocus();
    });
    expect(select.closest("[class*='text-small']")).not.toBeNull();
  });
});
