import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DraftsList, SANDBOX_NOT_CHECKED } from "./DraftsList";
import type { DraftItem, IqLabel } from "./iq1bApi";

const SID = "0123456789abcdef0123456789abcdef";
const SID_EMPTY = "fedcba9876543210fedcba9876543210";
const SID_404 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const EXPECTED = "Figures below were computed by code in this chat and are not checked.";
const draft = (
  id: number,
  name: string,
  origin: "model" | "sandbox" = "model",
  label: IqLabel = "public",
): DraftItem => ({
  id,
  name,
  sha256: "a".repeat(64),
  label,
  origin,
  replaces: null,
  madeAt: "2026-12-20T09:00:00Z",
});
const urlOf = (i: RequestInfo | URL) =>
  typeof i === "string" ? i : i instanceof URL ? i.href : i.url;
const json = (data: unknown, status = 200) => Promise.resolve(Response.json(data, { status }));
const stubFetch = (fn: typeof fetch) => vi.stubGlobal("fetch", vi.fn<typeof fetch>(fn));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("DraftsList (1b-8b-1, PD-12, D1218, D1474)", () => {
  it("draws sandbox.NOT_CHECKED iff origin is sandbox and never draws draft bytes", async () => {
    expect(SANDBOX_NOT_CHECKED).toBe(EXPECTED);
    const drafts = [
      { ...draft(1, "<b>x</b>.txt"), content: "RAW_BYTES_A" },
      { ...draft(2, "computed.csv", "sandbox", "private"), bytes: "RAW_BYTES_B" },
    ];
    stubFetch((i) => {
      expect(urlOf(i)).toBe(`/connected/iq/sessions/${SID}/drafts`);
      return json({ drafts });
    });

    const { container } = render(<DraftsList sessionId={SID} />);
    expect(await screen.findByText("<b>x</b>.txt")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("computed.csv")).toBeVisible();
    expect(screen.getAllByText(EXPECTED)).toHaveLength(1);
    expect(document.body.textContent).not.toContain("RAW_BYTES_A");
    expect(document.body.textContent).not.toContain("RAW_BYTES_B");
    expect(document.body.textContent).not.toMatch(/\$|\bUSD\b/);
  });

  it.each([404, 409])("omits empty or hidden drafts (%i)", async (status) => {
    stubFetch((i) => {
      const url = urlOf(i);
      if (url.includes(SID)) return json({ drafts: [draft(3, "memo.md")] });
      if (url.includes(SID_EMPTY)) return json({ drafts: [] });
      return json({ error: status === 404 ? "not_found" : "feature_off" }, status);
    });
    const { container, rerender } = render(<DraftsList sessionId={SID} />);
    expect(await screen.findByText("memo.md")).toBeVisible();
    expect(screen.queryByText(EXPECTED)).toBeNull();
    rerender(<DraftsList sessionId={SID_EMPTY} />);
    await waitFor(() => {
      expect(container.firstChild).toBeNull();
    });
    rerender(<DraftsList sessionId={SID} />);
    expect(await screen.findByText("memo.md")).toBeVisible();
    rerender(<DraftsList sessionId={SID_404} />);
    await act(async () => {
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    });
    expect(container.firstChild).toBeNull();
  });
});
