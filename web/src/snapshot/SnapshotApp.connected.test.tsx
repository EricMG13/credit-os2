import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ReaderVerifyChrome } from "./ReaderVerifyChrome";
import { SnapshotApp } from "./SnapshotApp";
import { makePayload } from "./components/payload.fixture";
import { CONNECTED_SNAPSHOT_ID } from "./engines/saveFinalizedHtml";

afterEach(() => {
  cleanup();
  document.getElementById(CONNECTED_SNAPSHOT_ID)?.remove();
  vi.restoreAllMocks();
});

it("wires edits and save confirmations through the connected Snapshot shell", () => {
  const config = document.createElement("script");
  config.id = CONNECTED_SNAPSHOT_ID;
  config.type = "application/json";
  config.textContent = JSON.stringify({
    endpoint: "/snapshot/7",
    csrfHeader: "X-CSRF-Token",
    csrfToken: "test-token",
    revisionId: 7,
    version: 1,
    runDigest: "a".repeat(64),
  });
  document.body.append(config);

  const events = vi.spyOn(window, "dispatchEvent");
  const added = vi.spyOn(window, "addEventListener");
  const removed = vi.spyOn(window, "removeEventListener");
  const changes = () =>
    events.mock.calls.filter(([event]) => event.type === "credit-snapshot-analyst-change");
  const saveButton = () => screen.getByRole("button", { name: /^Save HTML/u });
  const payload = makePayload();

  const { unmount } = render(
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

  expect(changes()).toHaveLength(0);
  expect(saveButton()).not.toHaveTextContent("Unsaved");
  const verify = screen.getByRole("button", { name: "Verify" });
  expect(screen.getByRole("main")).not.toContainElement(verify);

  const thesis = "Review the maturity schedule.";
  fireEvent.change(screen.getByRole("textbox", { name: "Investment thesis" }), {
    target: { value: thesis },
  });
  expect(changes()).toHaveLength(1);
  expect(changes()[0]?.[0]).toMatchObject({ detail: { thesis } });
  expect(saveButton()).toHaveTextContent("Unsaved");
  expect(screen.getByRole("status")).toHaveTextContent("Unsaved changes");
  expect(added.mock.calls.filter(([type]) => type === "beforeunload")).toHaveLength(1);
  expect(window.dispatchEvent(new Event("beforeunload", { cancelable: true }))).toBe(false);

  fireEvent(
    window,
    new CustomEvent("credit-snapshot-revision-saved", {
      detail: { revisionId: "8", version: 2 },
    }),
  );
  expect(saveButton()).not.toHaveTextContent("Unsaved");
  expect(changes()).toHaveLength(1);

  unmount();
  expect(window.dispatchEvent(new Event("beforeunload", { cancelable: true }))).toBe(true);
  const isSaveListener = ([type]: readonly unknown[]) => type === "credit-snapshot-revision-saved";
  const saveListeners = added.mock.calls.filter(isSaveListener);
  expect(saveListeners).not.toHaveLength(0);
  expect(removed.mock.calls.filter(isSaveListener)).toEqual(saveListeners);
});

it.each(["SnapshotApp.tsx", "engines/modelEngine.ts"])(
  "keeps AE-4 connection literals out of %s",
  (relativePath) => {
    const source = readFileSync(path.join(import.meta.dirname, relativePath), "utf8");
    expect(source).not.toMatch(/\/connected\/|X-CSRF-Token|credit_os_session|deliverablesApi/);
  },
);
