import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as V2 from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

const CID = "a".repeat(32);
const K = "k".repeat(64);
const base = `/connected/iq/sessions/${H.TEST_SID}`;
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const ch = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const DL = `/start?issuer=id%3Axp&draft=${"b".repeat(32)}&purpose=lite_credit_assessment`;
const S = (state: V2.ChainStepState = "ready", idx = 0) => ({
  idx,
  skillId: `s-${String(idx)}`,
  topicKey: "id:xp",
  dependsOn: [],
  state,
});
const HD = { planKey: K, mode: "auto", thesisVersionId: 1, evidenceOutcome: "use_run" } as const;
const CHAIN: V2.ChainReply = {
  ...HD,
  id: CID,
  sessionId: H.TEST_SID,
  state: "needs_you",
  rev: 2,
  steps: [S()],
};
const PLAN: V2.ChainPlanReply = {
  ...HD,
  holdPercent: "48.0%",
  fitsBudget: true,
  steps: [{ ...S("queued"), skillId: "earnings-quality", stepHoldPercent: "16.0%" }],
};
const NO_RUN: V2.EvidenceReply = {
  outcome: "use_files",
  label: "no run",
  offers: ["use_files", "draft_run"],
  gaps: [],
  runFolder: null,
  runDigest: null,
  privateInput: false,
};
const SK = (id: string, mode: V2.SkillItem["mode"]): V2.SkillItem => ({
  id,
  stage: 3,
  name: id,
  blurb: "R",
  mode,
  topicScope: "one",
  requiresEvidenceCheck: true,
  viewFirstPoints: ["direction"],
  available: true,
  slice: 2,
  unavailableReason: null,
});
const R = { status: "ready" as const, items: [] };
const TP: V2.TopicsReply = {
  issuers: [{ key: "id:xp", name: "Example P", asOf: null, hasRun: false }],
  watchlists: [],
  sectors: R,
  industries: R,
  markets: { available: false, reason: null, items: [] },
};
const VF_PTS: V2.ViewFirstPoint[] = ["direction", "call", "order_of_names", "what_would_change"];
const NODES = { queued: 1, running: 1, blocked: 2, failed: 2, delivered: 1 };
const BDG = { percent: 100, state: "Stopped", cause: "x", since: "2026", remedy: "clear" };
const VF_REQ = { chainId: CID, thesisVersionId: 1, point: "direction", text: "Positive" };

const drift = { pinnedN: 1, latestN: 2, stale: true, label: "written against version 1" };
const ds = ["draft", "queued", "running", "stopped", "ready"] as const;
const ST = ["queued", "running", "needs_you", "blocked", "stopped", "failed", "ready"] as const;
type MockFn = (init?: RequestInit) => Promise<Response>;
const mockRoutes = (routes: Record<string, MockFn | Record<string, unknown>>) => {
  H.mockFetch((input, init) => {
    const u = H.urlOf(input);
    const k = Object.keys(routes).find((p) =>
      p.endsWith("*") ? u.startsWith(p.slice(0, -1)) : u === p,
    );
    const v = k ? routes[k] : undefined;
    return v === undefined
      ? H.pendingResponse()
      : typeof v === "function"
        ? v(init)
        : H.jsonReply(v);
  });
};

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("7-1a..7-4d, M-2, L-5: P5, P2 A-3, D1021 view-first, A5 safe/unsafe deepLink", () => {
    const onAction = vi.fn();
    const d0 = {
      sessionId: H.TEST_SID,
      issuerKey: "id:xp",
      issuerName: "Example P",
      purpose: "lite_credit_assessment",
      label: "public" as const,
    };
    const { container, rerender } = render(
      <WorkflowCards
        plan={PLAN}
        chains={[{ ...CHAIN, state: "stopped", steps: ST.map(S), thesisDrift: drift }]}
        evidence={NO_RUN}
        runDrafts={ds.map((state, i) => ({
          ...d0,
          id: `${String(i)}${"b".repeat(31)}`,
          state,
          deepLink: i === 1 ? "//evil.example/start" : i === 2 ? "javascript:alert(1)" : DL,
        }))}
        viewFirstTarget={{ chainId: CID, missingPoints: VF_PTS }}
        onAction={onAction}
      />,
    );
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    for (const r of [/48\.0%/, /16\.0%/, "written against version 1"])
      expect(screen.getAllByText(r)[0]).toBeVisible();
    const list = screen.getByRole("list", { name: "Chain progress" });
    for (const [n, k] of Object.entries(NODES))
      expect(list.querySelectorAll(`[data-node="${n}"]`)).toHaveLength(k);
    for (const w of ["Needs you", "Blocked", "Stopped", "Failed", "Ready"])
      expect(within(list).getByText(w)).toBeVisible();
    for (const b of ["Work from files (no run)", "Draft a new run", "Start", "Continue", "Re-run"])
      click(b);
    const pts = [
      ["Direction", "direction", "Constructive"],
      ["The call", "call", "Hold 1L"],
      ["Order of names", "order_of_names", "Example P over Q"],
      ["What would change the view", "what_would_change", "Leverage > 5.0x"],
    ] as const;
    for (const [l, , v] of pts) {
      const el = screen.getByLabelText(l);
      expect(el).toBeInstanceOf(HTMLInputElement);
      ch(el, v);
    }
    click("Save view-first");
    const links = screen.getAllByRole("link", { name: "Open Start run" });
    expect(links).toHaveLength(3);
    for (const [a, v] of [
      ["href", DL],
      ["target", "_blank"],
      ["rel", "noopener noreferrer"],
    ] as const)
      expect(links[0]).toHaveAttribute(a, v);
    expect(screen.getAllByText("Start run link unavailable")).toHaveLength(2);
    expect(container.querySelector('a[href*="evil"],a[href^="javascript:"]')).toBeNull();
    for (const w of ["Draft", "Queued", "Running", "Stopped", "Ready"])
      expect(screen.getAllByText(w)[0]).toBeVisible();
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
    const kinds = ["files", "draft", "start", "continue", "rerun", "vf"];
    expect(onAction.mock.calls.map(([a]) => (a as { kind: string }).kind)).toEqual(kinds);
    const vf = Object.fromEntries(pts.map(([, k, v]) => [k, v]));
    expect(onAction).toHaveBeenLastCalledWith({ kind: "vf", chainId: CID, values: vf });
    const gapEv: V2.EvidenceReply = {
      ...NO_RUN,
      outcome: "use_run_with_gap",
      label: "gap",
      gaps: [{ field: "terms_version", reason: "not_recorded_in_run" }],
      runFolder: "r",
    };
    rerender(
      <WorkflowCards
        evidence={gapEv}
        plan={{ ...PLAN, holdPercent: null, fitsBudget: false }}
        ready={{ mode: "auto", skills: [SK("earnings-quality", "read"), SK("ca", "draft_run")] }}
        onAction={onAction}
      />,
    );
    expect(screen.getByText(/terms_version.*not_recorded_in_run/)).toBeVisible();
    expect(screen.getByText(/Hold: Unavailable.*exceeds remaining budget/)).toBeVisible();
    click("Proceed with gap");
    ch(screen.getByRole("combobox", { name: "Chain mode" }), "guided");
    for (const b of ["Check evidence", "Plan workflow"])
      expect(screen.getByRole("button", { name: b })).toBeEnabled();
    expect(screen.getAllByRole("button", { name: "Draft a new run" })[0]).toBeEnabled();
  });

  it("7-5c (M2), 7-5a: keeps auto session on 409 warning, Cancel & 1a-1 clean", async () => {
    const navigate = vi.fn<(path: string) => void>();
    let creates = 0;
    const bodies: unknown[] = [];
    const w = {
      error: "private_figure_warning",
      message: "M",
      matchedCount: 2,
      scanIncomplete: true,
    };
    mockRoutes({
      "/connected/iq/sessions": () => {
        creates += 1;
        return H.jsonReply({ id: H.TEST_SID, label: "public", rev: 1 }, 201);
      },
      [`${base}/messages`]: (init) => {
        const p = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        bodies.push(p);
        return p.acknowledgePrivateWarning
          ? H.jsonReply({ rev: 2, messageId: 11, lastSeq: 2 }, 202)
          : H.jsonReply(w, 409);
      },
    });
    const { container } = render(<IqChat navigate={navigate} />);
    const noWf = /stage|idea|issuer|publish|view first|evidence|run draft/i;
    for (const r of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const)
      for (const el of screen.queryAllByRole(r)) expect(el).not.toHaveAccessibleName(noWf);
    const msg = "Check EBITDA 42.75";
    H.sendChatPrompt(msg);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("42.75");
    expect(alert).toHaveTextContent(/2.*recent private files/i);
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    click("Cancel");
    expect(screen.getByRole("textbox")).toHaveValue(msg);
    H.sendChatPrompt(msg);
    await screen.findByRole("alert");
    click("Send anyway");
    await waitFor(() => {
      expect(bodies).toHaveLength(3);
    });
    expect(creates).toBe(1);
    expect(bodies[2]).toEqual({ rev: 1, text: msg, acknowledgePrivateWarning: true });
  });

  it("7-3a, M-3, 7-2e: recordViewFirst(chainId), vf 409 PrivateCard & 402 stop", async () => {
    const vfCalls: unknown[] = [];
    const contCalls: unknown[] = [];
    mockRoutes({
      [base]: H.makeSession(),
      [`${base}/chains`]: { chains: [CHAIN] },
      [`${base}/run-drafts`]: { drafts: [] },
      "/connected/iq/budget": BDG,
      [`${base}/view-first`]: (init) => {
        vfCalls.push(H.parseRequestBody(init));
        return H.jsonReply({ id: 99, point: "direction" }, 201);
      },
      [`${base}/chains/${CID}/continue`]: (init) => {
        contCalls.push(H.parseRequestBody(init));
        const r = [
          [409, { error: "view_first_required", missingPoints: ["direction"], chain: CHAIN }],
          [409, { error: "label_would_rise", message: "Rise" }],
          [402, { error: "stopped", cause: "monthly budget", message: "Stopped", chain: CHAIN }],
        ] as const;
        const hit = r[contCalls.length - 1] ?? ([402, {}] as const);
        return H.jsonReply(hit[1], hit[0]);
      },
    });
    const { container } = render(<IqChat sessionId={H.TEST_SID} navigate={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    ch(await screen.findByLabelText("Direction"), "Positive");
    click("Save view-first");
    expect(await screen.findByRole("button", { name: "Turn this chat private" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Start a separate chat" })).toBeVisible();
    expect(vfCalls).toEqual([VF_REQ]);
    click("Turn this chat private");
    await waitFor(() => {
      expect(contCalls).toHaveLength(3);
    });
    expect(contCalls[2]).toEqual({ rev: 2, acceptPrivate: true });
    expect((await screen.findAllByText("An Admin can clear this"))[0]).toBeVisible();
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
  });

  it("H-1, L-4, L-5, L-6: /iq navigate() keeps workflow alive, stale GET ignored, chip err", async () => {
    const stale = H.makeDeferred();
    let view: ReturnType<typeof render> | null = null;
    const nav = vi.fn((p: string) => {
      const id = /^\/iq\/s\/(.+)$/.exec(p)?.[1];
      view?.rerender(<IqChat sessionId={id ? decodeURIComponent(id) : undefined} navigate={nav} />);
    });
    mockRoutes({
      "/connected/iq/skills*": { skills: [SK("earnings-quality", "read")] },
      "/connected/iq/topics*": TP,
      "/connected/iq/sessions": () => H.jsonReply({ id: H.TEST_SID, label: "public", rev: 1 }, 201),
      [`${base}/evidence-check`]: NO_RUN,
      [`${base}/chains`]: (init) => (init?.method === "POST" ? H.jsonReply(CHAIN) : stale.promise),
      [`${base}/run-drafts`]: { drafts: [] },
      [`${base}/chains/plan`]: PLAN,
    });
    view = render(<IqChat navigate={nav} />);
    const box = screen.getByRole("textbox");
    ch(box, "/");
    fireEvent.click(await screen.findByRole("option", { name: /earnings-quality/ }));
    ch(box, "@");
    fireEvent.click(await screen.findByRole("option", { name: /Example P/ }));
    ch(screen.getByRole("combobox", { name: "Chain mode" }), "guided");
    click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    expect(nav).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    expect(screen.getByRole("button", { name: "Plan workflow" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Work from files (no run)" })).toBeEnabled();
    click("Plan workflow");
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    click("Start");
    expect(await screen.findByRole("region", { name: "Chain" })).toBeVisible();
    await act(async () => {
      stale.resolve(H.jsonReply({ chains: [] }));
      await new Promise<void>((r) => {
        setTimeout(r, 0);
      });
    });
    expect(screen.getByRole("region", { name: "Chain" })).toBeVisible();
    click("Remove earnings-quality");
    click("Work from files (no run)");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Select at least one skill and topic/,
    );
  });
});
