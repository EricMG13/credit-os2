import { expect, test, vi } from "vitest";
import {
  createFromSavedView,
  refusedPoll,
  selectionMessage,
  turnBinding,
} from "./selectionAdapter";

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
