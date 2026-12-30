import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { SkillItem, TopicsReply } from "./apiV2";
import { CommandMenus } from "./CommandMenus";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

const XQ = { key: "id:xq", name: "Example Q", asOf: "2026-10-15", hasRun: true };
const R = { status: "ready" as const, items: [] };
const M = { available: false, reason: "market_topics_disabled", items: [] };
const tp = (o: Partial<TopicsReply> = {}): TopicsReply =>
  Object.assign({ issuers: [], watchlists: [], sectors: R, industries: R, markets: M }, o);
const sk = (id: string, stage: number, name: string, o?: Partial<SkillItem>): SkillItem => ({
  id,
  stage,
  name,
  blurb: "R.",
  mode: "read",
  topicScope: "one",
  requiresEvidenceCheck: true,
  viewFirstPoints: ["d"],
  available: true,
  slice: 2,
  unavailableReason: null,
  ...o,
});
const ch = (b: HTMLElement, value: string) => fireEvent.change(b, { target: { value } });
const kd = (b: HTMLElement, key: string, o?: object) => fireEvent.keyDown(b, { key, ...o });
const opt = (r: RegExp, c: HTMLElement) => within(c).getByRole("option", { name: r });
const clickBtn = (n: string) => fireEvent.click(screen.getByRole("button", { name: n }));
const rm = (n: string) => screen.queryByRole("button", { name: `Remove ${n}` });
const actEl = (b: HTMLElement) =>
  document.getElementById(b.getAttribute("aria-activedescendant") ?? "");
const openMenu = async (b: HTMLElement, v: string, name?: string) => {
  ch(b, v);
  return screen.findByRole("listbox", name ? { name } : undefined);
};
const waitSent = (s: H.IqMsgBody[], b: H.IqMsgBody[]) =>
  waitFor(() => {
    expect(s).toEqual(
      b.map((body) => ({
        ...body,
        operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
      })),
    );
  });
type MenuFn = (u: string) => Promise<Response>;
async function openChat(onMenu: MenuFn, sent: H.IqMsgBody[], s = H.makeSession()) {
  H.mockFetch((i, init) => {
    const u = H.urlOf(i);
    if (u === `/connected/iq/sessions/${H.TEST_SID}`) return H.jsonReply(s);
    if (/^\/connected\/iq\/(topics|skills)/.test(u)) return onMenu(u);
    if (u !== `/connected/iq/sessions/${H.TEST_SID}/messages`) return H.pendingResponse();
    sent.push(H.parseMsgBody(init));
    return H.jsonReply({ rev: 2, messageId: 10, lastSeq: 3 }, 202);
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  return screen.findByRole("textbox");
}
H.installIqTestCleanup();

describe("CommandMenus (2-7d)", () => {
  it("debounces a mid-sentence lookup and passes only the trigger range to onPick", async () => {
    const request = vi.fn((input: RequestInfo | URL) => {
      expect(H.urlOf(input)).toBe("/connected/iq/topics?q=ExP");
      return H.jsonReply(tp({ issuers: [XQ] }));
    });
    H.mockFetch(request);
    const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
    vi.useFakeTimers();
    try {
      const onPick = vi.fn();
      const props = { listId: "matches", pickedTopics: [], pickedSkills: [], onPick };
      const text = "Compare @ExPample on leverage";
      const onRemove = vi.fn();
      const menu = (cursorPos: number) => (
        <CommandMenus {...props} text={text} cursorPos={cursorPos} onRemove={onRemove} />
      );
      const { rerender } = render(menu(10));
      await advance(149);
      expect(request).not.toHaveBeenCalled();
      rerender(menu(12));
      await advance(149);
      expect(request).not.toHaveBeenCalled();
      await advance(1);
      expect(request).toHaveBeenCalledOnce();
      fireEvent.click(screen.getByRole("option", { name: /Example Q/ }));
      expect(onPick).toHaveBeenCalledExactlyOnceWith(
        { key: XQ.key, name: XQ.name, asOf: XQ.asOf },
        8,
        17,
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it("1a-1, 7-4a, 7-4b, 7-4e: menus, skills, topics, keyboard, IME & send", async () => {
    const sent: H.IqMsgBody[] = [];
    const skills = [
      sk("set", 0, "Set Up Issuer"),
      sk("ear", 3, "Earnings Refresh"),
      sk("bull", 3, "Bull And Bear", { available: false, slice: 3 }),
      sk("chk", 4, "Check Numbers", { available: false, unavailableReason: "Sign-off off" }),
    ];
    const reply = tp({
      issuers: [
        { key: "id:xp", name: "Example P", asOf: "2026-09-30", hasRun: true, aliases: ["ExCo"] },
        XQ,
        { key: "id:xz", name: "Example Z", asOf: null, hasRun: false },
      ],
      watchlists: [{ key: "watchlist:core", name: "Core Credit", count: 4 }],
      sectors: { status: "ready", items: [{ key: "sector:Telecoms", name: "Telecoms" }] },
      industries: { status: "ready", items: [{ key: "industry:Media", name: "Media" }] },
    });
    const onMenu = vi.fn((u: string) => H.jsonReply(u.includes("/skills") ? { skills } : reply));
    const box = await openChat(onMenu, sent);
    for (const r of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const)
      for (const el of screen.queryAllByRole(r))
        expect(el).not.toHaveAccessibleName(/stage|idea|issuer|publish|view first/i);
    for (const v of ["What is leverage?", "Contact email@example.com on 2026/09/30"]) ch(box, v);
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(onMenu).not.toHaveBeenCalled();
    expect(await openMenu(box, "/", "Stage skills")).toHaveTextContent(/\/0 Setup.*\/3.*\/4/);
    expect(onMenu).toHaveBeenCalledWith("/connected/iq/skills?q=");
    const sList = await openMenu(box, "/3 ear", "Stage skills");
    expect(onMenu).toHaveBeenCalledWith("/connected/iq/skills?stage=3&q=ear");
    expect(opt(/Bull And Bear/, sList)).toHaveAttribute("aria-disabled", "true");
    expect(sList).toHaveTextContent(/Slice 3.*Sign-off off/);
    fireEvent.click(opt(/Bull And Bear/, sList));
    expect(rm("Bull And Bear")).toBeNull();
    fireEvent.click(opt(/Earnings Refresh/, sList));
    expect(box).toHaveValue("");
    clickBtn("Remove Earnings Refresh");
    expect(rm("Earnings Refresh")).toBeNull();
    const tList = await openMenu(box, "Compare @ExCo", "Matching topics");
    expect(tList).toHaveTextContent(/Issuers.*Watchlists.*Sectors.*Industries.*Markets/);
    expect(within(tList).getByText("No run")).toBeVisible();
    expect(opt(/Market topics are switched off/, tList)).toHaveAttribute("aria-disabled", "true");
    expect(box).toHaveAttribute("aria-expanded", "true");
    expect(box).toHaveAttribute("aria-autocomplete", "list");
    expect(box).toHaveAttribute("aria-controls", tList.id);
    const id0 = box.getAttribute("aria-activedescendant") ?? "";
    expect(actEl(box)).toHaveTextContent(/Example P/);
    for (const k of ["Enter", "Escape"]) kd(box, k, { isComposing: true });
    kd(box, "Tab", { keyCode: 229 });
    expect(screen.getByRole("listbox")).toBeVisible();
    kd(box, "ArrowDown");
    expect(actEl(box)).toHaveTextContent(/Example Q/);
    kd(box, "ArrowUp");
    expect(box.getAttribute("aria-activedescendant")).toBe(id0);
    kd(box, "Tab");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(box).toHaveValue("Compare ");
    fireEvent.click(opt(/Example P/, await openMenu(box, "Compare @ExCo")));
    expect(screen.getAllByRole("button", { name: "Remove Example P" })).toHaveLength(1);
    fireEvent.click(opt(/Core/, await openMenu(box, "Compare @ExCo")));
    clickBtn("Remove Example P");
    await openMenu(box, "Compare @Ex");
    kd(box, "Escape");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(box).toHaveValue("Compare @Ex");
    ch(box, "Compare");
    for (const o of [{ isComposing: true }, { keyCode: 229 }]) kd(box, "Enter", o);
    expect(sent).toEqual([]);
    kd(box, "Enter");
    await waitSent(sent, [{ rev: 1, text: "Compare", topicIds: ["watchlist:core"] }]);
  });
  it("stale responses, 409 library/iq_unavailable, and Retry preserve chips", async () => {
    const [first, second] = [H.makeDeferred(), H.makeDeferred()];
    const sent: H.IqMsgBody[] = [];
    const sess = H.makeSession({
      lastSeq: 2,
      messages: [
        H.makeMessage({ id: 1, seq: 1, role: "analyst", body: "Prior" }),
        H.makeMessage({ id: 2, seq: 2, role: "assistant", body: "Part", state: "interrupted" }),
      ],
    });
    const err = (e: string, m: string) => H.jsonReply({ error: e, message: m }, 409);
    const onMenu2 = vi.fn<MenuFn>((u) => {
      const k = u.split("=")[1];
      if (k === "E" || k === "Ex") return (k === "E" ? first : second).promise;
      if (k === "Lib") return err("library_unavailable", "Lib off");
      return H.jsonReply(tp(k === "a" ? {} : { issuers: [XQ] }));
    });
    const box = await openChat(onMenu2, sent, sess);
    ch(box, "@E");
    await waitFor(() => {
      expect(onMenu2).toHaveBeenCalledWith("/connected/iq/topics?q=E");
    });
    ch(box, "@Ex");
    second.resolve(Response.json(tp({ issuers: [XQ] })));
    expect(await screen.findByRole("option", { name: /Example Q/ })).toBeVisible();
    first.resolve(Response.json(tp({ issuers: [{ ...XQ, key: "old", name: "Stale" }] })));
    await act(() => new Promise((r) => setTimeout(r, 0)));
    expect(screen.queryByText("Stale")).toBeNull();
    onMenu2.mockImplementationOnce(() => H.jsonReply({ message: "Access changed." }, 403));
    ch(box, "Draft");
    ch(box, "@Ex");
    expect(screen.queryByRole("option", { name: /Example Q/ })).toBeNull();
    expect(await screen.findByRole("alert")).toHaveTextContent("Access changed.");
    fireEvent.click(opt(/Example Q/, await openMenu(box, "Draft @Ready")));
    ch(box, "Draft @Lib");
    expect(within(await screen.findByRole("alert")).getByText("Lib off")).toBeVisible();
    ch(box, "@a");
    expect(await screen.findByText("No matching options")).toBeVisible();
    ch(box, "Draft ");
    clickBtn("Retry");
    await waitSent(sent, [{ rev: 1, text: "Prior" }]);
    expect(rm("Example Q")).toBeVisible();
    expect(box).toHaveValue("Draft ");
    cleanup();
    ch(await openChat(() => err("iq_unavailable", "IQ off"), sent), "Draft @Iq");
    expect(await screen.findByText("IQ is switched off on this service")).toBeVisible();
  });
});
