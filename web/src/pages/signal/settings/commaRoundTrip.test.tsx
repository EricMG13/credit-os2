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

async function issuerEdit(
  change: (alias: HTMLInputElement, write: ReturnType<typeof actionsOf>["write"]) => void,
) {
  const { write, actions } = actionsOf();
  render(
    <SignalActionsContext.Provider value={actions}>
      <IssuersSection issuers={[ISSUER]} filings={null} admin={false} />
    </SignalActionsContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
  change(await screen.findByRole("textbox", { name: /Aliases/ }), write);
  fireEvent.click(screen.getByRole("button", { name: "Save issuer" }));
  return sent(write);
}

async function topicEdit(
  change: (keywords: HTMLInputElement, write: ReturnType<typeof actionsOf>["write"]) => void,
) {
  const { write, actions } = actionsOf();
  render(
    <SignalActionsContext.Provider value={actions}>
      <TopicsSection topics={[TOPIC]} writer />
    </SignalActionsContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Edit: Law firms" }));
  change(await screen.findByRole("textbox", { name: /Keywords/ }), write);
  fireEvent.click(screen.getByRole("button", { name: "Save topic" }));
  return sent(write);
}

function expectBlockedDraft(
  box: HTMLInputElement,
  saveLabel: string,
  write: ReturnType<typeof actionsOf>["write"],
  drafts: readonly string[],
) {
  const form = box.closest("form");
  if (form === null) throw new Error("expected form");
  const onSubmit = vi.fn();
  form.addEventListener("submit", onSubmit);
  try {
    for (const bad of drafts) {
      box.focus();
      fireEvent.change(box, { target: { value: bad } });
      const allowed = fireEvent.keyDown(box, { key: "Enter", code: "Enter" });
      if (allowed) fireEvent.submit(form);
      expect(allowed).toBe(false);
      expect(onSubmit).not.toHaveBeenCalled();
      expect(write).not.toHaveBeenCalled();
      expect(box).toHaveValue(bad);
      expect(box).toHaveFocus();
      expect(screen.getByText("Enter a letter or number, or clear this field.")).toBeVisible();
    }
    fireEvent.click(screen.getByRole("button", { name: saveLabel }));
    expect(write).not.toHaveBeenCalled();
    expect(box).toHaveFocus();
    fireEvent.change(box, { target: { value: "" } });
  } finally {
    form.removeEventListener("submit", onSubmit);
  }
}

describe("comma values survive sibling edits verbatim (B05-09, SIGNAL-Q-020)", () => {
  it("posts an issuer's aliases as stored when only the name is changed", async () => {
    const body = await issuerEdit(() => {
      fireEvent.change(screen.getByRole("textbox", { name: /Name/ }), {
        target: { value: "Gamma Corporation" },
      });
    });
    expect(body["name"]).toBe("Gamma Corporation");
    expect(body["aliases"]).toEqual(["Acme, Inc.", "ACME"]);
  });

  it("preserves comma-bearing aliases verbatim across sibling edits", async () => {
    const body = await issuerEdit((box) => {
      fireEvent.click(screen.getByRole("button", { name: "Remove ACME" }));
      fireEvent.change(box, { target: { value: "Acme Co" } });
      fireEvent.click(screen.getByRole("button", { name: "Add alias" }));
      fireEvent.change(box, { target: { value: "Boston, LLC" } });
      fireEvent.keyDown(box, { key: "Enter" });
    });
    expect(body["aliases"]).toEqual(["Acme, Inc.", "Acme Co", "Boston, LLC"]);
  });

  it("posts a topic's keywords as stored when only the name is changed", async () => {
    const body = await topicEdit(() => {
      fireEvent.change(screen.getByRole("textbox", { name: /Name/ }), {
        target: { value: "Law firms 2" },
      });
    });
    expect(body["keywords"]).toEqual(["Smith, Jones & Co"]);
  });

  it("preserves comma-bearing keywords verbatim when adding a sibling entry", async () => {
    const body = await topicEdit((box) => {
      fireEvent.change(box, { target: { value: "Chapter 11, DIP" } });
      fireEvent.click(screen.getByRole("button", { name: "Add keyword" }));
      fireEvent.change(box, { target: { value: "restructuring" } });
      fireEvent.keyDown(box, { key: "Enter" });
    });
    expect(body["keywords"]).toEqual(["Smith, Jones & Co", "Chapter 11, DIP", "restructuring"]);
  });

  it("removes a comma-bearing entry cleanly via its accessible Remove button", async () => {
    const body = await issuerEdit(() => {
      fireEvent.click(screen.getByRole("button", { name: "Remove Acme, Inc." }));
    });
    expect(body["aliases"]).toEqual(["ACME"]);
  });

  it("renders duplicate server aliases without key warnings and removes by index", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const { write, actions } = actionsOf();
      render(
        <SignalActionsContext.Provider value={actions}>
          <IssuersSection
            issuers={[{ ...ISSUER, aliases: ["ACME", "ACME"] }]}
            filings={null}
            admin={false}
          />
        </SignalActionsContext.Provider>,
      );
      fireEvent.click(screen.getByRole("button", { name: "Edit: Gamma Corp" }));
      const removeButtons = await screen.findAllByRole("button", { name: "Remove ACME" });
      expect(removeButtons).toHaveLength(2);
      const [first] = removeButtons;
      if (first === undefined) throw new Error("expected remove button");
      fireEvent.click(first);
      fireEvent.click(screen.getByRole("button", { name: "Save issuer" }));
      const body = await sent(write);
      expect(body["aliases"]).toEqual(["ACME"]);
      const keyErrors = errorSpy.mock.calls.filter((call) =>
        call.some((arg) => String(arg).includes("same key")),
      );
      expect(keyErrors).toEqual([]);
    } finally {
      errorSpy.mockRestore();
    }
  });

  it("blocks Enter submit and Save on invalid alias drafts (disabled ink token)", async () => {
    const body = await issuerEdit((box, write) => {
      const removeButton = screen.getByRole("button", { name: "Remove ACME" });
      expect(removeButton).toHaveClass("disabled:text-text-disabled");
      expect(removeButton).not.toHaveClass("disabled:opacity-50");
      fireEvent.change(box, { target: { value: " , " } });
      expect(screen.getByRole("button", { name: "Add alias" })).toBeDisabled();
      fireEvent.change(screen.getByRole("textbox", { name: /Name/ }), {
        target: { value: "Gamma 2" },
      });
      expectBlockedDraft(box, "Save issuer", write, [" , ", "---", "&"]);
    });
    expect(body["name"]).toBe("Gamma 2");
    expect(body["aliases"]).toEqual(["Acme, Inc.", "ACME"]);
  });

  it("blocks Enter submit and Save on invalid topic keyword draft", async () => {
    const body = await topicEdit((box, write) => {
      expectBlockedDraft(box, "Save topic", write, ["---"]);
    });
    expect(body["keywords"]).toEqual(["Smith, Jones & Co"]);
  });
});
