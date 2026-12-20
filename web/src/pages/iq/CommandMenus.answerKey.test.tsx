import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import type { SkillItem, TopicsReply } from "./apiV2";
import { CommandMenus } from "./CommandMenus";
import { IqChat } from "./IqChat";
import {
  installIqTestCleanup,
  type IqMsgBody,
  jsonReply,
  makeDeferred,
  makeMessage,
  makeSession,
  mockFetch,
  parseMsgBody,
  pendingResponse,
  TEST_SID,
  urlOf,
} from "./iqTestHelpers";

const FORBIDDEN = /stage|idea|issuer|publish|view first/i;

function makeTopics(over: Partial<TopicsReply> = {}): TopicsReply {
  return {
    issuers: [],
    watchlists: [],
    sectors: { status: "ready", items: [] },
    industries: { status: "ready", items: [] },
    markets: { available: false, reason: "market_topics_disabled", items: [] },
    ...over,
  };
}

function makeSkill(over: Partial<SkillItem> = {}): SkillItem {
  return {
    id: "earnings-refresh",
    stage: 3,
    name: "Earnings Refresh",
    blurb: "Refresh earnings view.",
    mode: "read",
    topicScope: "one",
    requiresEvidenceCheck: true,
    viewFirstPoints: ["direction", "what_would_change"],
    available: true,
    slice: 2,
    unavailableReason: null,
    ...over,
  };
}

async function openMenuChat(opts: {
  session?: SessionReply;
  onTopics?: (url: string) => Promise<Response>;
  onSkills?: (url: string) => Promise<Response>;
  onMessage?: (init?: RequestInit) => Promise<Response>;
  initialInput?: string;
}) {
  mockFetch((input, init) => {
    const url = urlOf(input);
    if (url === `/connected/iq/sessions/${TEST_SID}`) {
      return jsonReply(opts.session ?? makeSession());
    }
    if (url.startsWith("/connected/iq/topics") && opts.onTopics) return opts.onTopics(url);
    if (url.startsWith("/connected/iq/skills") && opts.onSkills) return opts.onSkills(url);
    if (url === `/connected/iq/sessions/${TEST_SID}/messages` && opts.onMessage) {
      return opts.onMessage(init);
    }
    return pendingResponse();
  });
  render(<IqChat sessionId={TEST_SID} />);
  const textbox = await screen.findByRole("textbox");
  if (opts.initialInput !== undefined) {
    fireEvent.change(textbox, { target: { value: opts.initialInput } });
  }
  return textbox;
}

installIqTestCleanup();

describe("CommandMenus (2-7d: 7-4a, 7-4b, 7-4e, 7-5a)", () => {
  it("1a-1 renders nothing extra and makes zero menu fetches before / or @", async () => {
    const calls: string[] = [];
    const textbox = await openMenuChat({
      onTopics: (url) => {
        calls.push(url);
        return jsonReply(makeTopics());
      },
      onSkills: (url) => {
        calls.push(url);
        return jsonReply({ skills: [] });
      },
    });
    expect(screen.queryByRole("listbox")).toBeNull();
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const) {
      for (const el of screen.queryAllByRole(role)) expect(el).not.toHaveAccessibleName(FORBIDDEN);
    }
    fireEvent.change(textbox, { target: { value: "What is leverage?" } });
    fireEvent.change(textbox, { target: { value: "Contact email@example.com on 2026/09/30" } });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(calls).toEqual([]);
  });

  it("7-4a renders /0-/6 grouped stage skills, disables unavailable items, and picks enabled skill", async () => {
    const skillQueries: string[] = [];
    const textbox = await openMenuChat({
      onSkills: (url) => {
        skillQueries.push(url);
        return jsonReply({
          skills: [
            makeSkill({ id: "set-up-issuer", stage: 0, name: "Set Up Issuer", blurb: "Draft." }),
            makeSkill({ id: "earnings-refresh", stage: 3, name: "Earnings Refresh" }),
            makeSkill({
              id: "bull-and-bear",
              stage: 3,
              name: "Bull And Bear",
              available: false,
              slice: 3,
              unavailableReason: "Sub-agent skills arrive in Slice 3.",
            }),
            makeSkill({
              id: "check-numbers",
              stage: 4,
              name: "Check Numbers",
              available: false,
              slice: 2,
              unavailableReason: "Sign-off is switched off.",
            }),
          ],
        });
      },
      initialInput: "/3 ear",
    });
    const listbox = await screen.findByRole("listbox", { name: "Stage skills" });
    expect(skillQueries).toEqual(["/connected/iq/skills?stage=3&q=ear"]);
    expect(within(listbox).getByText("Earnings Refresh")).toBeVisible();
    const disabledOpt = within(listbox).getByRole("option", { name: /Bull And Bear/ });
    expect(disabledOpt).toHaveAttribute("aria-disabled", "true");
    expect(within(listbox).getByText("Sub-agent skills arrive in Slice 3.")).toBeVisible();
    expect(within(listbox).getByText("Sign-off is switched off.")).toBeVisible();

    fireEvent.click(disabledOpt);
    expect(screen.queryByRole("button", { name: "Remove Bull And Bear" })).toBeNull();

    fireEvent.click(within(listbox).getByRole("option", { name: /Earnings Refresh/ }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(textbox).toHaveValue("");
    const removeBtn = screen.getByRole("button", { name: "Remove Earnings Refresh" });
    expect(removeBtn).toBeVisible();
    fireEvent.click(removeBtn);
    expect(screen.queryByRole("button", { name: "Remove Earnings Refresh" })).toBeNull();
  });

  it("7-4b renders @ grouped topics, No run badge, disabled Markets notice, and sends topicIds", async () => {
    const sent: IqMsgBody[] = [];
    const topicQueries: string[] = [];
    const textbox = await openMenuChat({
      onTopics: (url) => {
        topicQueries.push(url);
        return jsonReply(
          makeTopics({
            issuers: [
              {
                key: "id:xp",
                name: "Example P",
                asOf: "2026-09-30",
                hasRun: true,
                runLabel: "public",
                ticker: "EXMP",
                aliases: ["ExCo"],
              },
              {
                key: "id:xz",
                name: "Example Z",
                asOf: null,
                hasRun: false,
                badge: "No run",
                ticker: "EXZ",
              },
            ],
            watchlists: [{ key: "watchlist:core", name: "Core Credit", count: 4 }],
            sectors: {
              status: "ready",
              items: [{ key: "sector:Telecoms", name: "Telecoms", count: 8 }],
            },
            industries: {
              status: "ready",
              items: [{ key: "industry:Media", name: "Media", count: 3 }],
            },
          }),
        );
      },
      onMessage: (init) => {
        sent.push(parseMsgBody(init));
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
      },
      initialInput: "Compare @ExCo",
    });
    const listbox = await screen.findByRole("listbox", { name: "Matching topics" });
    expect(topicQueries).toEqual(["/connected/iq/topics?q=ExCo"]);
    expect(within(listbox).getByText("Issuers")).toBeVisible();
    expect(within(listbox).getByText("Watchlists")).toBeVisible();
    expect(within(listbox).getByText("Sectors")).toBeVisible();
    expect(within(listbox).getByText("Industries")).toBeVisible();
    expect(within(listbox).getByText("Markets")).toBeVisible();
    expect(within(listbox).getByText("2026-09-30")).toBeVisible();
    expect(within(listbox).getByText("No run")).toBeVisible();
    expect(
      within(listbox).getByRole("option", { name: /Market topics are switched off/ }),
    ).toHaveAttribute("aria-disabled", "true");

    fireEvent.click(within(listbox).getByRole("option", { name: /Example P/ }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(textbox).toHaveValue("Compare ");
    expect(screen.getByRole("button", { name: "Remove Example P" })).toBeVisible();

    fireEvent.change(textbox, { target: { value: "Compare @ExCo" } });
    fireEvent.click(
      within(await screen.findByRole("listbox", { name: "Matching topics" })).getByRole("option", {
        name: /Example P/,
      }),
    );
    expect(screen.getAllByRole("button", { name: "Remove Example P" })).toHaveLength(1);

    fireEvent.change(textbox, { target: { value: "Compare @ExCo" } });
    fireEvent.click(
      within(await screen.findByRole("listbox", { name: "Matching topics" })).getByRole("option", {
        name: /Core Credit/,
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove Example P" }));
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(sent).toHaveLength(1);
    });
    expect(sent[0]).toEqual({ rev: 1, text: "Compare", topicIds: ["watchlist:core"] });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Remove Core Credit" })).toBeNull();
    });
  });

  it("ignores stale out-of-order /topics responses when query changes", async () => {
    const first = makeDeferred();
    const second = makeDeferred();
    mockFetch((input) => {
      const url = urlOf(input);
      if (url === "/connected/iq/topics?q=E") return first.promise;
      if (url === "/connected/iq/topics?q=Ex") return second.promise;
      return pendingResponse();
    });
    const noop = () => undefined;
    const { rerender } = render(
      <CommandMenus
        listId="cmd-list"
        text="@E"
        pickedTopics={[]}
        pickedSkills={[]}
        onPickTopic={noop}
        onRemoveTopic={noop}
        onPickSkill={noop}
        onRemoveSkill={noop}
      />,
    );
    rerender(
      <CommandMenus
        listId="cmd-list"
        text="@Ex"
        pickedTopics={[]}
        pickedSkills={[]}
        onPickTopic={noop}
        onRemoveTopic={noop}
        onPickSkill={noop}
        onRemoveSkill={noop}
      />,
    );
    second.resolve(
      Response.json(
        makeTopics({
          issuers: [{ key: "id:xq", name: "Example Q", asOf: "2026-09-30", hasRun: true }],
        }),
      ),
    );
    expect(await screen.findByRole("option", { name: /Example Q/ })).toBeVisible();
    first.resolve(
      Response.json(
        makeTopics({
          issuers: [{ key: "id:old", name: "Stale Corp", asOf: "2025-01-01", hasRun: true }],
        }),
      ),
    );
    await act(async () => {
      await first.promise;
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    });
    expect(screen.queryByText("Stale Corp")).toBeNull();
    expect(screen.getByRole("option", { name: /Example Q/ })).toBeVisible();
  });

  it("draws failure.message in an alert on 409 library_unavailable without crashing", async () => {
    const message = "The library cannot be read right now.";
    const textbox = await openMenuChat({
      onTopics: () => jsonReply({ error: "library_unavailable", message }, 409),
      initialInput: "@Ex",
    });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(message)).toBeVisible();
    expect(screen.queryByRole("heading", { level: 1, name: "Page not found" })).toBeNull();
    expect(textbox).toBeVisible();
  });

  it("routes 409 iq_unavailable from /topics to IQ unavailable state in IqChat", async () => {
    await openMenuChat({
      onTopics: () => jsonReply({ error: "iq_unavailable", message: "IQ off" }, 409),
      initialInput: "@Ex",
    });
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
  });

  it("keeps picked chips and omits topicIds when retrying an interrupted turn", async () => {
    const sent: IqMsgBody[] = [];
    const sess = makeSession({
      lastSeq: 2,
      messages: [
        makeMessage({ id: 1, seq: 1, role: "analyst", body: "Prior prompt" }),
        makeMessage({
          id: 2,
          seq: 2,
          role: "assistant",
          body: "Partial",
          state: "interrupted",
        }),
      ],
    });
    const textbox = await openMenuChat({
      session: sess,
      onTopics: () =>
        jsonReply(
          makeTopics({
            issuers: [{ key: "id:xq", name: "Example Q", asOf: "2026-10-15", hasRun: true }],
          }),
        ),
      onMessage: (init) => {
        sent.push(parseMsgBody(init));
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 3 }, 202);
      },
      initialInput: "Draft @Ex",
    });
    fireEvent.click(await screen.findByRole("option", { name: /Example Q/ }));
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(screen.getAllByText("Prior prompt")).toHaveLength(2);
    });
    expect(sent).toEqual([{ rev: 1, text: "Prior prompt" }]);
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    expect(textbox).toHaveValue("Draft ");
  });

  it("7-4e A8 handles ArrowDown/ArrowUp, Enter/Tab pick, Escape close, and IME guards on menu and plain Enter", async () => {
    const onSend = vi.fn();
    const textbox = await openMenuChat({
      onTopics: () =>
        jsonReply(
          makeTopics({
            issuers: [
              { key: "id:xp", name: "Example P", asOf: "2026-09-30", hasRun: true },
              { key: "id:xq", name: "Example Q", asOf: "2026-10-15", hasRun: true },
            ],
          }),
        ),
      onMessage: (init) => {
        onSend(parseMsgBody(init));
        return jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
      },
      initialInput: "Compare @Ex",
    });

    const listbox = await screen.findByRole("listbox", { name: "Matching topics" });
    expect(textbox).toHaveAttribute("aria-expanded", "true");
    expect(textbox).toHaveAttribute("aria-autocomplete", "list");
    expect(textbox).toHaveAttribute("aria-controls", listbox.id);
    const firstActiveId = textbox.getAttribute("aria-activedescendant");
    expect(firstActiveId).toBeTruthy();
    expect(document.getElementById(firstActiveId ?? "")).toHaveTextContent(/Example P/);

    // IME composing blocks Enter, Tab, Escape while menu is open
    fireEvent.keyDown(textbox, { key: "Enter", isComposing: true });
    fireEvent.keyDown(textbox, { key: "Tab", keyCode: 229 });
    fireEvent.keyDown(textbox, { key: "Escape", isComposing: true });
    expect(screen.getByRole("listbox", { name: "Matching topics" })).toBeVisible();
    expect(onSend).not.toHaveBeenCalled();

    // ArrowDown -> Example Q, ArrowUp -> Example P, ArrowDown -> Example Q, Tab picks Example Q
    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    const secondActiveId = textbox.getAttribute("aria-activedescendant");
    expect(secondActiveId).not.toBe(firstActiveId);
    expect(document.getElementById(secondActiveId ?? "")).toHaveTextContent(/Example Q/);

    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox.getAttribute("aria-activedescendant")).toBe(firstActiveId);

    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    fireEvent.keyDown(textbox, { key: "Tab" });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    expect(onSend).not.toHaveBeenCalled();

    // Escape closes menu preserving raw text untouched (G-22)
    fireEvent.change(textbox, { target: { value: "Compare @Ex" } });
    await screen.findByRole("listbox", { name: "Matching topics" });
    fireEvent.keyDown(textbox, { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(textbox).toHaveValue("Compare @Ex");
    expect(textbox).toHaveAttribute("aria-expanded", "false");

    // Plain Enter during IME composition (both isComposing and keyCode 229) must NOT submit
    fireEvent.change(textbox, { target: { value: "Plain question" } });
    fireEvent.keyDown(textbox, { key: "Enter", isComposing: true });
    fireEvent.keyDown(textbox, { key: "Enter", keyCode: 229 });
    expect(onSend).not.toHaveBeenCalled();

    // Real plain Enter submits
    fireEvent.keyDown(textbox, { key: "Enter" });
    await waitFor(() => {
      expect(onSend).toHaveBeenCalledTimes(1);
    });
  });
});
