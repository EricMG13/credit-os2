import { readFileSync } from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { startConnectedAutosave } from "./ConnectedAutosaveController";
import { ReaderVerifyChrome } from "./ReaderVerifyChrome";
import { makePayload } from "./components/payload.fixture";
import { analystSignature } from "./engines/saveFinalizedHtml";
import type { AnalystState } from "./types";

const digest = "a".repeat(64);
const state: AnalystState = {
  schema: "credit-snapshot-analyst/1",
  initialMode: "edit",
  thesis: "Keep the exposure",
  analystName: "",
  reviewDate: "",
  portfolios: {},
  inputs: {},
  evMultiple: null,
  equityValue: null,
  assumptions: {
    base: { deltas: {}, cashSweep: false },
    downside: { deltas: {}, cashSweep: false },
  },
  manualOverrides: {},
};

type ConfigOverrides = { endpoint?: string; csrfHeader?: string; type?: string };
function addConfig({ type = "application/json", ...overrides }: ConfigOverrides = {}) {
  const script = document.createElement("script");
  script.id = "credit-snapshot-connected";
  script.type = type;
  script.textContent = JSON.stringify({
    endpoint: "/snapshot/7",
    csrfHeader: "X-CSRF-Token",
    csrfToken: "csrf-value",
    revisionId: 7,
    version: 1,
    runDigest: digest,
    ...overrides,
  });
  document.body.append(script);
}

const draft = (id: number, version: number) =>
  Response.json({ id, version, run_digest: digest }, { status: 201 });

function leaving(): boolean {
  return window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
}

function change(analyst: AnalystState) {
  act(() => {
    window.dispatchEvent(new CustomEvent("credit-snapshot-analyst-change", { detail: analyst }));
  });
}

describe("Snapshot autosave and Verify", () => {
  const request = vi.fn<typeof fetch>();
  let controller: ReturnType<typeof startConnectedAutosave> = null;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", request);
  });

  afterEach(() => {
    controller?.dispose();
    controller = null;
    cleanup();
    document.body.replaceChildren();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    request.mockReset();
  });

  it("serializes writes and advances the revision ID and base version", async () => {
    addConfig();
    let resolveFirst!: (response: Response) => void;
    const first = new Promise<Response>((resolve) => {
      resolveFirst = resolve;
    });
    request.mockReturnValueOnce(first).mockResolvedValueOnce(draft(9, 3));
    const report = vi.fn();
    controller = startConnectedAutosave(report);
    expect(leaving()).toBe(true);
    controller?.change(state);
    expect(leaving()).toBe(false);
    await vi.runAllTimersAsync();
    const next = { ...state, thesis: "Reduce exposure" };
    controller?.change(next);
    await vi.runAllTimersAsync();
    expect(request).toHaveBeenCalledTimes(1);
    resolveFirst(draft(8, 2));
    await vi.runAllTimersAsync();
    const [firstCall, secondCall] = request.mock.calls;
    expect(firstCall?.[0]).toBe(new URL("/snapshot/7", window.location.href).href);
    expect(firstCall?.[1]?.method).toBe("POST");
    expect(firstCall?.[1]?.credentials).toBe("same-origin");
    expect(new Headers(firstCall?.[1]?.headers).get("X-CSRF-Token")).toBe("csrf-value");
    expect(new Headers(firstCall?.[1]?.headers).get("Content-Type")).toBe("application/json");
    const firstBody = firstCall?.[1]?.body;
    expect(JSON.parse(typeof firstBody === "string" ? firstBody : "")).toEqual({
      base_version: 1,
      analyst_state: state,
    });
    expect(secondCall?.[0]).toBe(new URL("/snapshot/8", window.location.href).href);
    const secondBody = secondCall?.[1]?.body;
    expect(JSON.parse(typeof secondBody === "string" ? secondBody : "")).toEqual({
      base_version: 2,
      analyst_state: next,
    });
    expect(report).toHaveBeenLastCalledWith("saved");
    expect(leaving()).toBe(true);
  });

  const conflictMessage = "A newer revision exists. Save HTML to keep your edits, then reload.";
  const accessMessage = "This draft can no longer be saved. Sign in again or check your access.";
  it.each([
    [409, "version_conflict", conflictMessage],
    [409, "stale_run", "The source run changed"],
    [401, "auth_required", accessMessage],
    [403, "forbidden", accessMessage],
  ] as const)("stops writes after %s %s", async (status, error, message) => {
    addConfig();
    request.mockResolvedValueOnce(Response.json({ error }, { status }));
    renderChrome();
    change(state);
    await act(async () => {
      await vi.runAllTimersAsync();
    });
    expect(screen.getByRole("alert")).toHaveTextContent(message);
    if (status === 409) expect(screen.getByRole("button", { name: "Reload" })).toBeVisible();
    change({ ...state, thesis: "Later edit" });
    await vi.runAllTimersAsync();
    expect(request).toHaveBeenCalledTimes(1);
    expect(leaving()).toBe(false);
  });

  it("keeps an unconfirmed edit and retries the same revision on request", async () => {
    addConfig();
    request.mockRejectedValueOnce(new TypeError("network unavailable"));
    request.mockResolvedValueOnce(draft(8, 2));
    renderChrome();
    change(state);
    await act(async () => {
      await vi.runAllTimersAsync();
    });
    expect(screen.getByRole("alert")).toHaveTextContent("The save could not be confirmed");
    expect(leaving()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Retry save" }));
    await act(async () => {
      await vi.runAllTimersAsync();
    });
    expect(request.mock.calls[1]?.[0]).toBe(request.mock.calls[0]?.[0]);
    expect(request.mock.calls[1]?.[1]?.body).toBe(request.mock.calls[0]?.[1]?.body);
    expect(screen.getByRole("status")).toHaveTextContent("Draft saved");
    expect(leaving()).toBe(true);
  });

  it("leaves an offline copy inert and shows Verify and local changes outside main", async () => {
    const edition = document.createElement("header");
    edition.className = "snapshot-edition";
    edition.innerHTML =
      "<p>v2, Pat Analyst, 2026-12-01</p><details class='snapshot-verify'></details>";
    document.body.append(edition);
    renderChrome(edition);
    const verify = screen.getByRole("button", { name: "Verify" });
    expect(verify.closest("main")).toBeNull();
    expect(verify.closest(".snap-no-print")).toBeInTheDocument();
    expect(document.querySelectorAll(".snapshot-edition")).toHaveLength(1);
    expect(edition.querySelector("details")).not.toBeVisible();
    expect(screen.queryByText("Modified copy")).toBeNull();
    change({ ...state, manualOverrides: { "capex:FY2025": 60 } });
    fireEvent.click(verify);
    expect(verify).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText("Capex, FY2025: 60. Analyst override \u2014 Model baseline: 45"),
    ).toBeVisible();
    expect(screen.getByText("Modified copy")).toBeVisible();
    change(state);
    expect(screen.getByText("No model overrides were saved in this file")).toBeVisible();
    expect(screen.queryByText("Modified copy")).toBeNull();
    await vi.runAllTimersAsync();
    expect(request).not.toHaveBeenCalled();
    expect(leaving()).toBe(true);
  });

  it.each([
    { endpoint: "https://example.invalid/snapshot/7" },
    { endpoint: "//example.invalid/snapshot/7" },
    { endpoint: "/snapshot/../7" },
    { endpoint: "/snapshot%2Fnote/7" },
    { endpoint: "/snapshot%5Cnote/7" },
    { endpoint: "/snapshot\\note/7" },
    { csrfHeader: "Content-Type" },
    { csrfHeader: "X-Http-Method-Override" },
    { type: "text/plain" },
  ])("refuses invalid autosave configuration %j", async (overrides) => {
    addConfig(overrides);
    renderChrome();
    change(state);
    await vi.runAllTimersAsync();
    expect(screen.getByRole("alert")).toHaveTextContent("Connected autosave is unavailable");
    expect(request).not.toHaveBeenCalled();
  });

  it("keeps connection literals and the shared API module out of the bundle sources", () => {
    const sources = [
      "ConnectedAutosaveController.ts",
      "ReaderVerifyChrome.tsx",
      "engines/saveFinalizedHtml.ts",
      "main.tsx",
    ];
    for (const source of sources) {
      const code = readFileSync(path.join(import.meta.dirname, source), "utf8");
      expect(code, source).not.toMatch(
        /\/connected\/|X-CSRF-Token|credit_os_session|deliverablesApi/,
      );
    }
  });
});

function renderChrome(edition: HTMLElement | null = null) {
  const payload = makePayload();
  payload.model.sections = [
    {
      id: "cash-flow",
      title: "Cash flow",
      rows: [
        {
          id: "capex",
          label: "Capex",
          display: "",
          style: "",
          groupParentId: null,
          editable: true,
          formatKind: "money",
          unit: "$m",
          cells: { FY2025: { value: "45", display: "45", traceId: null, reason: null } },
        },
      ],
    },
  ];
  const chrome = createElement(ReaderVerifyChrome, {
    model: payload.model,
    initialAnalyst: state,
    asOf: payload.meta.asOf,
    edition,
    publishedBaseline: edition === null ? null : analystSignature(state, payload.meta.asOf),
  });
  render(createElement("div", null, chrome, createElement("main")));
}
