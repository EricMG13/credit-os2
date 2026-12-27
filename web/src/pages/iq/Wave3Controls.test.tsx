import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { CommandPalette } from "../../clean-sheet/CommandPalette";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  jsonReply,
  makeSession,
  mockFetch,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";
import type { WorkspaceFlagsReply } from "./selectionTypes";

installIqTestCleanup();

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
  catalogAlternatives: [
    {
      id: "sol",
      label: "Sol High",
      vendor: "OpenAI",
      route: "via Copilot",
      disabledReason: "Admin approval required",
    },
    {
      id: "opus",
      label: "Opus High",
      vendor: "Anthropic",
      route: "via Copilot",
      disabledReason: "Unavailable on this connection",
    },
  ],
};

const empty = { sessions: [], starters: [], notes: [], chains: [], drafts: [], queries: [] };
const flush = <T,>(perform: () => T) => act(async () => Promise.resolve(perform()));
const mount = (page: Parameters<typeof render>[0]) => flush(() => render(page));
const strip = () => within(screen.getByRole("tablist", { name: "Research Notes modes" }));
const tab = (name: string) => strip().getByRole("tab", { name });
const focusTab = (name: string) =>
  flush(() => {
    tab(name).focus();
  });
const keyPress = (target: HTMLElement, key: string, code = key) =>
  flush(() => {
    fireEvent.keyDown(target, { key, code });
    fireEvent.keyUp(target, { key, code });
  });

test("the preview adds Model to keyboard traversal and rolls back from that mode to Ask", async () => {
  mockFetch(() => jsonReply(empty));
  const { rerender } = await mount(<IqChat flags={flags} />);
  expect(strip().getAllByRole("tab")).toEqual(
    ["Ask", "Note", "Compare", "Model", "Published"].map(tab),
  );
  expect(
    within(screen.getByRole("region", { name: "Composer" })).getByRole("button", {
      name: "Luna · Extra high",
    }),
  ).toBeVisible();

  await focusTab("Ask");
  for (const [key, name] of [
    ["ArrowRight", "Note"],
    ["ArrowRight", "Compare"],
    ["ArrowRight", "Model"],
    ["End", "Published"],
    ["Home", "Ask"],
    ["End", "Published"],
    ["ArrowLeft", "Model"],
  ] as const) {
    await keyPress(document.activeElement as HTMLElement, key);
    expect(tab(name)).toHaveFocus();
  }
  await keyPress(tab("Model"), "Enter");
  expect(tab("Model")).toHaveAttribute("aria-selected", "true");
  const model = within(screen.getByRole("tabpanel", { name: "Model" }));
  expect(model.getByRole("heading", { name: "Model & reasoning controls" })).toBeVisible();
  for (const text of ["GPT-6 Luna", "OpenAI via Copilot · Extra high thinking", "Active"]) {
    expect(model.getByText(text)).toBeVisible();
  }
  for (const [group, label] of [
    ["Requires admin approval", "Sol High"],
    ["Unavailable on this connection", "Opus High"],
  ]) {
    const option = within(model.getByRole("list", { name: group })).getByRole("button", {
      name: label,
    });
    expect(option).toBeDisabled();
    expect(option).toHaveAttribute("aria-disabled", "true");
  }
  expect(
    model.getByText(/linked conversation.*explicitly selected and authorized context/i),
  ).toBeVisible();
  expect(
    vi.mocked(fetch).mock.calls.every(([, init]) => !init?.method || init.method === "GET"),
  ).toBe(true);

  await flush(() => {
    rerender(<IqChat flags={{ ...flags, workspacePreview: false }} />);
  });
  expect(strip().getAllByRole("tab")).toEqual(["Ask", "Note", "Compare", "Published"].map(tab));
  expect(tab("Ask")).toHaveAttribute("aria-selected", "true");
  expect(screen.queryByRole("button", { name: "Luna · Extra high" })).not.toBeInTheDocument();
});

test("preview Compare explains the hold and does not show a cohort or matrix", async () => {
  mockFetch(() => jsonReply(empty));
  await mount(<IqChat flags={flags} />);
  await focusTab("Compare");
  await keyPress(tab("Compare"), " ", "Space");
  expect(tab("Compare")).toHaveAttribute("aria-selected", "true");
  const compare = within(screen.getByRole("tabpanel", { name: "Compare" }));
  expect(
    await compare.findByText(/side-by-side cross-issuer.*held for a later wave/i),
  ).toBeVisible();
  expect(compare.getByText(/no IQ cohort statistics are calculated or shown here/i)).toBeVisible();
  expect(compare.queryByRole("table")).not.toBeInTheDocument();
  expect(compare.queryByText(/cohort median/i)).not.toBeInTheDocument();
});

const covenant = {
  id: "q",
  label: "Example Q Covenant Watch",
  group: "Actions",
  href: "/iq?mode=note&noteId=2",
} as const;
const credit = {
  id: "p",
  label: "Example P Credit Note",
  group: "Actions",
  href: "/iq?mode=note&noteId=1",
} as const;
const school = {
  id: "school",
  label: "Accredited School",
  group: "Destinations",
  href: "/school",
} as const;
const scorecard = {
  id: "scorecard",
  label: "Credit Scorecard",
  group: "Coverage",
  href: "/coverage?view=scorecard",
} as const;

test.each([
  { query: "Example P", items: [covenant], match: undefined },
  { query: "Example P", items: [covenant, credit], match: credit },
  { query: "Cred Sc", items: [school, scorecard], match: scorecard },
])(
  "multi-token query $query requires word prefixes ($items.length candidates)",
  async ({ query, items, match }) => {
    const select = vi.fn();
    await mount(<CommandPalette open onClose={vi.fn()} onSelect={select} items={items} />);
    const input = screen.getByRole("combobox");
    await flush(() => fireEvent.change(input, { target: { value: query } }));
    expect(screen.queryAllByRole("option")).toEqual(
      match ? [screen.getByRole("option", { name: new RegExp(match.label, "u") })] : [],
    );
    await keyPress(input, "Enter");
    if (match) expect(select).toHaveBeenCalledExactlyOnceWith(match);
    else expect(select).not.toHaveBeenCalled();
  },
);

test.each([
  ["Search sources & f", "Search sources & filings"],
  ["sources & f", "Search sources & filings"],
  ["Marks & Sp", "Marks & Spencer Group"],
  ["S&P G", "S&P Global"],
  ["T-Mobile U", "T-Mobile US Inc"],
] as const)("punctuated query %s finds and opens %s", async (query, label) => {
  const match = { id: "match", label, group: "Actions", href: "/iq" } as const;
  const substringOnly = { ...match, id: "substring", label: "Search resources & filings" };
  const select = vi.fn();
  await mount(
    <CommandPalette open onClose={vi.fn()} onSelect={select} items={[substringOnly, match]} />,
  );
  const input = screen.getByRole("combobox");
  await flush(() => fireEvent.change(input, { target: { value: query } }));
  expect(screen.getByRole("option")).toHaveTextContent(label);
  await keyPress(input, "Enter");
  expect(select).toHaveBeenCalledExactlyOnceWith(match);
});

test("palette tiers preserve group order, equal-rank order, and single-token substring recall", async () => {
  await mount(
    <CommandPalette
      open
      onClose={vi.fn()}
      items={[
        { label: "NonéxampleX", detail: "Repay" },
        { label: "Borrowing terms", keywords: "Éxample · Pledge" },
        { label: "Watch Éxample P" },
        { label: "Éxample P second" },
        { label: "Éxample-deck · Pledge" },
        { label: "Éxample P first" },
        { label: "Éxample P" },
        { label: "Another group", group: "Destinations" as const, detail: "Éxample, Pledge" },
        { label: "Unrelated watch" },
      ].map((item) => ({ id: item.label, href: "/iq", group: "Actions" as const, ...item }))}
    />,
  );
  await flush(() =>
    fireEvent.change(screen.getByRole("combobox"), { target: { value: " Éxample P " } }),
  );
  expect(screen.getAllByRole("option")).toEqual(
    [
      /^Another group/,
      /^Éxample P, Actions$/,
      /^Éxample P second/,
      /^Éxample P first/,
      /^Watch Éxample P/,
      /^Éxample-deck · Pledge/,
      /^Borrowing terms/,
    ].map((name) => screen.getByRole("option", { name })),
  );
  await flush(() =>
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "éxamplex" } }),
  );
  expect(screen.getByRole("option", { name: /^NonéxampleX/ })).toBeVisible();
});

test("the compact rail gives all four actions tooltips and 40px targets", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(min-width: 1280px)",
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  mockFetch((url) => {
    if (urlOf(url).includes("/events")) return pendingResponse();
    return jsonReply(
      urlOf(url).endsWith(TEST_SID) ? makeSession({ title: "North review" }) : empty,
    );
  });
  await mount(<IqChat flags={flags} sessionId={TEST_SID} />);
  const nav = screen.getByRole("navigation", { name: "Chat sessions" });
  expect(nav.parentElement).toHaveAttribute("data-compact", "true");
  expect(nav.parentElement?.parentElement?.className).toContain(
    "[&>[data-iq-nav][data-compact]]:w-14",
  );
  for (const [role, name] of [
    ["button", "Expand research navigation"],
    ["link", "New research"],
    ["button", "Search research"],
    ["link", "North review"],
  ] as const) {
    const item = within(nav).getByRole(role, { name });
    expect(item).toHaveAttribute("title", name);
    expect(item).toHaveClass("size-10");
  }
});

test("an opaque linked arrival explains independent selection without naming issuers", async () => {
  mockFetch((url) =>
    urlOf(url).endsWith("/resolve")
      ? jsonReply({
          selectionRef: "opaque",
          selectionVersion: 1,
          outcome: "needsIndependentSelection",
          summary: { members: [{ displayName: "Confidential Issuer" }] },
        })
      : jsonReply(empty),
  );
  const { container } = await mount(<IqChat flags={flags} selectionRef="opaque" />);
  const choose = await screen.findByRole("button", { name: "Choose an independent selection" });
  expect(choose.previousElementSibling).toHaveTextContent(
    "Returned from a linked view. Choose the issuers to work with in IQ.",
  );
  expect(container).not.toHaveTextContent("Confidential Issuer");
});
