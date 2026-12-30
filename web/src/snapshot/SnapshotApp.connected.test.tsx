import { readFileSync } from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ReaderVerifyChrome } from "./ReaderVerifyChrome";
import { SnapshotApp } from "./SnapshotApp";
import { makePayload } from "./components/payload.fixture";
import { CONNECTED_SNAPSHOT_ID } from "./engines/saveFinalizedHtml";

const runDigest = "a".repeat(64);

afterEach(() => {
  cleanup();
  document.getElementById(CONNECTED_SNAPSHOT_ID)?.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function addConfig() {
  const config = document.createElement("script");
  config.id = CONNECTED_SNAPSHOT_ID;
  config.type = "application/json";
  config.textContent = JSON.stringify({
    endpoint: "/snapshot/7",
    csrfHeader: "X-CSRF-Token",
    csrfToken: "test-token",
    revisionId: 7,
    version: 1,
    runDigest,
  });
  document.body.append(config);
  return config;
}

function renderSnapshot() {
  const payload = makePayload();
  return render(
    <StrictMode>
      <ReaderVerifyChrome
        model={payload.model}
        initialAnalyst={null}
        asOf={payload.meta.asOf}
        publishedBaseline={null}
        edition={null}
      />
      <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="" />
    </StrictMode>,
  );
}

const saveButton = () => screen.getByRole("button", { name: /^Save HTML/u });

function editThesis(thesis: string) {
  fireEvent.change(screen.getByRole("textbox", { name: "Investment thesis" }), {
    target: { value: thesis },
  });
}

function unloadWarningCount() {
  const event = new Event("beforeunload", { cancelable: true });
  const preventDefault = vi.spyOn(event, "preventDefault");
  window.dispatchEvent(event);
  return preventDefault.mock.calls.length;
}

function holdResponse(id: number, version: number) {
  let resolve!: (value: Response) => void;
  const promise = new Promise<Response>((done) => {
    resolve = done;
  });
  return {
    promise,
    finish: () => {
      resolve(Response.json({ id, version, run_digest: runDigest }, { status: 201 }));
    },
  };
}

it("keeps the Snapshot unsaved until the queued edit is confirmed", async () => {
  vi.useFakeTimers();
  const config = addConfig();
  const first = holdResponse(8, 2);
  const second = holdResponse(9, 3);
  const request = vi.fn<typeof fetch>();
  request.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
  vi.stubGlobal("fetch", request);

  const events = vi.spyOn(window, "dispatchEvent");
  const added = vi.spyOn(window, "addEventListener");
  const removed = vi.spyOn(window, "removeEventListener");
  const changes = () =>
    events.mock.calls.filter(([event]) => event.type === "credit-snapshot-analyst-change");
  const { unmount } = renderSnapshot();

  expect(changes()).toHaveLength(0);
  expect(saveButton()).not.toHaveTextContent("Unsaved");
  expect(unloadWarningCount()).toBe(0);
  const verify = screen.getByRole("button", { name: "Verify" });
  expect(screen.getByRole("main")).not.toContainElement(verify);

  const thesis = "Review the maturity schedule.";
  editThesis(thesis);
  expect(changes()).toHaveLength(1);
  expect(changes()[0]?.[0]).toMatchObject({ detail: { thesis } });
  expect(saveButton()).toHaveTextContent("Unsaved");
  expect(screen.getByRole("status")).toHaveTextContent("Unsaved changes");
  expect(unloadWarningCount()).toBe(1);

  await act(async () => {
    await vi.runAllTimersAsync();
  });
  expect(request).toHaveBeenCalledTimes(1);
  editThesis("Check the refinancing assumptions.");
  expect(request).toHaveBeenCalledTimes(1);

  await act(async () => {
    first.finish();
    await vi.runAllTimersAsync();
  });
  expect(request).toHaveBeenCalledTimes(2);
  expect(saveButton()).toHaveTextContent("Unsaved");
  expect(unloadWarningCount()).toBe(1);

  await act(async () => {
    second.finish();
    await vi.runAllTimersAsync();
  });
  expect(saveButton()).not.toHaveTextContent("Unsaved");
  expect(screen.getByRole("status")).toHaveTextContent("Draft saved");
  expect(unloadWarningCount()).toBe(0);
  expect(changes()).toHaveLength(2);

  unmount();
  expect(config).not.toHaveAttribute("data-autosave-active");
  expect(unloadWarningCount()).toBe(0);
  const isSaveListener = ([type]: readonly unknown[]) => type === "credit-snapshot-revision-saved";
  const saveListeners = added.mock.calls.filter(isSaveListener);
  expect(saveListeners).not.toHaveLength(0);
  expect(removed.mock.calls.filter(isSaveListener)).toEqual(saveListeners);
});

it("warns about unsaved changes when connected config is invalid", () => {
  const config = addConfig();
  config.textContent = "{}";
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const { unmount } = renderSnapshot();

  expect(screen.getByRole("alert")).toHaveTextContent("Connected autosave is unavailable");
  expect(unloadWarningCount()).toBe(0);
  editThesis("Review the maturity schedule.");
  expect(saveButton()).toHaveTextContent("Unsaved");
  expect(unloadWarningCount()).toBe(1);

  unmount();
  expect(unloadWarningCount()).toBe(0);
});

it.each(["SnapshotApp.tsx", "engines/modelEngine.ts"])(
  "keeps AE-4 connection literals out of %s",
  (relativePath) => {
    const source = readFileSync(path.join(import.meta.dirname, relativePath), "utf8");
    expect(source).not.toMatch(/\/connected\/|X-CSRF-Token|credit_os_session|deliverablesApi/);
  },
);
