import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SnapshotApp } from "./SnapshotApp";
import { makePayload } from "./components/payload.fixture";

const PRISTINE = `<!doctype html>
<div id="root"></div>
<script id="credit-snapshot-data" type="application/json">{}</script>
<script id="credit-snapshot-analyst" type="application/json">{}</script>`;

function dispatchBeforeUnload() {
  const event = new Event("beforeunload", { cancelable: true });
  const preventDefault = vi.spyOn(event, "preventDefault");
  window.dispatchEvent(event);
  return { prevented: event.defaultPrevented, calls: preventDefault.mock.calls.length };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("guards unload only while the Snapshot has unsaved changes", () => {
  // jsdom has no file download. Run the real Save HTML handler up to the browser handoff.
  vi.stubGlobal(
    "URL",
    Object.assign(class extends URL {}, {
      createObjectURL: () => "blob:snapshot",
      revokeObjectURL: () => undefined,
    }),
  );
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  const addListener = vi.spyOn(window, "addEventListener");
  const removeListener = vi.spyOn(window, "removeEventListener");
  const added = () => addListener.mock.calls.filter(([type]) => type === "beforeunload");
  const removed = () => removeListener.mock.calls.filter(([type]) => type === "beforeunload");

  const { unmount } = render(
    <SnapshotApp payload={makePayload()} initialAnalyst={null} pristineDocHtml={PRISTINE} />,
  );
  const saveButton = () => screen.getByRole("button", { name: /^Save HTML/u });
  const editThesis = (value: string) => {
    fireEvent.change(screen.getByRole("textbox", { name: "Investment thesis" }), {
      target: { value },
    });
  };

  expect(added()).toHaveLength(0);
  expect(dispatchBeforeUnload()).toEqual({ prevented: false, calls: 0 });

  editThesis("Review the maturity schedule.");
  expect(saveButton()).toHaveTextContent("Unsaved");
  expect(dispatchBeforeUnload()).toEqual({ prevented: true, calls: 1 });
  expect(added()).toHaveLength(1);

  fireEvent.click(saveButton());
  expect(saveButton()).not.toHaveTextContent("Unsaved");
  expect(dispatchBeforeUnload()).toEqual({ prevented: false, calls: 0 });
  expect(removed()).toEqual(added());

  editThesis("Check the refinancing assumptions.");
  editThesis("Check the refinancing assumptions in the downside case.");
  expect(dispatchBeforeUnload()).toEqual({ prevented: true, calls: 1 });
  expect(added()).toHaveLength(2);

  unmount();
  expect(dispatchBeforeUnload()).toEqual({ prevented: false, calls: 0 });
  expect(removed()).toEqual(added());
});

it("keeps the unload guard active when Save HTML fails", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(<SnapshotApp payload={makePayload()} initialAnalyst={null} pristineDocHtml="" />);

  fireEvent.change(screen.getByRole("textbox", { name: "Investment thesis" }), {
    target: { value: "Review the maturity schedule." },
  });
  fireEvent.click(screen.getByRole("button", { name: /^Save HTML/u }));

  expect(screen.getByRole("alert")).toHaveTextContent("The report was not saved");
  expect(screen.getByRole("button", { name: /^Save HTML/u })).toHaveTextContent("Unsaved");
  expect(dispatchBeforeUnload()).toEqual({ prevented: true, calls: 1 });
});
