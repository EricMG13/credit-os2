import { afterEach, expect, test, vi } from "vitest";
import {
  createFromSavedView,
  refusedPoll,
  returnToSelection,
  selectionMessage,
  selectionReturnPath,
  turnBinding,
} from "./selectionAdapter";

afterEach(() => vi.unstubAllGlobals());

test("preserves the host return projection and its view metadata", async () => {
  const returnView = {
    originatingRoute: "/coverage",
    screenId: "screen",
    listId: "list",
    rowOrder: ["D", "A"],
    selectedRows: ["D"],
    focusColumn: "issuer.name",
    focusTarget: { role: "row", rowId: "D" },
    scrollPosition: { anchorRowKey: "D", anchorOffsetPx: -5 },
  };
  const metadata = { viewLabel: "Desk", viewChanged: true };
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json({ returnView, ...metadata }))),
  );
  expect(await returnToSelection("opaque")).toEqual({ ...returnView, ...metadata });
});

test("O-10 refuses unsaved view creation locally", () => {
  const fetch = vi.spyOn(globalThis, "fetch");
  expect(() =>
    createFromSavedView({ sourceRef: "view", operationId: "op", memberChoices: [] }),
  ).toThrow("Save this view before creating a selection.");
  expect(fetch).not.toHaveBeenCalled();
  fetch.mockRestore();
});

test("O-32 and O-44 keep the starter independent and suppress refusal details", () => {
  expect(turnBinding(undefined, "starter")).toEqual({ starterHandle: "starter" });
  const pair = { selectionRef: "opaque", selectionVersion: 2 };
  expect(turnBinding(pair, "starter")).toEqual({ ...pair, starterHandle: "starter" });
  const failure = { status: 400, error: "invalid_request", message: "rejected issuer" };
  expect(selectionMessage(failure)).toBe("Couldn’t send");
  const message = "Choose a different starting point";
  expect(selectionMessage({ ...failure, message })).toBe(message);
  expect(refusedPoll('{"state":"refused","id":19,"message":"rejected issuer"}')).toEqual({
    id: 19,
    state: "refused",
    message: "Couldn’t send",
  });
});

test("refusedPoll rejects non-integer IDs, logs malformed JSON, and selectionReturnPath keeps screenId", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const fetchMock = vi.spyOn(globalThis, "fetch");
  try {
    expect(refusedPoll('{"state":"refused","id":1.5}')).toBeUndefined();
    expect(refusedPoll('{"state":"refused"}', Number.NaN)).toBeUndefined();
    expect(refusedPoll('{"state":"refused","id":0}')).toBeUndefined();
    expect(refusedPoll("{bad json")).toBeUndefined();
    expect(warn).toHaveBeenCalledWith(
      "Ignoring malformed refusal event payload",
      expect.any(SyntaxError),
    );

    fetchMock.mockImplementation((url) => {
      expect(url).toBe("/connected/iq/selections/return");
      return Promise.resolve(
        Response.json({ returnView: { originatingRoute: "/coverage", screenId: "scr_42" } }),
      );
    });
    expect(await selectionReturnPath("opaque")).toBe("/coverage?view=scr_42");
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        Response.json({
          returnView: { originatingRoute: "/coverage?lens=screener", screenId: "scr_42" },
        }),
      ),
    );
    expect(await selectionReturnPath("opaque")).toBe("/coverage?lens=screener&view=scr_42");
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        Response.json({
          returnView: { originatingRoute: "/coverage?view=existing", screenId: "scr_42" },
        }),
      ),
    );
    expect(await selectionReturnPath("opaque")).toBe("/coverage?view=existing");
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        Response.json({ returnView: { originatingRoute: "/coverage", screenId: "bad id!" } }),
      ),
    );
    expect(await selectionReturnPath("opaque")).toBe("/coverage");
  } finally {
    warn.mockRestore();
    fetchMock.mockRestore();
  }
});
