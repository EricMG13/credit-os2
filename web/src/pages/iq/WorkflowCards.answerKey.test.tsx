import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  ChainPlanReply,
  ChainReply,
  EvidenceReply,
  RunDraftReply,
  ViewFirstPoint,
} from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import { WorkflowCards } from "./WorkflowCards";

const CID = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const DID = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

const makePlan = (over: Partial<ChainPlanReply> = {}): ChainPlanReply => ({
  planKey: "k".repeat(64),
  mode: "auto",
  thesisVersionId: 1,
  evidenceOutcome: "use_run",
  holdPercent: "48.0%",
  fitsBudget: true,
  steps: [
    {
      idx: 0,
      skillId: "earnings-quality",
      topicKey: "id:xp",
      dependsOn: [],
      requiredPoints: ["direction"],
      stepHoldPercent: "16.0%",
    },
  ],
  ...over,
});

const makeChain = (over: Partial<ChainReply> = {}): ChainReply => ({
  id: CID,
  sessionId: H.TEST_SID,
  ownerId: 1,
  planKey: "k".repeat(64),
  mode: "auto",
  thesisVersionId: 1,
  evidenceOutcome: "use_run",
  state: "needs_you",
  rev: 2,
  createdAt: "2026-12-20T10:00:00Z",
  updatedAt: "2026-12-20T10:01:00Z",
  steps: [
    {
      idx: 0,
      skillId: "earnings-quality",
      topicKey: "id:xp",
      dependsOn: [],
      requiredPoints: ["direction"],
      state: "ready",
      messageId: 10,
      holdId: 20,
      cause: null,
    },
  ],
  ...over,
});

const makeDraft = (over: Partial<RunDraftReply> = {}): RunDraftReply => ({
  id: DID,
  sessionId: H.TEST_SID,
  issuerKey: "id:xp",
  issuerName: "Example P",
  purpose: "lite_credit_assessment",
  fileIds: [],
  fileMarks: {},
  label: "public",
  state: "draft",
  queueReason: null,
  continueUrl: null,
  returnedRunId: null,
  deliveryDigest: null,
  rev: 1,
  createdAt: "2026-12-20T10:00:00Z",
  updatedAt: "2026-12-20T10:00:00Z",
  deepLink: `/start?issuer=id%3Axp&draft=${DID}&purpose=lite_credit_assessment`,
  ...over,
});

const noop = () => undefined;

const baseProps = () => ({
  evidence: null,
  plan: null,
  chains: [] as readonly ChainReply[],
  runDrafts: [] as readonly RunDraftReply[],
  viewFirstTarget: null,
  privateWarning: null,
  workflowError: null,
  onWorkFromFiles: vi.fn(),
  onProceedWithGap: vi.fn(),
  onDraftRun: vi.fn(),
  onStartPlan: vi.fn(),
  onContinueChain: vi.fn(),
  onRerunChain: vi.fn(),
  onSubmitViewFirst: vi.fn(),
  onSendAnywayWarning: vi.fn(),
  onCancelWarning: vi.fn(),
});

H.installIqTestCleanup();

describe("WorkflowCards (2-7e)", () => {
  it("7-1a, 7-1b, 7-2b, 7-2e: renders P5 plan/chain with PipelineState, % only & drift", () => {
    const props = baseProps();
    const allStates = (
      ["queued", "running", "needs_you", "blocked", "stopped", "failed", "ready"] as const
    ).map((state, idx) => ({
      idx,
      skillId: `step-${String(idx)}`,
      topicKey: "id:xp",
      dependsOn: [] as readonly number[],
      requiredPoints: [] as readonly ViewFirstPoint[],
      state,
      messageId: null,
      holdId: null,
      cause: null,
    }));
    const chain = makeChain({
      state: "stopped",
      steps: allStates,
      thesisDrift: {
        pinnedN: 1,
        latestN: 2,
        stale: true,
        label: "written against version 1",
      },
    });
    const { container } = render(<WorkflowCards {...props} plan={makePlan()} chains={[chain]} />);
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    expect(screen.getByText(/48\.0%/)).toBeVisible();
    expect(screen.getByText(/16\.0%/)).toBeVisible();
    expect(screen.getByText("written against version 1")).toBeVisible();

    const list = screen.getByRole("list", { name: "Chain progress" });
    expect(list.querySelectorAll('[data-node="queued"]')).toHaveLength(1);
    expect(list.querySelectorAll('[data-node="running"]')).toHaveLength(1);
    expect(list.querySelectorAll('[data-node="blocked"]')).toHaveLength(2);
    expect(list.querySelectorAll('[data-node="failed"]')).toHaveLength(2);
    expect(list.querySelectorAll('[data-node="delivered"]')).toHaveLength(1);
    expect(within(list).getByText("Needs you")).toBeVisible();
    expect(within(list).getByText("Blocked")).toBeVisible();
    expect(within(list).getByText("Stopped")).toBeVisible();
    expect(within(list).getByText("Failed")).toBeVisible();
    expect(within(list).getByText("Ready")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(props.onStartPlan).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(props.onContinueChain).toHaveBeenCalledWith(chain);
    fireEvent.click(screen.getByRole("button", { name: "Re-run" }));
    expect(props.onRerunChain).toHaveBeenCalledWith(chain);
  });

  it("7-2a (A-3): renders no-run files-first beside draft-run, and run-with-gap actions", () => {
    const props = baseProps();
    const noRunEv: EvidenceReply = {
      outcome: "use_files",
      label: "no run",
      offers: ["use_files", "draft_run"],
      gaps: [],
      runFolder: null,
      runDigest: null,
      privateInput: false,
    };
    const { rerender } = render(<WorkflowCards {...props} evidence={noRunEv} />);
    const filesBtn = screen.getByRole("button", { name: "Work from files (no run)" });
    const draftBtn = screen.getByRole("button", { name: "Draft a new run" });
    expect(filesBtn).toBeEnabled();
    expect(draftBtn).toBeEnabled();
    fireEvent.click(filesBtn);
    expect(props.onWorkFromFiles).toHaveBeenCalledTimes(1);
    fireEvent.click(draftBtn);
    expect(props.onDraftRun).toHaveBeenCalledTimes(1);

    const gapEv: EvidenceReply = {
      outcome: "use_run_with_gap",
      label: "run with gap",
      offers: ["use_run_with_gap", "draft_run"],
      gaps: [{ field: "terms_version", reason: "not_recorded_in_run" }],
      runFolder: "run-1",
      runDigest: "a".repeat(64),
      privateInput: false,
    };
    rerender(<WorkflowCards {...props} evidence={gapEv} />);
    expect(screen.getByText(/terms_version/)).toBeVisible();
    expect(screen.getByText(/not_recorded_in_run/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Proceed with gap" }));
    expect(props.onProceedWithGap).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Draft a new run" })).toBeEnabled();
  });

  it("7-3a (I4): renders 4 single-line view-first inputs and submits with chainId", () => {
    const props = baseProps();
    render(
      <WorkflowCards
        {...props}
        chains={[makeChain({ state: "needs_you" })]}
        viewFirstTarget={{
          chainId: CID,
          missingPoints: ["direction", "call", "order_of_names", "what_would_change"],
        }}
      />,
    );
    const labels = [
      ["Direction", "Constructive on senior secured"],
      ["The call", "Hold 1L at par"],
      ["Order of names", "Example P over Example Q"],
      ["What would change the view", "Leverage above 5.0x"],
    ] as const;
    for (const [label, value] of labels) {
      const input = screen.getByLabelText(label);
      expect(input).toBeInstanceOf(HTMLInputElement);
      fireEvent.change(input, { target: { value } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Save view-first" }));
    expect(props.onSubmitViewFirst).toHaveBeenCalledWith(CID, {
      direction: "Constructive on senior secured",
      call: "Hold 1L at par",
      order_of_names: "Example P over Example Q",
      what_would_change: "Leverage above 5.0x",
    });
  });

  it("7-4d: renders A5 run-draft deepLink target=_blank with all states and zero Submit", () => {
    const props = baseProps();
    const states = ["draft", "queued", "running", "stopped", "ready"] as const;
    const drafts = states.map((state, idx) =>
      makeDraft({ id: `${String(idx)}${"b".repeat(31)}`, state }),
    );
    render(<WorkflowCards {...props} runDrafts={drafts} />);
    const links = screen.getAllByRole("link", { name: "Open Start run" });
    expect(links).toHaveLength(5);
    expect(links[0]).toHaveAttribute("href", drafts[0]?.deepLink);
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    for (const word of ["Draft", "Queued", "Running", "Stopped", "Ready"]) {
      expect(screen.getByText(word)).toBeVisible();
    }
    expect(screen.queryByRole("button", { name: /submit/i })).toBeNull();
  });

  it("7-5c (M2), 7-5a: keeps auto session on 409 private_figure_warning & 1a-1 clean", async () => {
    const navigate = vi.fn<(path: string) => void>();
    let createCalls = 0;
    const messageBodies: unknown[] = [];
    H.mockFetch((input, init) => {
      const url = H.urlOf(input);
      if (url === "/connected/iq/sessions") {
        createCalls += 1;
        return H.jsonReply({ id: H.TEST_SID, label: "public", rev: 1 }, 201);
      }
      if (url === `/connected/iq/sessions/${H.TEST_SID}/messages`) {
        const parsed = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        messageBodies.push(parsed);
        if (!parsed.acknowledgePrivateWarning) {
          return H.jsonReply(
            {
              error: "private_figure_warning",
              message: "This message contains a figure that also appears in your private files.",
              matchedCount: 2,
              scanIncomplete: true,
            },
            409,
          );
        }
        return H.jsonReply({ rev: 2, messageId: 11, lastSeq: 2 }, 202);
      }
      return H.pendingResponse();
    });

    const { container } = render(<IqChat navigate={navigate} />);
    for (const role of ["button", "link", "textbox", "checkbox", "radio", "combobox"] as const) {
      for (const el of screen.queryAllByRole(role)) {
        expect(el).not.toHaveAccessibleName(
          /stage|idea|issuer|publish|view first|evidence|run draft/i,
        );
      }
    }

    H.sendChatPrompt("Check EBITDA 42.75 vs covenant");
    const alert = await screen.findByRole("alert");
    expect(alert).toBeVisible();
    expect(alert.textContent).not.toContain("42.75");
    expect(alert.textContent).not.toContain("secret.txt");
    expect(alert).toHaveTextContent(/2/);
    expect(alert).toHaveTextContent(/recent private files/i);
    expect(container.textContent).not.toMatch(H.NO_SPEND_MONEY);
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);

    fireEvent.click(screen.getByRole("button", { name: "Send anyway" }));
    await waitFor(() => {
      expect(messageBodies).toHaveLength(2);
    });
    expect(createCalls).toBe(1);
    expect(messageBodies[1]).toEqual({
      rev: 1,
      text: "Check EBITDA 42.75 vs covenant",
      acknowledgePrivateWarning: true,
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("7-3a & 7-5c: wires recordViewFirst(chainId) and warning Cancel in IqChat", async () => {
    const viewFirstCalls: unknown[] = [];
    const continueCalls: unknown[] = [];
    let sendCalls = 0;
    const pausedChain = makeChain({ state: "needs_you" });

    H.mockFetch((input, init) => {
      const url = H.urlOf(input);
      if (url === `/connected/iq/sessions/${H.TEST_SID}`) return H.jsonReply(H.makeSession());
      if (url === `/connected/iq/sessions/${H.TEST_SID}/chains`) {
        return H.jsonReply({ chains: [pausedChain] });
      }
      if (url === `/connected/iq/sessions/${H.TEST_SID}/run-drafts`) {
        return H.jsonReply({ drafts: [] });
      }
      if (url === `/connected/iq/sessions/${H.TEST_SID}/chains/${CID}/continue`) {
        const body = H.parseRequestBody(init);
        continueCalls.push(body);
        if (continueCalls.length === 1) {
          return H.jsonReply(
            {
              error: "view_first_required",
              message: "View-first notes required.",
              missingPoints: ["direction"],
              chain: pausedChain,
            },
            409,
          );
        }
        return H.jsonReply({
          status: "running",
          chain: makeChain({ state: "running", rev: 3 }),
          stepIdx: 0,
          missingPoints: [],
          cause: null,
          messageId: 10,
          holdId: 20,
        });
      }
      if (url === `/connected/iq/sessions/${H.TEST_SID}/view-first`) {
        viewFirstCalls.push(H.parseRequestBody(init));
        return H.jsonReply({ id: 99, point: "direction" }, 201);
      }
      if (url === `/connected/iq/sessions/${H.TEST_SID}/messages`) {
        sendCalls += 1;
        return H.jsonReply(
          { error: "private_figure_warning", message: "Matched figure", matchedCount: 1 },
          409,
        );
      }
      return H.pendingResponse();
    });

    render(<IqChat sessionId={H.TEST_SID} navigate={noop} />);
    const continueBtn = await screen.findByRole("button", { name: "Continue" });
    fireEvent.click(continueBtn);

    const dirInput = await screen.findByLabelText("Direction");
    fireEvent.change(dirInput, { target: { value: "Positive on liquidity" } });
    fireEvent.click(screen.getByRole("button", { name: "Save view-first" }));

    await waitFor(() => {
      expect(viewFirstCalls).toEqual([
        {
          chainId: CID,
          thesisVersionId: 1,
          point: "direction",
          text: "Positive on liquidity",
        },
      ]);
    });
    await waitFor(() => {
      expect(continueCalls).toHaveLength(2);
    });

    H.sendChatPrompt("Check 42.75");
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("textbox")).toHaveValue("Check 42.75");
    expect(sendCalls).toBe(1);
  });
});
