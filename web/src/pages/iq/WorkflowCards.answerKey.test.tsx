import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as V2 from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

type St = V2.ChainStepState;
const CID = "a".repeat(32);
const base = `/connected/iq/sessions/${H.TEST_SID}`;
const btn = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(btn(name));
const reg = (name: string) => screen.findByRole("region", { name });
const ch = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const jr = H.jsonReply;
const DL = `/start?issuer=id%3Axp&draft=${"b".repeat(32)}&purpose=lite_credit_assessment`;
const Z = { idx: 0, skillId: "s-0", topicKey: "id:xp", dependsOn: [], state: "ready" as const };
const S = (state: St = "ready", idx = 0) => ({ ...Z, idx, skillId: `s-${String(idx)}`, state });
const H0 = { planKey: "k".repeat(64), mode: "auto", thesisVersionId: 1 } as const;
const HD = { ...H0, evidenceOutcome: "use_run" as const };
const C0 = { ...HD, id: CID, sessionId: H.TEST_SID, state: "needs_you" as const };
const CHAIN: V2.ChainReply = { ...C0, rev: 2, steps: [S()] };
const PS = { ...S("queued"), skillId: "earnings-quality", stepHoldPercent: "16.0%" };
const PLAN: V2.ChainPlanReply = { ...HD, holdPercent: "48.0%", fitsBudget: true, steps: [PS] };
const E0 = { gaps: [], runFolder: null, runDigest: null, privateInput: false };
const E1 = { ...E0, offers: ["use_files", "draft_run"] as const };
const NO_RUN: V2.EvidenceReply = { ...E1, outcome: "use_files", label: "no run" };
const GAP = [{ field: "terms_version" as const, reason: "not_recorded_in_run" }];
const G0 = { ...E1, gaps: GAP, runFolder: "r" };
const GEV: V2.EvidenceReply = { ...G0, outcome: "use_run_with_gap", label: "gap" };
const SK0 = { stage: 3, blurb: "R", topicScope: "one", requiresEvidenceCheck: true } as const;
const SK1 = { ...SK0, viewFirstPoints: ["d"], available: true, slice: 2, unavailableReason: null };
const SK = (id: string): V2.SkillItem => ({ ...SK1, id, name: id, mode: "read" });
const R = { status: "ready" as const, items: [] };
const M = { available: false, reason: null, items: [] };
const ISS = [{ key: "id:xp", name: "Example P", asOf: null, hasRun: false }];
const TP: V2.TopicsReply = { issuers: ISS, watchlists: [], sectors: R, industries: R, markets: M };
const D0 = { sessionId: H.TEST_SID, issuerKey: "id:xp", issuerName: "Example P" };
const D1 = { ...D0, purpose: "lite_credit_assessment", label: "public" as const };
const dl = (i: number) => (i === 1 ? "//evil.example/start" : i === 2 ? "javascript:alert(1)" : DL);
const rid = (i: number) => `${String(i)}${"b".repeat(31)}`;
const VF0 = { direction: "Constructive", call: "Hold 1L", order_of_names: "Example P over Q" };
const VFV = { ...VF0, what_would_change: "Leverage > 5.0x" };
const NODES = { queued: 1, running: 1, blocked: 2, failed: 2, delivered: 1 };
const BDG = { percent: 100, state: "Stopped", cause: "x", since: "2026", remedy: "clear" };
const VF_REQ = { chainId: CID, thesisVersionId: 1, point: "direction", text: "Positive" };
const drift = { pinnedN: 1, latestN: 2, stale: true, label: "written against version 1" };
const ds = ["draft", "queued", "running", "stopped", "ready"] as const;
const ST = ["queued", "running", "needs_you", "blocked", "stopped", "failed", "ready"] as const;
const RDS = ds.map((state, i) => ({ ...D1, id: rid(i), state, deepLink: dl(i) }));
const SKS = [SK("earnings-quality", "read")];

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("7-1a..7-4d, M-2: P5, P2 A-3, D1021 view-first, A5 safe/unsafe deepLink", () => {
    const onAction = vi.fn();
    const { container, rerender } = render(
      <WorkflowCards
        plan={PLAN}
        chains={[{ ...CHAIN, state: "stopped", steps: ST.map(S), thesisDrift: drift }]}
        evidence={NO_RUN}
        runDrafts={RDS}
        viewFirstTarget={{ chainId: CID, missingPoints: Object.keys(VFV) as V2.ViewFirstPoint[] }}
        onAction={onAction}
      />,
    );
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    const t1 = [/48\.0%/, /16\.0%/, "written against version 1"];
    for (const x of [...t1, "Draft", "Queued", "Running", "Stopped", "Ready"])
      expect(screen.getAllByText(x)[0]).toBeVisible();
    const list = screen.getByRole("list", { name: "Chain progress" });
    for (const [n, k] of Object.entries(NODES))
      expect(list.querySelectorAll(`[data-node="${n}"]`)).toHaveLength(k);
    for (const w of ["Needs you", "Blocked", "Stopped", "Failed", "Ready"])
      expect(within(list).getByText(w)).toBeVisible();
    for (const b of ["Work from files (no run)", "Draft a new run", "Start", "Continue", "Re-run"])
      click(b);
    const lbls = ["Direction", "The call", "Order of names", "What would change the view"];
    for (const [i, value] of Object.values(VFV).entries()) {
      const el = screen.getByLabelText(lbls[i] ?? "");
      expect(el).toBeInstanceOf(HTMLInputElement);
      ch(el, value);
    }
    click("Save view-first");
    const links = screen.getAllByRole("link", { name: "Open Start run" });
    expect(links).toHaveLength(3);
    expect(links[0]).toHaveAttribute("href", DL);
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getAllByText("Start run link unavailable")).toHaveLength(2);
    expect(container.querySelector('a[href*="evil"],a[href^="javascript:"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
    const kinds = ["files", "draft", "start", "continue", "rerun", "vf"];
    expect(onAction.mock.calls.map(([a]) => (a as { kind: string }).kind)).toEqual(kinds);
    expect(onAction).toHaveBeenLastCalledWith({ kind: "vf", chainId: CID, values: VFV });
    rerender(<WorkflowCards evidence={GEV} onAction={onAction} />);
    expect(screen.getByText(/terms_version.*not_recorded_in_run/)).toBeVisible();
    click("Proceed with gap");
    expect(btn("Draft a new run")).toBeEnabled();
  });

  it("7-5c (M2), H-1, 7-3a, M-3, 7-2e: session, navigate(), vf, private & stop", async () => {
    const [bodies, vfCalls, contCalls] = [[], [], []] as [unknown[], unknown[], unknown[]];
    const ok = { rev: 2, messageId: 11, lastSeq: 2 };
    const w = { error: "private_figure_warning", matchedCount: 2, scanIncomplete: true };
    const e1 = { error: "view_first_required", missingPoints: ["direction"], chain: CHAIN };
    const e2 = { error: "label_would_rise", message: "Rise" };
    const e3 = { error: "stopped", cause: "monthly budget", message: "Stopped", chain: CHAIN };
    const rs = [[409, e1], [409, e2], [402, e3]] as const;
    const sess = vi.fn(() => jr({ id: H.TEST_SID, label: "public", rev: 1 }, 201));
    let follow = false;
    let view: ReturnType<typeof render> | null = null;
    const nav = vi.fn((p: string) => {
      const id = p.startsWith("/iq/s/") ? decodeURIComponent(p.slice(6)) : undefined;
      if (follow) view?.rerender(<IqChat sessionId={id} navigate={nav} />);
    });
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions") return sess();
      if (u === `${base}/messages`) {
        const p = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        bodies.push(p);
        return p.acknowledgePrivateWarning ? jr(ok, 202) : jr(w, 409);
      }
      if (u.startsWith("/connected/iq/skills")) return jr({ skills: SKS });
      if (u.startsWith("/connected/iq/topics")) return jr(TP);
      const chains = bodies.length >= 3 && !follow ? [CHAIN] : [];
      if (u === `${base}/chains`) return jr(init?.method === "POST" ? CHAIN : { chains });
      if (u === `${base}/run-drafts`) return jr({ drafts: [] });
      if (u === `${base}/chains/plan`) return jr(PLAN);
      if (u === "/connected/iq/budget") return jr(BDG);
      if (u === `${base}/view-first`) {
        vfCalls.push(H.parseRequestBody(init));
        return jr({ id: 99, point: "direction" }, 201);
      }
      if (u !== `${base}/chains/${CID}/continue`) return H.pendingResponse();
      contCalls.push(H.parseRequestBody(init));
      const hit = rs[contCalls.length - 1] ?? rs[2];
      return jr(hit[1], hit[0]);
    });
    view = render(<IqChat navigate={nav} />);
    const noWf = /stage|idea|issuer|publish|view first|evidence|run draft/i;
    for (const r of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const)
      for (const el of screen.queryAllByRole(r)) expect(el).not.toHaveAccessibleName(noWf);
    const msg = "Check EBITDA 42.75";
    H.sendChatPrompt(msg);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("42.75");
    expect(alert).toHaveTextContent(/2.*recent private files/i);
    expect(view.container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    expect(nav).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    click("Cancel");
    expect(screen.getByRole("textbox")).toHaveValue(msg);
    H.sendChatPrompt(msg);
    await screen.findByRole("alert");
    click("Send anyway");
    expect(await reg("Chain")).toBeVisible();
    expect(sess).toHaveBeenCalledTimes(1);
    expect(bodies).toHaveLength(3);
    expect(bodies[2]).toEqual({ rev: 1, text: msg, acknowledgePrivateWarning: true });
    follow = true;
    act(() => {
      nav("/iq");
    });
    for (const [q, r] of [["/", /earnings-quality/], ["@", /Example P/]] as const) {
      ch(screen.getByRole("textbox"), q);
      fireEvent.click(await screen.findByRole("option", { name: r }));
    }
    click("Plan workflow");
    expect(await reg("Workflow plan")).toBeVisible();
    expect(nav).toHaveBeenLastCalledWith(`/iq/s/${H.TEST_SID}`);
    expect(btn("Start")).toBeEnabled();
    click("Start");
    expect(await reg("Chain")).toBeVisible();
    click("Continue");
    ch(await screen.findByLabelText("Direction"), "Positive");
    click("Save view-first");
    expect(await screen.findByRole("button", { name: "Turn this chat private" })).toBeVisible();
    expect(btn("Start a separate chat")).toBeVisible();
    expect(vfCalls).toEqual([VF_REQ]);
    click("Turn this chat private");
    expect((await screen.findAllByText("An Admin can clear this"))[0]).toBeVisible();
    expect(contCalls).toHaveLength(3);
    expect(contCalls[2]).toEqual({ rev: 2, acceptPrivate: true });
    expect(view.container.textContent).not.toMatch(H.NO_SPEND_MONEY);
  });
});
