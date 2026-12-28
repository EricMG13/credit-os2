import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
const E0 = { gaps: [], runFolder: null };
const E1 = { ...E0, offers: ["use_files", "draft_run"] as const };
const NO_RUN: V2.EvidenceReply = { ...E1, outcome: "use_files", label: "no run" };
const GAP = [{ field: "terms_version" as const, reason: "not_recorded_in_run" }];
const G0 = { ...E1, gaps: GAP, runFolder: "r" };
const GEV: V2.EvidenceReply = { ...G0, outcome: "use_run_with_gap", label: "gap" };
const SK0 = { stage: 3, blurb: "R", topicScope: "one", requiresEvidenceCheck: true } as const;
const SK1 = { ...SK0, viewFirstPoints: ["d"], available: true, slice: 2, unavailableReason: null };
const SKS: V2.SkillItem[] = [{ ...SK1, id: "eq", name: "eq", mode: "read" }];
const R = { status: "ready" as const, items: [] };
const M = { available: false, reason: null, items: [] };
const ISS = [{ key: "id:xp", name: "Example P", asOf: null, hasRun: false }];
const TP: V2.TopicsReply = { issuers: ISS, watchlists: [], sectors: R, industries: R, markets: M };
const D0 = { sessionId: H.TEST_SID, issuerName: "Example P" };
const D1 = {
  ...D0,
  issuerKey: "id:xp",
  purpose: "lite_credit_assessment",
  label: "public" as const,
};
const dl = (i: number) => (i === 2 ? "//evil.example/start" : i === 3 ? "javascript:alert(1)" : DL);
const rid = (i: number) => `${String(i)}${"b".repeat(31)}`;
const VF0 = { direction: "Constructive", call: "Hold 1L", order_of_names: "Example P over Q" };
const VFV = { ...VF0, what_would_change: "Leverage > 5.0x" };
const NODES = { queued: 1, running: 1, blocked: 2, failed: 2, delivered: 1 };
const BDG = { percent: 100, state: "Stopped", cause: "x", since: "2026", remedy: "clear" };
const VF_REQ = { chainId: CID, thesisVersionId: 1, point: "direction", text: "Positive" };
const drift = { pinnedN: 1, latestN: 2, stale: true, label: "written against version 1" };
const ds = ["draft", "queued", "draft", "queued", "running", "stopped", "ready"] as const;
const ST = ["queued", "running", "needs_you", "blocked", "stopped", "failed", "ready"] as const;
const RDS = ds.map((state, i) => ({
  ...D1,
  id: rid(i),
  state,
  ...(state === "ready"
    ? { purpose: "earnings_update", deepLink: DL.replace(D1.purpose, "earnings_update") }
    : { deepLink: dl(i) }),
}));

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("uses picked topic names in a plan with no run drafts", () => {
    const plan = { ...PLAN, steps: [{ ...PS, skillId: "earnings-refresh" }] };
    const topicNames = new Map([["id:xp", "Example P"]]);
    render(<WorkflowCards plan={plan} topicNames={topicNames} onAction={vi.fn()} />);
    const steps = screen.getByRole("list", { name: "Planned chain" });
    expect(within(steps).getByText("Earnings Refresh · Example P")).toBeVisible();
    expect(steps).not.toHaveTextContent("id:xp");
  });

  it.each([
    ["watchlist:" + "a".repeat(32), "Selected watchlist"],
    ["id:xp", "Selected issuer"],
    ["run:opaque", "Selected run"],
    ["file:123", "Selected file"],
    ["name:Example Z", "Example Z"],
  ])("uses a readable fallback for the plan topic %s", (topicKey, label) => {
    const plan = { ...PLAN, steps: [{ ...PS, topicKey }] };
    const { container } = render(<WorkflowCards plan={plan} onAction={vi.fn()} />);
    const steps = screen.getByRole("list", { name: "Planned chain" });
    expect(within(steps).getByText(`Earnings Quality · ${label}`)).toBeVisible();
    expect(container).not.toHaveTextContent(topicKey);
    for (const element of container.querySelectorAll("[aria-label]")) {
      expect(element).not.toHaveAccessibleName(topicKey);
    }
  });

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
    expect(screen.getAllByText("Lite credit assessment")).toHaveLength(RDS.length - 1);
    expect(screen.getByText("Earnings update")).toBeVisible();
    expect(screen.getByText("Earnings Quality · Example P")).toBeVisible();
    const planCard = screen.getByRole("region", { name: "Workflow plan" });
    expect(within(planCard).getByText("Earnings Quality: 16.0%")).toBeVisible();
    expect(container.textContent).not.toMatch(/id:xp|lite_credit_assessment|earnings_update/u);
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
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAttribute("href", DL);
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    const drafts = screen.getByRole("region", { name: "Run drafts" });
    const unavailable = within(drafts).getAllByText("Start run link unavailable");
    expect(unavailable).toHaveLength(5);
    for (const state of ["Running", "Stopped"]) {
      expect(within(drafts).getByText(state).closest("li")).toHaveTextContent(
        "Start run link unavailable",
      );
    }
    expect(container.querySelector('a[href*="evil"],a[href^="javascript:"]')).toBeNull();
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
    const kinds = ["files", "draft", "start", "continue", "rerun", "vf"];
    expect(onAction.mock.calls.map(([a]) => (a as { kind: string }).kind)).toEqual(kinds);
    expect(onAction).toHaveBeenLastCalledWith({ kind: "vf", chainId: CID, values: VFV });
    rerender(<WorkflowCards evidence={GEV} onAction={onAction} />);
    expect(screen.getByText("Terms version is not recorded in this run.")).toBeVisible();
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
    const sess = vi.fn(() => jr({ id: H.TEST_SID, label: "public", rev: 1 }, 201));
    let follow = true;
    let view: ReturnType<typeof render> | null = null;
    const nav = vi.fn((p: string) => {
      if (follow) view?.rerender(<IqChat sessionId={p.slice(6)} navigate={nav} />);
    });
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions" && init?.method === "POST") return sess();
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
      const n = contCalls.push(H.parseRequestBody(init));
      return n === 1 ? jr(e1, 409) : n === 2 ? jr(e2, 409) : jr(e3, 402);
    });
    view = render(<IqChat navigate={nav} />);
    const noWf = /stage|idea|issuer|publish|view first|evidence|run draft/i;
    for (const r of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const)
      for (const el of screen.queryAllByRole(r)) expect(el).not.toHaveAccessibleName(noWf);
    ch(screen.getByRole("textbox"), "/");
    fireEvent.click(await screen.findByRole("option", { name: /eq/ }));
    ch(screen.getByRole("textbox"), "@");
    fireEvent.click(await screen.findByRole("option", { name: /Example P/ }));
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
    follow = false;
    view.rerender(<IqChat key={2} navigate={nav} />);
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
    expect(sess).toHaveBeenCalledTimes(2);
    expect(bodies).toHaveLength(3);
    expect(bodies[2]).toEqual({
      rev: 1,
      text: msg,
      acknowledgePrivateWarning: true,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    });
    const [, initial, confirmed] = bodies as { operationId: string }[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
  });

  it("PM-6 & grammar: locks non-warning actions and renders singular 1 figure copy", () => {
    const onAction = vi.fn();
    const { rerender } = render(
      <WorkflowCards
        locked
        ready={{ mode: "auto", skills: SKS }}
        evidence={NO_RUN}
        plan={PLAN}
        chains={[{ ...CHAIN, thesisDrift: drift }]}
        viewFirstTarget={{ chainId: CID, missingPoints: ["direction"] }}
        privateWarning={{ matchedCount: 1, scanIncomplete: false }}
        onAction={onAction}
      />,
    );
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(
      "This message contains 1 figure that also appears in your private files.",
    );
    for (const b of [
      "Check evidence",
      "Plan workflow",
      "Draft a new run",
      "Work from files (no run)",
      "Start",
      "Re-run",
      "Continue",
      "Save view-first",
    ]) {
      expect(btn(b)).toBeDisabled();
    }
    expect(screen.getByRole("combobox", { name: "Chain mode" })).toBeDisabled();
    expect(btn("Send anyway")).toBeEnabled();
    expect(btn("Cancel")).toBeEnabled();
    rerender(
      <WorkflowCards
        privateWarning={{ matchedCount: 0, scanIncomplete: true }}
        onAction={onAction}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "This message may contain figures that also appear in your private files. " +
        "Only the most recent private files were checked.",
    );
  });

  it("PM-6: keeps workflow actions disabled and routes wf.priv safely with warn open", async () => {
    const msgs: unknown[] = [];
    const contCalls: unknown[] = [];
    const sess = H.makeSession({
      rev: 2,
      lastSeq: 3,
      messages: [
        H.makeMessage({ id: 1, seq: 1, role: "analyst", body: "Check debt" }),
        H.makeMessage({ id: 2, seq: 2, body: "Partial", state: "interrupted" }),
      ],
    });
    const warn = { error: "private_figure_warning", matchedCount: 1, scanIncomplete: false };
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === base) return jr(sess);
      if (u.startsWith("/connected/iq/skills")) return jr({ skills: SKS });
      if (u.startsWith("/connected/iq/topics")) return jr(TP);
      if (u === `${base}/chains`) return jr({ chains: [CHAIN] });
      if (u === `${base}/run-drafts`) return jr({ drafts: [] });
      if (u === `${base}/chains/plan`) return jr(PLAN);
      if (u === `${base}/messages`) {
        const body = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        msgs.push(body);
        return body.acknowledgePrivateWarning
          ? jr({ rev: 3, messageId: 9, lastSeq: 4 }, 202)
          : jr(warn, 409);
      }
      if (u === `${base}/chains/${CID}/continue`) {
        const n = contCalls.push(H.parseRequestBody(init));
        return n === 1
          ? jr({ error: "label_would_rise", message: "Rise" }, 409)
          : jr({ status: "running", messageId: 10, chain: { ...CHAIN, state: "running" } });
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    expect(await screen.findByRole("button", { name: "Continue" })).toBeEnabled();
    ch(screen.getByRole("textbox"), "/");
    fireEvent.click(await screen.findByRole("option", { name: /eq/ }));
    ch(screen.getByRole("textbox"), "@");
    fireEvent.click(await screen.findByRole("option", { name: /Example P/ }));
    click("Plan workflow");
    expect(await screen.findByRole("button", { name: "Start" })).toBeEnabled();
    click("Continue");
    expect(await screen.findByRole("button", { name: "Turn this chat private" })).toBeEnabled();
    click("Retry");
    expect(await screen.findByText(/1 figure that also appears/)).toBeVisible();
    expect(btn("Continue")).toBeDisabled();
    expect(btn("Start")).toBeDisabled();
    expect(btn("Send anyway")).toBeEnabled();
    expect(btn("Cancel")).toBeEnabled();
    click("Turn this chat private");
    await waitFor(() => {
      expect(contCalls).toHaveLength(2);
    });
    expect(contCalls[1]).toEqual({ rev: 2, acceptPrivate: true });
    expect(msgs).toHaveLength(1);
    click("Send anyway");
    await waitFor(() => {
      expect(msgs).toHaveLength(2);
    });
    expect(msgs[1]).toMatchObject({ text: "Check debt", acknowledgePrivateWarning: true });
  });

  it("PM-7: reloads session and updates Public badge on running continueChain", async () => {
    let gets = 0;
    const reloadGate = H.makeDeferred();
    const contCalls: unknown[] = [];
    const runningChain = { ...CHAIN, rev: 3, state: "running" as const };
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === base) {
        gets += 1;
        return gets === 1 ? jr(H.makeSession({ label: "public", rev: 1 })) : reloadGate.promise;
      }
      if (u.startsWith("/connected/iq/skills")) return jr({ skills: [] });
      if (u.startsWith("/connected/iq/topics")) return jr(TP);
      if (u === `${base}/chains`) return jr({ chains: [CHAIN] });
      if (u === `${base}/run-drafts`) return jr({ drafts: [] });
      if (u === `${base}/chains/${CID}/continue`) {
        const n = contCalls.push(H.parseRequestBody(init));
        return n === 1
          ? jr({ error: "label_would_rise", message: "Rise" }, 409)
          : jr({ status: "running", messageId: 99, chain: runningChain });
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("button", { name: "Continue" });
    expect(screen.getByText("Public")).toBeVisible();
    click("Continue");
    await screen.findByRole("button", { name: "Turn this chat private" });
    click("Turn this chat private");
    await waitFor(() => {
      expect(gets).toBe(2);
    });
    expect(contCalls[1]).toEqual({ rev: 2, acceptPrivate: true });
    expect(screen.getByText("Private")).toBeVisible();
    expect(screen.queryByText("Public")).toBeNull();
    reloadGate.resolve(
      Response.json(
        H.makeSession({
          label: "private",
          rev: 2,
          lastSeq: 2,
          messages: [H.makeMessage({ id: 99, seq: 2, state: "saved", draft: true })],
        }),
      ),
    );
    expect(await screen.findByRole("button", { name: "Stop" })).toBeEnabled();
  });

  it("L-4: updates chain card and shows Continue in a new chat on 413 will_not_fit", async () => {
    const stoppedChain = { ...CHAIN, rev: 3, state: "stopped" as const, steps: [S("stopped")] };
    H.mockFetch((input) => {
      const u = H.urlOf(input);
      if (u === base) return jr(H.makeSession());
      if (u.startsWith("/connected/iq/skills")) return jr({ skills: [] });
      if (u.startsWith("/connected/iq/topics")) return jr(TP);
      if (u === `${base}/chains`) return jr({ chains: [CHAIN] });
      if (u === `${base}/run-drafts`) return jr({ drafts: [] });
      if (u === `${base}/chains/${CID}/continue`) {
        return jr({ error: "will_not_fit", message: "Too long.", chain: stoppedChain }, 413);
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("button", { name: "Continue" });
    click("Continue");
    expect(await screen.findByRole("button", { name: "Continue in a new chat" })).toBeEnabled();
    const list = screen.getByRole("list", { name: "Chain progress" });
    expect(within(list).getByText("Stopped")).toBeVisible();
  });
});
