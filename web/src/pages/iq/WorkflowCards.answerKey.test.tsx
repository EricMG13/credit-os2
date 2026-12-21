import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ChainReply, ChainStepState, EvidenceReply, RunDraftReply } from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

const CID = "a".repeat(32);
const K = "k".repeat(64);
const base = `/connected/iq/sessions/${H.TEST_SID}`;
const clickBtn = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const DL = `/start?issuer=id%3Axp&draft=${"b".repeat(32)}&purpose=lite_credit_assessment`;
type Step = ChainReply["steps"][number];
const S = (state: ChainStepState = "ready", idx = 0): Step =>
  ({ idx, skillId: `s-${String(idx)}`, topicKey: "id:xp", dependsOn: [], state });
const mkChain = (over: Partial<ChainReply> = {}): ChainReply => ({
  id: CID, sessionId: H.TEST_SID, planKey: K, mode: "auto", thesisVersionId: 1,
  evidenceOutcome: "use_run", state: "needs_you", rev: 2, steps: [S()], ...over,
});
const mkDraft = (state: RunDraftReply["state"], i: number): RunDraftReply => ({
  id: `${String(i)}${"b".repeat(31)}`, sessionId: H.TEST_SID, issuerKey: "id:xp",
  issuerName: "Example P", purpose: "lite_credit_assessment", label: "public", state, deepLink: DL,
});

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("7-1a..7-4d: P5 PipelineState/%/drift, P2 A-3, D1021 view-first, A5 deepLink", () => {
    const onAction = vi.fn();
    const st: ChainStepState[] = [
      "queued", "running", "needs_you", "blocked", "stopped", "failed", "ready",
    ];
    const noRun: EvidenceReply = {
      outcome: "use_files", label: "no run", offers: ["use_files", "draft_run"],
      gaps: [], runFolder: null, runDigest: null, privateInput: false,
    };
    const drift = { pinnedN: 1, latestN: 2, stale: true, label: "written against version 1" };
    const { container, rerender } = render(
      <WorkflowCards
        plan={{
          planKey: K, mode: "auto", thesisVersionId: 1, evidenceOutcome: "use_run",
          holdPercent: "48.0%", fitsBudget: true,
          steps: [{ ...S("queued"), skillId: "earnings-quality", stepHoldPercent: "16.0%" }],
        }}
        chains={[mkChain({ state: "stopped", steps: st.map(S), thesisDrift: drift })]}
        evidence={noRun}
        runDrafts={(["draft", "queued", "running", "stopped", "ready"] as const).map(mkDraft)}
        viewFirstTarget={{
          chainId: CID,
          missingPoints: ["direction", "call", "order_of_names", "what_would_change"],
        }}
        onAction={onAction}
      />,
    );
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    for (const r of [/48\.0%/, /16\.0%/, "written against version 1"])
      expect(screen.getByText(r)).toBeVisible();
    const list = screen.getByRole("list", { name: "Chain progress" });
    const cnt = { queued: 1, running: 1, blocked: 2, failed: 2, delivered: 1 };
    for (const [n, k] of Object.entries(cnt))
      expect(list.querySelectorAll(`[data-node="${n}"]`)).toHaveLength(k);
    for (const w of ["Needs you", "Blocked", "Stopped", "Failed", "Ready"])
      expect(within(list).getByText(w)).toBeVisible();
    for (const b of ["Work from files (no run)", "Draft a new run", "Start", "Continue", "Re-run"])
      clickBtn(b);
    for (const [l, value] of [
      ["Direction", "Constructive"], ["The call", "Hold 1L"],
      ["Order of names", "Example P over Q"], ["What would change the view", "Leverage > 5.0x"],
    ] as const) {
      const inp = screen.getByLabelText(l);
      expect(inp).toBeInstanceOf(HTMLInputElement);
      fireEvent.change(inp, { target: { value } });
    }
    clickBtn("Save view-first");
    const links = screen.getAllByRole("link", { name: "Open Start run" });
    expect(links).toHaveLength(5);
    expect(links[0]).toHaveAttribute("href", DL);
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    for (const w of ["Draft", "Queued", "Running", "Stopped", "Ready"])
      expect(screen.getByText(w)).toBeVisible();
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
    expect(onAction.mock.calls.map(([a]) => (a as { kind: string }).kind)).toEqual(
      ["files", "draft", "start", "continue", "rerun", "vf"],
    );
    expect(onAction).toHaveBeenLastCalledWith({
      kind: "vf", chainId: CID,
      values: {
        direction: "Constructive", call: "Hold 1L",
        order_of_names: "Example P over Q", what_would_change: "Leverage > 5.0x",
      },
    });
    rerender(
      <WorkflowCards
        evidence={{
          ...noRun, outcome: "use_run_with_gap", label: "run with gap",
          offers: ["use_run_with_gap", "draft_run"],
          gaps: [{ field: "terms_version", reason: "not_recorded_in_run" }], runFolder: "run-1",
        }}
        onAction={onAction}
      />,
    );
    expect(screen.getByText(/terms_version.*not_recorded_in_run/)).toBeVisible();
    clickBtn("Proceed with gap");
    expect(screen.getByRole("button", { name: "Draft a new run" })).toBeEnabled();
  });

  it("7-5c (M2), 7-5a: keeps auto session on 409 warning, Cancel & 1a-1 clean", async () => {
    const navigate = vi.fn<(path: string) => void>();
    let creates = 0;
    const bodies: unknown[] = [];
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions") {
        creates += 1;
        return H.jsonReply({ id: H.TEST_SID, label: "public", rev: 1 }, 201);
      }
      if (u !== `${base}/messages`) return H.pendingResponse();
      const p = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
      bodies.push(p);
      return p.acknowledgePrivateWarning
        ? H.jsonReply({ rev: 2, messageId: 11, lastSeq: 2 }, 202)
        : H.jsonReply({
            error: "private_figure_warning", message: "M", matchedCount: 2, scanIncomplete: true,
          }, 409);
    });
    const { container } = render(<IqChat navigate={navigate} />);
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const)
      for (const el of screen.queryAllByRole(role))
        expect(el).not.toHaveAccessibleName(
          /stage|idea|issuer|publish|view first|evidence|run draft/i,
        );
    H.sendChatPrompt("Check EBITDA 42.75");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).not.toContain("42.75");
    expect(alert).toHaveTextContent(/2.*recent private files/i);
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    clickBtn("Cancel");
    expect(screen.getByRole("textbox")).toHaveValue("Check EBITDA 42.75");
    H.sendChatPrompt("Check EBITDA 42.75");
    await screen.findByRole("alert");
    clickBtn("Send anyway");
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(creates).toBe(1);
    expect(bodies[2]).toEqual({
      rev: 1,
      text: "Check EBITDA 42.75",
      acknowledgePrivateWarning: true,
    });
  });

  it("7-3a, 7-2e: recordViewFirst(chainId) & 402 budget stop", async () => {
    const vfCalls: unknown[] = [];
    const contCalls: unknown[] = [];
    const paused = mkChain({ state: "needs_you" });
    const statics: Record<string, unknown> = {
      [base]: H.makeSession(), [`${base}/chains`]: { chains: [paused] },
      [`${base}/run-drafts`]: { drafts: [] },
      "/connected/iq/budget": {
        percent: 100, state: "Stopped", cause: "monthly budget",
        since: "2026-12-20T00:00:00Z", remedy: "clear",
      },
    };
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u in statics) return H.jsonReply(statics[u]);
      if (u === `${base}/chains/${CID}/continue`) {
        contCalls.push(H.parseRequestBody(init));
        return H.jsonReply(
          contCalls.length === 1
            ? {
                error: "view_first_required",
                message: "VF",
                missingPoints: ["direction"],
                chain: paused,
              }
            : { error: "stopped", cause: "monthly budget", message: "Stopped", chain: paused },
          contCalls.length === 1 ? 409 : 402,
        );
      }
      if (u === `${base}/view-first`) {
        vfCalls.push(H.parseRequestBody(init));
        return H.jsonReply({ id: 99, point: "direction" }, 201);
      }
      return H.pendingResponse();
    });
    const { container } = render(<IqChat sessionId={H.TEST_SID} navigate={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    fireEvent.change(await screen.findByLabelText("Direction"), { target: { value: "Positive" } });
    clickBtn("Save view-first");
    await waitFor(() => {
      expect(vfCalls).toEqual([
        { chainId: CID, thesisVersionId: 1, point: "direction", text: "Positive" },
      ]);
      expect(contCalls).toHaveLength(2);
    });
    expect(await screen.findByText("An Admin can clear this")).toBeVisible();
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
  });
});
