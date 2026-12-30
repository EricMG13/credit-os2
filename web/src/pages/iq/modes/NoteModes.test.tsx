import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { IqChat } from "../IqChat";
import { installIqTestCleanup, mockFetch, pendingResponse } from "../iqTestHelpers";

installIqTestCleanup();

it("keeps Ask available by default and preserves its draft across the other three modes", async () => {
  mockFetch(pendingResponse);
  render(<IqChat />);

  const list = within(screen.getByRole("tablist", { name: "Research Notes modes" }));
  const ask = list.getByRole("tab", { name: "Ask", selected: true });
  const askPanel = screen.getByRole("tabpanel", { name: "Ask" });
  expect(ask).toHaveAttribute("aria-controls", askPanel.id);
  const composer = within(askPanel).getByRole("textbox");
  fireEvent.change(composer, { target: { value: "What changed in liquidity?" } });
  expect(
    await within(askPanel).findByRole("heading", { name: "What are you researching?" }),
  ).toBeVisible();

  for (const [name, heading] of [
    ["Note", "Note editor"],
    ["Compare", "Issuer comparison"],
    ["Published", "Published notes"],
  ] as const) {
    const tab = list.getByRole("tab", { name });
    fireEvent.click(tab);
    const panel = screen.getByRole("tabpanel", { name });
    expect(tab).toHaveAttribute("aria-selected", "true");
    expect(tab).toHaveAttribute("aria-controls", panel.id);
    expect(await within(panel).findByRole("heading", { name: heading })).toBeVisible();
    expect(screen.queryByRole("tabpanel", { name: "Ask" })).toBeNull();
  }

  fireEvent.click(ask);
  const restored = within(screen.getByRole("tabpanel", { name: "Ask" })).getByRole("textbox");
  expect(restored).toBe(composer);
  expect(restored).toHaveValue("What changed in liquidity?");
});

it("returns to Ask when the active session changes", () => {
  mockFetch(pendingResponse);
  const { rerender } = render(<IqChat sessionId="s1" />);
  const list = within(screen.getByRole("tablist", { name: "Research Notes modes" }));

  fireEvent.click(list.getByRole("tab", { name: "Compare" }));
  rerender(<IqChat sessionId="s1" />);
  expect(list.getByRole("tab", { name: "Compare" })).toHaveAttribute("aria-selected", "true");

  rerender(<IqChat sessionId="s2" />);
  expect(list.getByRole("tab", { name: "Ask" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tabpanel", { name: "Ask" })).toBeInTheDocument();
});
