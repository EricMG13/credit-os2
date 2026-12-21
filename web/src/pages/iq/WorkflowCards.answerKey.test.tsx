import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as V2 from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

const CID = "a".repeat(32);
const K = "k".repeat(64);
const base = `/connected/iq/sessions/${H.TEST_SID}`;
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const DL = `/start?issuer=id%3Axp&draft=${"b".repeat(32)}&purpose=lite_credit_assessment`;
const S = (state: V2.ChainStepState = "ready", idx = 0) => ({
  idx,
  skillId: `s-${String(idx)}`,
  topicKey: "id:xp",
  dependsOn: [],
  state,
});
const CHAIN: V2.ChainReply = {
  id: CID,
  sessionId: H.TEST_SID,
  planKey: K,
  mode: "auto",
  thesisVersionId: 1,
  evidenceOutcome: "use_run",
  state: "needs_you",
  rev: 2,
  steps: [S()],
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
const VF_PTS: V2.ViewFirstPoint[] = ["direction", "call", "order_of_names", "what_would_change"];
const NODES = { queued: 1, running: 1, blocked: 2, failed: 2, delivered: 1 };
const BDG = { percent: 100, state: "Stopped", cause: "x", since: "2026-01-01", remedy: "y" };
const VF_REQ = { chainId: CID, thesisVersionId: 1, point: "direction", text: "Positive" };

const drift = { pinnedN: 1, latestN: 2, stale: true, label: "written against version 1" };
const ds = ["draft", "queued", "running", "stopped", "ready"] as const;
const st = "queued,running,needs_you,blocked,stopped,failed,ready".split(
  ",",
) as V2.ChainStepState[];

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("7-1a..7-4d: P5 PipelineState/%/drift, P2 A-3, D1021 view-first, A5 deepLink", () => {
    const onAction = vi.fn();
    const { container, rerender } = render(
      <WorkflowCards
        plan={{
          planKey: K,
          mode: "auto",
          thesisVersionId: 1,
          evidenceOutcome: "use_run",
          holdPercent: "48.0%",
          fitsBudget: true,
          steps: [{ ...S("queued"), skillId: "earnings-quality", stepHoldPercent: "16.0%" }],
        }}
        chains={[{ ...CHAIN, state: "stopped", steps: st.map(S), thesisDrift: drift }]}
        evidence={NO_RUN}
        runDrafts={ds.map((state, i) => ({
          id: `${String(i)}${"b".repeat(31)}`,
          sessionId: H.TEST_SID,
          issuerKey: "id:xp",
          issuerName: "Example P",
          purpose: "lite_credit_assessment",
          label: "public",
          state,
          deepLink: DL,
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
    const vf = {
      direction: "Constructive",
      call: "Hold 1L",
      order_of_names: "Example P over Q",
      what_would_change: "Leverage > 5.0x",
    };
    const lbls = ["Direction", "The call", "Order of names", "What would change the view"];
    for (const [i, value] of Object.values(vf).entries()) {
      const el = screen.getByLabelText(lbls[i] ?? "");
      expect(el).toBeInstanceOf(HTMLInputElement);
      fireEvent.change(el, { target: { value } });
    }
    click("Save view-first");
    const links = screen.getAllByRole("link", { name: "Open Start run" });
    expect(links).toHaveLength(5);
    expect(links[0]).toHaveAttribute("href", DL);
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    for (const w of ["Draft", "Queued", "Running", "Stopped", "Ready"])
      expect(screen.getAllByText(w)[0]).toBeVisible();
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
    const kinds = ["files", "draft", "start", "continue", "rerun", "vf"];
    expect(onAction.mock.calls.map(([a]) => (a as { kind: string }).kind)).toEqual(kinds);
    expect(onAction).toHaveBeenLastCalledWith({ kind: "vf", chainId: CID, values: vf });
    const gapEv: V2.EvidenceReply = {
      ...NO_RUN,
      outcome: "use_run_with_gap",
      label: "gap",
      gaps: [{ field: "terms_version", reason: "not_recorded_in_run" }],
      runFolder: "r",
    };
    rerender(<WorkflowCards evidence={gapEv} onAction={onAction} />);
    expect(screen.getByText(/terms_version.*not_recorded_in_run/)).toBeVisible();
    click("Proceed with gap");
    expect(screen.getByRole("button", { name: "Draft a new run" })).toBeEnabled();
  });

  it("7-5c (M2), 7-5a: keeps auto session on 409 warning, Cancel & 1a-1 clean", async () => {
    const navigate = vi.fn<(path: string) => void>();
    let creates = 0;
    const bodies: unknown[] = [];
    const w = { error: "private_figure_warning", message: "M", matchedCount: 2 };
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
        : H.jsonReply({ ...w, scanIncomplete: true }, 409);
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
    await waitFor(() => { expect(bodies).toHaveLength(3); });
    expect(creates).toBe(1);
    expect(bodies[2]).toEqual({ rev: 1, text: msg, acknowledgePrivateWarning: true });
  });

  it("7-3a, 7-2e: recordViewFirst(chainId) & 402 budget stop", async () => {
    const vfCalls: unknown[] = [];
    const contCalls: unknown[] = [];
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === base) return H.jsonReply(H.makeSession());
      if (u === `${base}/chains`) return H.jsonReply({ chains: [CHAIN] });
      if (u === `${base}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u === "/connected/iq/budget") return H.jsonReply(BDG);
      if (u === `${base}/view-first`) {
        vfCalls.push(H.parseRequestBody(init));
        return H.jsonReply({ id: 99, point: "direction" }, 201);
      }
      if (u !== `${base}/chains/${CID}/continue`) return H.pendingResponse();
      contCalls.push(H.parseRequestBody(init));
      const e1 = { error: "view_first_required", missingPoints: ["direction"], chain: CHAIN };
      const e2 = { error: "stopped", cause: "monthly budget", message: "Stopped", chain: CHAIN };
      return H.jsonReply(contCalls.length === 1 ? e1 : e2, contCalls.length === 1 ? 409 : 402);
    });
    const { container } = render(<IqChat sessionId={H.TEST_SID} navigate={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    fireEvent.change(await screen.findByLabelText("Direction"), { target: { value: "Positive" } });
    click("Save view-first");
    await waitFor(() => {
      expect(vfCalls).toEqual([VF_REQ]);
      expect(contCalls).toHaveLength(2);
    });
    expect((await screen.findAllByText("An Admin can clear this"))[0]).toBeVisible();
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
  });
});
