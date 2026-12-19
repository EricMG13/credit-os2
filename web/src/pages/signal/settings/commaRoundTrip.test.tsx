import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SignalActionsContext } from "../actions";
import type { SignalSettingsIssuer, SignalSettingsTopic } from "../slice";
import { IssuersSection } from "./IssuersSection";
import { TopicsSection } from "./TopicsSection";

const ISSUER = {
  id: "3",
  name: "Gamma Corp",
  aliases: ["Acme, Inc.", "ACME"],
  cik: null,
  libraryKey: "id:gamma",
  source: null,
  aiMatch: null,
} satisfies SignalSettingsIssuer;

const TOPIC = {
  id: "5",
  name: "Law firms",
  weekly: "",
  keywords: ["Smith, Jones & Co"],
  kinds: [],
} satisfies SignalSettingsTopic;

function actionsOf() {
  const write = vi.fn(() => Promise.resolve({ refusal: null, reply: {} }));
  return { write, actions: { write, reveal: vi.fn(), refresh: vi.fn() } };
}

async function sent(write: ReturnType<typeof actionsOf>["write"]) {
  await waitFor(() => {
    expect(write).toHaveBeenCalledTimes(1);
  });
  return (write.mock.calls[0] as unknown as [{ path: string; body: Record<string, unknown> }])[0]
    .body;
}

async function issuerEdit(change: (alias: HTMLInputElement) => void) {
  const { write, actions } = actionsOf();
  render(
    <SignalActionsContext.Provider value={actions}>
      <IssuersSection issuers={[ISSUER]} filings={null} admin={false} />
    </SignalActionsContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
  change(await screen.findByRole("textbox", { name: /Aliases/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save issuer" }));
  return sent(write);
}

async function topicEdit(change: (keywords: HTMLInputElement) => void) {
  const { write, actions } = actionsOf();
  render(
    <SignalActionsContext.Provider value={actions}>
      <TopicsSection topics={[TOPIC]} writer />
    </SignalActionsContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Edit: Law firms" }));
  change(await screen.findByRole("textbox", { name: /Keywords/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save topic" }));
  return sent(write);
}

describe("comma values survive an unchanged save (SIGNAL-Q-020)", () => {
  it("posts an issuer's aliases as stored when only the name is changed", async () => {
    const body = await issuerEdit(() => {
      fireEvent.change(screen.getByRole("textbox", { name: /Name/ }), {
        target: { value: "Gamma Corporation" },
      });
    });
    expect(body["name"]).toBe("Gamma Corporation");
    expect(body["aliases"]).toEqual(["Acme, Inc.", "ACME"]);
  });

  it("still parses an edited alias field by commas", async () => {
    const body = await issuerEdit((box) => {
      fireEvent.change(box, { target: { value: "Acme, Inc., ACME, Acme Co" } });
    });
    expect(body["aliases"]).toEqual(["Acme", "Inc.", "ACME", "Acme Co"]);
  });

  it("posts a topic's keywords as stored when only the name is changed", async () => {
    const body = await topicEdit(() => {
      fireEvent.change(screen.getByRole("textbox", { name: /Name/ }), {
        target: { value: "Law firms 2" },
      });
    });
    expect(body["keywords"]).toEqual(["Smith, Jones & Co"]);
  });

  it("still parses an edited keyword field by commas", async () => {
    const body = await topicEdit((box) => {
      fireEvent.change(box, { target: { value: "Smith, Jones" } });
    });
    expect(body["keywords"]).toEqual(["Smith", "Jones"]);
  });
});
