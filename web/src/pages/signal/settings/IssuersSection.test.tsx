import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SignalActionsContext } from "../actions";
import type { SignalSettingsIssuer } from "../slice";
import { IssuersSection } from "./IssuersSection";

const ISSUER = {
  id: "3",
  name: "Gamma Corp",
  aliases: [],
  cik: null,
  libraryKey: "(not linked)",
  source: null,
  aiMatch: null,
} satisfies SignalSettingsIssuer;

describe("IssuersSection", () => {
  it("never shows the service's unlinked marker or a stored key as a Library key", () => {
    render(<IssuersSection issuers={[ISSUER]} filings={null} />);
    expect(screen.queryByText("Unlinked by an Admin")).toBeNull();
    expect(document.body.textContent).not.toContain("(not linked)");
  });
});

describe("IssuersSection's issuer form and the Library link (R17-29, R17-35)", () => {
  const LINKED = { ...ISSUER, libraryKey: "id:gamma" } satisfies SignalSettingsIssuer;

  async function save(admin: boolean) {
    const write = vi.fn(() => Promise.resolve({ refusal: null, reply: {} }));
    const actions = { write, reveal: vi.fn(), refresh: vi.fn() };
    render(
      <SignalActionsContext.Provider value={actions}>
        <IssuersSection issuers={[LINKED]} filings={null} admin={admin} />
      </SignalActionsContext.Provider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
    const hasField = screen.queryByRole("textbox", { name: /Library key/ }) !== null;
    fireEvent.click(await screen.findByRole("button", { name: "Save issuer" }));
    await waitFor(() => {
      expect(write).toHaveBeenCalledTimes(1);
    });
    return {
      hasField,
      request: write.mock.calls[0] as unknown as [{ path: string; body: object }],
    };
  }

  it("hides the Library key field from a writer and leaves the key out of what it posts", async () => {
    const { hasField, request } = await save(false);
    expect(hasField).toBe(false);
    expect(request[0].path).toBe("/issuers/3/edit");
    expect(request[0].body).toEqual({ name: "Gamma Corp", aliases: [], cik: null });
  });

  it("offers an Admin no Library key field either (R17-35) and posts none: the service keeps the stored key", async () => {
    const { hasField, request } = await save(true);
    expect(hasField).toBe(false);
    expect(request[0].body).toEqual({ name: "Gamma Corp", aliases: [], cik: null });
  });
});

describe("U21-12 the issuer row states only the evidence it has", () => {
  it("U21-12 reads `AI questioned X of Y matches` for the stored counts", () => {
    const counted = {
      ...ISSUER,
      aiMatch: { checked: 5, doubted: 2 },
    } satisfies SignalSettingsIssuer;
    render(<IssuersSection issuers={[counted]} filings={null} />);
    expect(screen.getByText("AI questioned 2 of 5 matches")).toBeVisible();
    expect(document.body.textContent).not.toContain("doubted by AI");
  });

  it("U21-12 draws no AI line where no matched story was checked", () => {
    const none = { ...ISSUER, aiMatch: { checked: 0, doubted: 0 } } satisfies SignalSettingsIssuer;
    render(<IssuersSection issuers={[none]} filings={null} />);
    expect(screen.queryByText(/AI questioned/)).toBeNull();
  });
});
