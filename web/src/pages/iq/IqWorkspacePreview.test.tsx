import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { IqChat } from "./IqChat";
import { jsonReply, mockFetch, urlOf } from "./iqTestHelpers";
import type { WorkspaceFlagsReply } from "./selectionTypes";

const flags: WorkspaceFlagsReply = {
  workspacePreview: true,
  previewSendEnabled: false,
  selectionWritesEnabled: false,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [],
};

test("private preview gates send and rolls back to current IQ", () => {
  mockFetch(() => jsonReply({ starters: [], sessions: [] }));
  const { rerender } = render(<IqChat flags={flags} />);
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(screen.getByRole("button", { name: flags.activeModel.label })).toBeVisible();
  rerender(<IqChat flags={{ ...flags, workspacePreview: false }} />);
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: flags.activeModel.label })).toBeNull();
});

test("O-04 resolves from the body and focuses the unavailable heading", async () => {
  mockFetch((url, init) => {
    if (!urlOf(url).includes("/selections/")) return jsonReply({ starters: [], sessions: [] });
    expect(urlOf(url)).toBe("/connected/iq/selections/resolve");
    expect(init?.body).toBe('{"selectionRef":"opaque"}');
    return jsonReply({ error: "not_found", message: "Not found." }, 404);
  });
  const { container } = render(<IqChat flags={flags} selectionRef="opaque" />);
  expect(await screen.findByRole("heading", { name: "Unavailable" })).toHaveFocus();
  expect(container.querySelector("h1 + a")).toHaveTextContent("Open research workspace");
});
