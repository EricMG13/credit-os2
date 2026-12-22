import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { QueryNotice } from "./iq1bApi";
import { QueryNotices } from "./QueryNotices";

const SID = "0123456789abcdef0123456789abcdef";
const SID_EMPTY = "fedcba9876543210fedcba9876543210";
const SID_404 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const notice = (id: number, shown: string, outcome = "allowed"): QueryNotice => ({
  id,
  tool: outcome === "allowed" ? "web_search" : "unknown",
  toolName: outcome === "allowed" ? "web_search" : "drop_db",
  label: "public",
  outcome,
  noticeKind: outcome === "allowed" ? "web_search" : "unknown_tool",
  shown,
  at: "2026-12-20T09:00:00Z",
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

describe("QueryNotices (1b-8b-1, 1B-3, D1218, D1474)", () => {
  it("displays logged query notices, marks refused ones, and escapes HTML as text", async () => {
    const queries = [
      notice(1, "Web search: <b>x</b>"),
      notice(2, "A tool call was refused: unknown.", "private_session"),
    ];
    stubFetch((i) => {
      expect(urlOf(i)).toBe(`/connected/iq/sessions/${SID}/queries`);
      return json({ queries });
    });

    const { container } = render(<QueryNotices sessionId={SID} />);
    expect(await screen.findByText("Web search: <b>x</b>")).toBeVisible();
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("A tool call was refused: unknown.")).toBeVisible();
    expect(screen.getAllByText("Refused")).toHaveLength(1);
    expect(document.body.textContent).not.toMatch(/\$|\bUSD\b/);
  });

  it.each([404, 409])("omits empty or hidden queries (%i)", async (status) => {
    stubFetch((i) => {
      const url = urlOf(i);
      if (url.includes(SID)) return json({ queries: [notice(1, "Web search: leverage")] });
      if (url.includes(SID_EMPTY)) return json({ queries: [] });
      return json({ error: status === 404 ? "not_found" : "feature_off" }, status);
    });
    const { container, rerender } = render(<QueryNotices sessionId={SID} />);
    expect(await screen.findByText("Web search: leverage")).toBeVisible();
    rerender(<QueryNotices sessionId={SID_EMPTY} />);
    await waitFor(() => {
      expect(container.firstChild).toBeNull();
    });
    rerender(<QueryNotices sessionId={SID} />);
    expect(await screen.findByText("Web search: leverage")).toBeVisible();
    rerender(<QueryNotices sessionId={SID_404} />);
    await act(async () => {
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    });
    expect(container.firstChild).toBeNull();
  });
});
