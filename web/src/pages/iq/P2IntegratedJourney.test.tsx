import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { QueueStateReply, TypedResultEnvelope } from "./api";
import type { ChainReply, SkillItem, VerifiedMethodItem } from "./apiV2";
import { applySavedSession, EMPTY_RESULTS } from "./eventReducer";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
import type { WorkspaceFlagsReply } from "./selectionTypes";

H.installIqTestCleanup();
const sessions = "/connected/iq/sessions";
const base = sessions + "/" + H.TEST_SID;
const chainsPath = base + "/chains";
const continuePath = chainsPath + "/credit-review/continue";
const question = () => screen.findByRole("textbox", { name: "Question" });
const button = (name: string) => screen.getByRole("button", { name });
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const write = (input: HTMLElement, value: string) => fireEvent.change(input, { target: { value } });
function requireElement<T extends Element>(element: T | null): T {
  if (!element) throw new Error("Expected the element to be present.");
  return element;
}
const bodies = (path: string, method = "POST") =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([input, init]) => H.urlOf(input) === path && init?.method === method)
    .map(([, init]) => H.parseRequestBody(init));
const issuers = [
  { key: "id:iss-a", name: "Alder Foods" },
  { key: "id:iss-b", name: "Birch Rail" },
  { key: "id:iss-c", name: "Cedar Logistics" },
] as const;
const covenants: SkillItem = {
  id: "covenants",
  name: "Covenants",
  stage: 3,
  blurb: "Review terms",
  mode: "read",
  topicScope: "one",
  requiresEvidenceCheck: true,
  viewFirstPoints: [],
  available: true,
  slice: 2,
  unavailableReason: null,
  catalogKind: "callable",
};

it("EX-20E-05 keeps or excludes desk history and presents the terms gap in plain English", async () => {
  const cleanId = "c".repeat(32);
  const prior = H.makeMessage({ body: "Prior credit desk assessment." });
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession({ messages: [prior] }));
    if (path === sessions + "/" + cleanId) return H.jsonReply(H.makeSession({ id: cleanId }));
    if (path === sessions && init?.method === "POST")
      return H.jsonReply({ id: cleanId, rev: 1, label: "public" }, 201);
    if (path.startsWith("/connected/iq/skills?")) return H.jsonReply({ skills: [covenants] });
    if (path.startsWith("/connected/iq/topics?"))
      return H.jsonReply({
        issuers: issuers.map((issuer) => ({ ...issuer, hasRun: true, asOf: null })),
        watchlists: [],
        sectors: { status: "ready", items: [] },
        industries: { status: "ready", items: [] },
        markets: { available: false, items: [] },
      });
    if (path === base + "/evidence-check")
      return H.jsonReply({
        outcome: "use_run_with_gap",
        label: "use_run_with_gap",
        offers: ["use_run_with_gap", "draft_run"],
        runFolder: "retained-run",
        gaps: [{ field: "terms_version", reason: "not_recorded_in_run" }],
        readinessReceiptId: "bound-evidence",
      });
    return H.pendingResponse();
  });
  vi.stubGlobal("matchMedia", undefined);
  const navigate = vi.fn();
  const { rerender } = render(<IqChat sessionId={H.TEST_SID} navigate={navigate} />);
  await press("Credit OS");
  expect(button("Send")).toBeDisabled();
  await press("Keep history");
  expect(screen.getByText("Retained desk history in scope — not a clean chat")).toBeVisible();
  await press("Credit OS");
  const composer = await question();
  write(composer, "/");
  fireEvent.click(await screen.findByRole("option", { name: /Covenants/ }));
  write(composer, "@");
  fireEvent.click(await screen.findByRole("option", { name: /Alder Foods/ }));
  write(await screen.findByRole("textbox", { name: "Terms version" }), "DOC-X1");
  await press("Check evidence");
  const evidence = within(await screen.findByRole("region", { name: "Evidence check" }));
  expect(evidence.getByText("Terms version is not recorded in this run.")).toBeVisible();
  expect(evidence.getByText("Run available — 1 gap")).toBeVisible();
  expect(evidence.getByText("Checked scope · Alder Foods")).toBeVisible();
  expect(evidence.queryByText(/terms_version|not_recorded_in_run/)).toBeNull();
  expect(bodies(base + "/evidence-check")).toEqual([
    { issuerKey: "id:iss-a", termsVersion: "DOC-X1" },
  ]);
  await press("Credit OS");
  await press("Start clean");
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith("/iq/s/" + cleanId);
  });
  rerender(<IqChat sessionId={cleanId} navigate={navigate} />);
  expect(await screen.findByText("Clean chat — prior history excluded")).toBeVisible();
  expect(screen.queryByText(prior.body)).toBeNull();
  expect(bodies(base + "/messages")).toHaveLength(0);
});

const stale = {
  schemaVersion: 1,
  resultId: "a".repeat(32),
  resultVersion: 2,
  messageId: 2,
  kind: "analysis",
  reviewState: "needs_review",
  available: true,
  sourcePins: [],
  payload: {},
} as const satisfies TypedResultEnvelope;

it("EX-20E-07 marks stale answers and joint analysis and removes actions from withheld results", async () => {
  vi.stubGlobal("matchMedia", undefined);
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(900);
  const session = H.makeSession({
    title: "Unavailable",
    messages: [
      H.makeMessage({ body: "Alder cash flow was stable.", typedResult: stale }),
      H.makeMessage({
        id: 3,
        seq: 2,
        body: "Unavailable",
        typedResult: {
          schemaVersion: 1,
          resultId: "b".repeat(32),
          resultVersion: 2,
          available: false,
          status: "unavailable",
        },
      }),
    ],
    pendingResults: [{ ...stale, resultId: "c".repeat(32), messageId: null, kind: "comparison" }],
  });
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(session);
    if (path === sessions)
      return H.jsonReply({
        sessions: [
          {
            id: session.id,
            label: "public",
            title: "Dogwood Tiles",
            preview: "Restricted figures",
            createdAt: "2026-12-27T08:00:00Z",
          },
        ],
      });
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const messages = await screen.findByRole("list", { name: "Messages" });
  expect(messages.closest(".overflow-y-auto")?.scrollTop).toBe(900);
  const transcript = within(messages);
  expect(transcript.getByTitle("A source changed since this answer")).toHaveTextContent(
    "Needs review",
  );
  expect(screen.getByText("Joint analysis — Needs review")).toBeVisible();
  const withheld = within(requireElement(transcript.getByText("Unavailable").closest("article")));
  expect(withheld.getByText("Access to an underlying source was removed.")).toBeVisible();
  expect(withheld.queryByRole("button", { name: "Copy" })).toBeNull();
  const link = await screen.findByRole("link", { name: "Unavailable" });
  expect(link).toHaveAttribute("title", "Unavailable");
  expect(
    within(requireElement(link.closest("li"))).queryByRole("button", { name: "Rename chat" }),
  ).toBeNull();
  expect(screen.queryByText("Public")).toBeNull();
  expect(screen.queryByText(/Dogwood Tiles|Restricted figures/)).toBeNull();
});

it("K6-14 keeps a plain Ask plain and scopes Stop to the acknowledged turn", async () => {
  const prompt = "What changed in credit spreads?";
  const answer = "Credit spreads widened.";
  const poll = H.makeDeferred();
  let snapshot = H.makeSession();
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(snapshot);
    if (path === chainsPath) return H.jsonReply({ chains: [] });
    if (path.startsWith(base + "/events?after=1&")) return poll.promise;
    if (path === base + "/messages")
      return snapshot.rev === 1
        ? H.jsonReply({ messageId: 42, rev: 2, lastSeq: 2 }, 202)
        : H.jsonReply({ messageId: 44, rev: 4, lastSeq: 4 }, 202);
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  write(await question(), prompt);
  await press("Send");
  await screen.findByRole("button", { name: "Stop" });
  expect(bodies(base + "/messages")).toEqual([
    {
      rev: 1,
      text: prompt,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/u) as unknown,
    },
  ]);
  snapshot = H.makeSession({
    rev: 3,
    lastSeq: 3,
    messages: [
      H.makeMessage({ id: 41, role: "analyst", body: prompt }),
      H.makeMessage({ id: 42, seq: 3, body: answer }),
    ],
  });
  poll.resolve(
    H.eventBatchReply(
      [{ seq: 3, messageId: 42, kind: "state", body: '{"state":"complete","rev":3}' }],
      3,
    ),
  );
  expect(await screen.findByText(answer)).toBeVisible();
  for (const name of ["Evidence check", "Workflow plan", "Chain", "View-first notes"])
    expect(screen.queryByRole("region", { name })).toBeNull();
  expect(screen.queryByRole("button", { name: "Confirm step" })).toBeNull();
  expect(screen.queryByText("Grill step answer")).toBeNull();
  write(await question(), "Which sectors moved?");
  await press("Send");
  await press("Stop");
  expect(bodies(base + "/stop")).toEqual([{ messageId: 44 }]);
  expect(bodies(chainsPath)).toEqual([]);
  expect(bodies(continuePath)).toEqual([]);
});

function chainAt(index: number, state: ChainReply["state"], rev: number): ChainReply {
  return {
    id: "credit-review",
    sessionId: H.TEST_SID,
    mode: "grill",
    state,
    rev,
    planKey: "credit-review",
    thesisVersionId: null,
    evidenceOutcome: "use_run",
    steps: issuers.flatMap(({ key, name }, issuer) =>
      [issuer * 2, issuer * 2 + 1].map((idx) => ({
        idx,
        skillId: "earnings-quality",
        topicKey: key,
        topicLabel: name,
        dependsOn: idx > 0 ? [idx - 1] : [],
        state: idx < index ? "ready" : idx === index ? state : "queued",
      })),
    ),
  };
}

it("EX-20E-02/07 binds the view, confirmation and answer to the current Grill step", async () => {
  let chain = chainAt(2, "queued", 4);
  const original = {
    id: 31,
    position: 1,
    topicIds: [],
    acceptPrivate: false,
    createdAt: "",
    body: "Original follow-up",
  };
  let queue: QueueStateReply = { items: [original], pauseCause: "stopped", paused: true };
  const dimensions = {
    period: "FY2025",
    event: "Earnings release",
    eventDate: "2026-09-30",
    termsVersion: "DOC-X1",
    instrument: "TLB",
  };
  const answer = H.makeMessage({
    id: 42,
    seq: 7,
    body: "Reported revenue grew 12.0%.",
    isChainStep: true,
    typedResult: {
      ...stale,
      messageId: 42,
      chainId: chain.id,
      stepId: "step-2",
      kind: "step_output",
      reviewState: "current",
      payload: { dimensions },
    },
  });
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        H.makeSession({
          queued: queue,
          rev: chain.rev >= 7 ? 2 : 1,
          messages: chain.rev >= 7 ? [answer] : [],
        }),
      );
    if (path === chainsPath) return H.jsonReply({ chains: [chain] });
    if (path === continuePath) {
      if (chain.rev === 4) {
        chain = chainAt(2, "needs_you", 5);
        return H.jsonReply(
          {
            error: "view_first_required",
            missingPoints: ["direction"],
            chain,
            topicKey: "id:iss-b",
            topicLabel: "Birch Rail",
          },
          409,
        );
      }
      if (chain.rev === 5) {
        chain = chainAt(2, "needs_you", 6);
        return H.jsonReply({ status: "needs_you", cause: "confirm", chain });
      }
      chain = chainAt(3, "stopped", 7);
      return H.jsonReply({ status: "ready", chain, messageId: answer.id });
    }
    if (path === base + "/queue/31" && init?.method === "PATCH") {
      const { text } = H.parseRequestBody(init) as { text: string };
      const item = { ...original, body: text };
      queue = { ...queue, items: [item] };
      return H.jsonReply({ item, queued: queue });
    }
    if (path === base + "/queue/31" && init?.method === "DELETE") {
      queue = { ...queue, items: [] };
      return H.jsonReply(queue);
    }
    return H.pendingResponse();
  });
  vi.stubGlobal("matchMedia", undefined);
  render(<IqChat sessionId={H.TEST_SID} />);
  await press("Continue");
  const rows = within(screen.getByRole("list", { name: "Chain progress" }));
  for (const { name } of issuers)
    expect(rows.getAllByText("Earnings Quality · " + name)).toHaveLength(2);
  expect(rows.queryByText(/Selected issuer/)).toBeNull();
  expect(screen.getByText("2 of 6 complete")).toBeVisible();
  const panel = within(await screen.findByRole("region", { name: "Your view first — Birch Rail" }));
  const save = panel.getByRole("button", { name: "Save view-first" });
  expect(save.parentElement).toHaveClass("sticky", "bottom-0");
  expect(button("Confirm step")).toBeDisabled();
  expect(screen.getByText("Record your view first to continue")).toBeVisible();
  write(panel.getByLabelText("Direction"), "Cautious");
  fireEvent.click(save);
  await waitFor(() => expect(button("Confirm step")).toBeEnabled());
  await press("Confirm step");
  expect(bodies(continuePath)).toEqual([
    { rev: 4 },
    { rev: 5, viewFirst: { direction: "Cautious" } },
    { rev: 6, confirmStepIdx: 2 },
  ]);
  const typed = within(requireElement((await screen.findByText(answer.body)).closest("article")));
  expect(typed.getByText("Grill step answer")).toBeVisible();
  expect(typed.getByText("Step 3 · Birch Rail")).toBeVisible();
  for (const value of Object.values(dimensions)) expect(typed.getByText(value)).toBeVisible();
  const stopped = within(screen.getByRole("region", { name: "Chain" })).getByText("Stopped");
  expect(stopped.closest("[data-node]")).toHaveAttribute("data-node", "failed");
  expect(stopped.querySelector('[data-shape="square"]')).toBeInTheDocument();
  await press("Edit follow-up 1");
  write(screen.getByRole("textbox", { name: "Edit follow-up 1" }), "Updated follow-up");
  await press("Save");
  expect(await screen.findByTitle("Updated follow-up")).toBeVisible();
  await press("Cancel follow-up 1");
  await waitFor(() => {
    expect(screen.queryByTitle("Updated follow-up")).toBeNull();
  });
  expect(bodies(base + "/queue/31", "PATCH")).toEqual([{ text: "Updated follow-up" }]);
  expect(bodies(base + "/queue/31", "DELETE")).toHaveLength(1);
});

const flags: WorkspaceFlagsReply = {
  workspacePreview: true,
  previewSendEnabled: true,
  selectionWritesEnabled: false,
  activeModel: {
    id: "copilot-luna-xhigh",
    label: "Luna · Extra high",
    vendor: "OpenAI",
    family: "GPT-6 Luna",
    route: "via Copilot",
    thinking: "Extra high",
  },
  catalogAlternatives: [],
};
const method = {
  id: "leveraged-loans/loan-terms",
  pluginId: "leveraged-loans",
  pluginName: "Leveraged Loans",
  name: "Loan terms",
  method: "cp-4-legal-covenant-interpreter",
  callable: true,
  verificationStatus: "verified",
  label: "verified",
  withheldReason: null,
} as const satisfies VerifiedMethodItem;

it.each([
  { width: 1024, workspace: false },
  { width: 1024, workspace: true },
  { width: 1280, workspace: false },
  { width: 1280, workspace: true },
  { width: 1360, workspace: true },
  { width: 1440, workspace: true },
])(
  "EX-20E-06 renders skill distinctions at $width px (workspace $workspace)",
  async ({ width, workspace }) => {
    let viewport = width;
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: viewport >= Number(/min-width: (\d+)px/u.exec(query)?.[1] ?? Infinity),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    H.mockFetch((input) => {
      const path = H.urlOf(input);
      if (path === base)
        return H.jsonReply(
          H.makeSession({
            queued: {
              paused: false,
              pauseCause: null,
              items: [
                {
                  id: 31,
                  position: 1,
                  body: "Review funding",
                  topicIds: [],
                  acceptPrivate: false,
                  createdAt: "",
                },
              ],
            },
          }),
        );
      if (path.startsWith("/connected/iq/skills?"))
        return H.jsonReply({
          verifiedMethods: [
            method,
            {
              ...method,
              id: "amendment",
              name: "Amendment check",
              verificationStatus: "changed_since_verified",
              label: "unverified",
            },
            {
              ...method,
              id: "sponsor",
              name: "Sponsor profile",
              callable: false,
              verificationStatus: "withheld",
              label: null,
              withheldReason: "no_text",
            },
          ],
          skills: [
            covenants,
            {
              ...covenants,
              id: "catalogue",
              name: "Liquidity",
              available: false,
              catalogKind: "catalog_only",
            },
          ],
        });
      return H.pendingResponse();
    });
    const { container, rerender } = render(
      <IqChat sessionId={H.TEST_SID} flags={workspace ? flags : undefined} />,
    );
    await question();
    const composer = screen.getByRole("region", { name: "Composer" });
    const trigger = button(workspace ? "Tasks" : "Inspector");
    const queueField = () => screen.getByRole("textbox", { name: "Edit follow-up 1" });
    if (workspace) {
      await press("Edit follow-up 1");
      write(queueField(), "Review funding and maturities");
    }
    fireEvent.click(trigger);
    const catalogue = within(await screen.findByRole("region", { name: "Methods and skills" }));
    for (const badge of ["Verified method", "Unverified", "Withheld", "Callable", "Catalogue"])
      expect(catalogue.getByText(badge)).toBeVisible();
    const panel = screen.getByRole(workspace ? "region" : "complementary", {
      name: workspace ? "Work area" : "Chat inspector",
    });
    const frame = workspace ? panel : panel.parentElement;
    if (workspace) expect(queueField()).toHaveValue("Review funding and maturities");
    expect(frame).toHaveClass(
      "shadow-xl",
      "min-[1280px]:static",
      "min-[1280px]:w-[min(340px,36%)]",
    );
    expect(frame?.previousElementSibling?.contains(composer) ?? false).toBe(width >= 1280);
    const findScrim = () => container.querySelector('[aria-hidden="true"][data-iq-scrim]');
    const scrim = findScrim();
    if (width < 1280) {
      expect(scrim).toBeVisible();
      expect(scrim).toHaveClass("bg-[rgba(15,23,42,0.38)]");
      expect(composer.closest("[inert]")).not.toBeNull();
      fireEvent.keyDown(button(workspace ? "Close panel" : "Close inspector"), { key: "Escape" });
      expect(trigger).toHaveFocus();
      expect(scrim).not.toBeInTheDocument();
      fireEvent.click(trigger);
      fireEvent.click(requireElement(findScrim()));
      expect(composer.closest("[inert]")).toBeNull();
      if (workspace) expect(queueField()).toHaveValue("Review funding and maturities");
    } else {
      expect(scrim).toBeNull();
      expect(within(composer).getByRole("button", { name: "Send" })).toBeVisible();
      if (width === 1280) {
        viewport = 1024;
        rerender(<IqChat sessionId={H.TEST_SID} flags={workspace ? flags : undefined} />);
        expect(findScrim()).toBeVisible();
        expect(panel.contains(document.activeElement)).toBe(true);
        fireEvent.keyDown(requireElement(document.activeElement), { key: "Escape" });
        expect(trigger).toHaveFocus();
      }
    }
  },
);

function compactViewport() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: 1024 >= Number(/min-width: (\d+)px/u.exec(query)?.[1] ?? Infinity),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
}

it("FE-M1 shows each aggregate Grill scope and removes all of them after revocation", async () => {
  const ready = chainAt(1, "stopped", 2);
  const chain = {
    ...ready,
    steps: ready.steps
      .slice(0, 1)
      .map((step) => ({ ...step, topicKey: "watchlist:1", topicLabel: null })),
  };
  const result = {
    ...stale,
    kind: "step_output",
    reviewState: "current",
    chainId: chain.id,
    stepId: "step-0",
    payload: {
      dimensions: {
        "id:iss-a": { period: "FY2025" },
        "id:iss-b": { period: "FY2024" },
        "id:iss-unknown": { event: "Results" },
      },
    },
  } as const satisfies TypedResultEnvelope;
  const poll = H.makeDeferred();
  let revoked = false;
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        H.makeSession({
          rev: revoked ? 2 : 1,
          lastSeq: revoked ? 2 : 1,
          messages: [
            H.makeMessage({
              body: revoked ? "Unavailable" : "Group revenue grew.",
              isChainStep: true,
              typedResult: revoked
                ? {
                    schemaVersion: 1,
                    resultId: result.resultId,
                    resultVersion: 3,
                    available: false,
                    status: "unavailable",
                  }
                : result,
            }),
          ],
        }),
      );
    if (path === chainsPath) return H.jsonReply({ chains: revoked ? [] : [chain] });
    if (path === "/connected/iq/topics?q=") return H.jsonReply({ issuers });
    if (path.startsWith(base + "/events?after=1&")) return poll.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const messages = within(await screen.findByRole("list", { name: "Messages" }));
  await waitFor(() => {
    expect(messages.getByLabelText("Checked evidence · Alder Foods")).toHaveTextContent("FY2025");
    expect(messages.getByLabelText("Checked evidence · Birch Rail")).toHaveTextContent("FY2024");
  });
  expect(messages.getByText("Results")).toBeVisible();
  expect(messages.queryByText(/id:iss-/u)).toBeNull();

  revoked = true;
  poll.resolve(
    H.jsonReply({
      events: [],
      lastSeq: 2,
      more: false,
      withheldResultIds: [result.resultId],
      withheldMessageIds: [result.messageId],
    }),
  );
  expect(await messages.findByText("Unavailable")).toBeVisible();
  expect(
    messages.queryByText(/Grill step answer|Alder Foods|Birch Rail|FY2025|FY2024|Results/u),
  ).toBeNull();
});

it("FE-M2 keeps compact picks and attached files from opening the Inspector", async () => {
  compactViewport();
  const attached = { id: 1, name: "Terms.pdf", mark: "public", state: "ready" };
  const upload = vi.fn<(init?: RequestInit) => Promise<Response>>(() =>
    H.jsonReply({ ...attached, rev: 2 }, 201),
  );
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        upload.mock.calls.length ? H.makeSession({ rev: 2, files: [attached] }) : H.makeSession(),
      );
    if (path === base + "/files") return upload(init);
    if (path.startsWith("/connected/iq/skills?")) return H.jsonReply({ skills: [covenants] });
    if (path.startsWith("/connected/iq/topics?"))
      return H.jsonReply({
        issuers: issuers.map((issuer) => ({ ...issuer, hasRun: true, asOf: null })),
        watchlists: [],
        sectors: { status: "ready", items: [] },
        industries: { status: "ready", items: [] },
        markets: { available: false, items: [] },
      });
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const field = await question();
  write(field, "/");
  fireEvent.click(await screen.findByRole("option", { name: /Covenants/ }));
  write(field, "@");
  fireEvent.click(await screen.findByRole("option", { name: /Alder Foods/ }));
  expect(button("Inspector")).toHaveAttribute("aria-expanded", "false");
  expect(field.closest("[inert]")).toBeNull();

  await press("Attach file");
  const file = new File(["Terms"], attached.name, { type: "application/pdf" });
  fireEvent.change(screen.getByLabelText("Attach file"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("radio", { name: "Public file" }));
  await press("Attach");
  expect(upload).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({ method: "POST", body: file }),
  );
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Attach" })).toBeNull();
  });
  expect(button("Inspector")).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByRole("textbox", { name: "Question" }).closest("[inert]")).toBeNull();
  expect(button("Send")).toBeEnabled();
});

it("FE-M2 focuses an automatic compact warning and returns focus on Escape", async () => {
  compactViewport();
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path === base + "/messages")
      return H.jsonReply({ error: "private_figure_warning", matchedCount: 1 }, 409);
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const field = await question();
  act(() => {
    field.focus();
  });
  write(field, "Does revenue cover debt service?");
  await press("Send");
  const inspector = await screen.findByRole("complementary", { name: "Chat inspector" });
  expect(within(inspector).getByText("Private figure warning")).toBeVisible();
  expect(inspector.contains(document.activeElement)).toBe(true);
  fireEvent.keyDown(requireElement(document.activeElement), { key: "Escape" });
  expect(screen.queryByRole("complementary", { name: "Chat inspector" })).toBeNull();
  expect(button("Inspector")).toHaveFocus();
});

it("FE-M3 immediately gates withheld messages and sessions while events are pending", async () => {
  const unopenedId = "d".repeat(32);
  const ordinaryId = "e".repeat(32);
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        H.makeSession({
          title: "Active chat",
          titleSource: "user",
          withheld: true,
          messages: [
            H.makeMessage({ role: "analyst", body: "Unavailable" }),
            H.makeMessage({
              id: 3,
              seq: 2,
              body: "Unavailable",
              withheld: true,
              cites: [{ source: "Withheld source", run: null, asOf: null, fileId: null }],
            }),
          ],
        }),
      );
    if (path === sessions)
      return H.jsonReply({
        sessions: [
          { id: H.TEST_SID, title: "Active chat", titleSource: "user" },
          { id: unopenedId, title: "Restricted chat", titleSource: "user", withheld: true },
          { id: ordinaryId, title: "Unavailable", titleSource: "user" },
        ].map((row) => ({ ...row, label: "public", createdAt: "2026-12-27T08:00:00Z" })),
      });
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const messages = within(await screen.findByRole("list", { name: "Messages" }));
  const [analyst, assistant] = messages.getAllByRole("article");
  expect(analyst).toHaveTextContent("Unavailable");
  expect(analyst).not.toHaveTextContent("Access to an underlying source was removed.");
  const redacted = within(requireElement(assistant ?? null));
  expect(redacted.getByText("Access to an underlying source was removed.")).toBeVisible();
  expect(redacted.queryByRole("button", { name: "Copy" })).toBeNull();
  expect(redacted.queryByText("Withheld source")).toBeNull();
  expect(screen.queryByText("Public")).toBeNull();
  const row = async (name: string) =>
    within(requireElement((await screen.findByRole("link", { name })).closest("li")));
  expect((await row("Restricted chat")).queryByRole("button", { name: "Rename chat" })).toBeNull();
  expect((await row("Active chat")).queryByRole("button", { name: "Rename chat" })).toBeNull();
  expect((await row("Unavailable")).getByRole("button", { name: "Rename chat" })).toBeEnabled();
  expect(screen.getAllByRole("button", { name: "Rename chat" })).toHaveLength(1);
});

it("FE-M3 establishes an entitlement boundary from the session flag alone", () => {
  const snapshot = H.makeSession({ withheld: true });
  const guarded = applySavedSession(EMPTY_RESULTS, snapshot, {
    requestEpoch: 0,
    authoritative: false,
  });
  expect(guarded.entitlementEpoch).toBe(1);
  expect(guarded.withheldSessionIds.has(snapshot.id)).toBe(true);
  expect(
    applySavedSession(guarded, H.makeSession(), { requestEpoch: 0, authoritative: true }),
  ).toBe(guarded);
});

it("FE-M3 ignores an authorized GET started before an untyped conflict and restores literal text", async () => {
  const poll = H.makeDeferred();
  const conflict = H.makeDeferred();
  const delayed = H.makeDeferred();
  const fresh = H.makeDeferred();
  const restricted = H.makeMessage({ body: "Restricted issuer answer." });
  const literal = H.makeMessage({ id: 3, seq: 2, body: "Unavailable" });
  const authorized = H.makeSession({ rev: 2, lastSeq: 2, messages: [restricted, literal] });
  const redacted = H.makeSession({
    ...authorized,
    messages: authorized.messages.map((message) => ({
      ...message,
      body: "Unavailable",
      withheld: true,
    })),
  });
  const loads = [H.jsonReply({ ...authorized, rev: 1 }), delayed.promise, fresh.promise];
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return loads.shift() ?? H.pendingResponse();
    if (path === base + "/messages") return conflict.promise;
    if (path.startsWith(base + "/events?after=2&")) return poll.promise;
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const transcript = within(await screen.findByRole("list", { name: "Messages" }));
  const answer = await transcript.findByText(restricted.body);
  expect(
    within(requireElement(answer.closest("article"))).getByRole("button", { name: "Copy" }),
  ).toBeEnabled();

  H.sendChatPrompt("Check the next filing.");
  await waitFor(() => {
    expect(bodies(base + "/messages")).toHaveLength(1);
  });
  poll.resolve(
    H.eventBatchReply([{ seq: 3, messageId: 3, kind: "state", body: '{"state":"complete"}' }], 3),
  );
  await waitFor(() => {
    expect(loads).toHaveLength(1);
  });
  conflict.resolve(H.jsonReply({ error: "revision_conflict", current: redacted }, 409));
  await waitFor(() => {
    expect(transcript.queryByText(restricted.body)).toBeNull();
    expect(transcript.queryByRole("button", { name: "Copy" })).toBeNull();
  });

  await act(async () => {
    delayed.resolve(H.jsonReply(authorized));
    await delayed.promise;
  });
  expect(transcript.queryByText(restricted.body)).toBeNull();
  expect(transcript.queryByRole("button", { name: "Copy" })).toBeNull();

  await waitFor(() => {
    expect(loads).toHaveLength(0);
  });
  fresh.resolve(H.jsonReply(authorized));
  const restored = within(
    requireElement((await transcript.findByText(literal.body)).closest("article")),
  );
  expect(restored.getByRole("button", { name: "Copy" })).toBeEnabled();
  expect(restored.queryByText("Access to an underlying source was removed.")).toBeNull();
});

it("FE-M4 removes clean-chat confirmation once the session gains desk history", async () => {
  const cleanId = "c".repeat(32);
  const cleanPath = sessions + "/" + cleanId;
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    if (path === base)
      return H.jsonReply(
        H.makeSession({ messages: [H.makeMessage({ body: "Prior desk answer." })] }),
      );
    if (path === cleanPath) return H.jsonReply(H.makeSession({ id: cleanId, deskHistory: false }));
    if (path === sessions && init?.method === "POST")
      return H.jsonReply({ id: cleanId, rev: 1, label: "public" }, 201);
    if (path === cleanPath + "/messages")
      return H.jsonReply({ messageId: 42, rev: 2, lastSeq: 2 }, 202);
    return H.pendingResponse();
  });
  const navigate = vi.fn();
  const { rerender } = render(<IqChat sessionId={H.TEST_SID} navigate={navigate} />);
  await screen.findByText("Prior desk answer.");
  await press("Credit OS");
  await press("Start clean");
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith("/iq/s/" + cleanId);
  });
  rerender(<IqChat sessionId={cleanId} navigate={navigate} />);
  const cleanPill = "Clean chat — prior history excluded";
  expect(await screen.findByText(cleanPill)).toBeVisible();

  await press("Credit OS");
  write(await question(), "What did the credit desk conclude?");
  await press("Send");
  await screen.findByRole("button", { name: "Stop" });
  await press("Credit OS");
  expect(button("Keep history")).toBeVisible();
  expect(screen.queryByText(cleanPill)).toBeNull();
});

it("FE-L1 and FE-L2 show readable gaps and the checked member of a watchlist", async () => {
  const watchlist = { key: "watchlist:1", name: "Credit watchlist", memberKeys: ["id:iss-a"] };
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base) return H.jsonReply(H.makeSession());
    if (path.startsWith("/connected/iq/skills?")) return H.jsonReply({ skills: [covenants] });
    if (path.startsWith("/connected/iq/topics?"))
      return H.jsonReply({
        issuers,
        watchlists: [watchlist],
        sectors: { status: "ready", items: [] },
        industries: { status: "ready", items: [] },
        markets: { available: false, items: [] },
      });
    if (path === base + "/evidence-check")
      return H.jsonReply({
        label: "use_run_with_gap",
        outcome: "use_run_with_gap",
        offers: ["use_run_with_gap", "draft_run"],
        gaps: [
          { field: "period", reason: "period_mismatch" },
          { field: "terms_version", reason: "not_recorded" },
          { field: "event", reason: "event_after_run" },
          { field: "event_date", reason: "unreadable_date" },
        ],
      });
    return H.pendingResponse();
  });
  render(<IqChat sessionId={H.TEST_SID} />);
  const field = await question();
  write(field, "/");
  fireEvent.click(await screen.findByRole("option", { name: /Covenants/ }));
  write(field, "@");
  fireEvent.click(await screen.findByRole("option", { name: /Credit watchlist/ }));
  await press("Check evidence");
  const evidence = within(await screen.findByRole("region", { name: "Evidence check" }));
  for (const text of [
    "Checked scope · Alder Foods",
    "Period does not match this run.",
    "Terms version is not recorded in this run.",
    "Event occurred after this run.",
    "Event date could not be read.",
  ])
    expect(evidence.getByText(text)).toBeVisible();
});

it("Opus #4 shows the queue pause at the workspace composer with Tasks closed", async () => {
  H.mockFetch((input) =>
    H.urlOf(input) === base
      ? H.jsonReply(
          H.makeSession({
            cosDefault: false,
            queued: {
              paused: true,
              pauseCause: "stopped",
              items: [
                {
                  id: 31,
                  position: 1,
                  body: "Check debt",
                  topicIds: [],
                  acceptPrivate: false,
                  createdAt: "",
                },
              ],
            },
          }),
        )
      : H.pendingResponse(),
  );
  render(<IqChat sessionId={H.TEST_SID} flags={flags} />);
  const composer = within(await screen.findByRole("region", { name: "Composer" }));
  expect(await composer.findByText("Queue paused. Turn Credit OS on to resume.")).toBeVisible();
  expect(composer.getByRole("button", { name: "Resume queue" })).toBeDisabled();
  expect(composer.getByRole("button", { name: "Cancel follow-up 1" })).toBeEnabled();
});

it("Opus #6 scrolls a newly loaded transcript and preserves position on return from Note", async () => {
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(900);
  const nextId = "f".repeat(32);
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === base || path === sessions + "/" + nextId) {
      const id = path === base ? H.TEST_SID : nextId;
      return H.jsonReply(H.makeSession({ id, messages: [H.makeMessage({ body: id })] }));
    }
    return H.pendingResponse();
  });
  const { rerender } = render(<IqChat sessionId={H.TEST_SID} />);
  const scrollPort = async () =>
    requireElement(
      (await screen.findByRole("list", { name: "Messages" })).closest(".overflow-y-auto"),
    );
  const transcript = await scrollPort();
  expect(transcript.scrollTop).toBe(900);
  transcript.scrollTop = 140;
  fireEvent.click(screen.getByRole("tab", { name: "Note" }));
  fireEvent.click(screen.getByRole("tab", { name: "Ask" }));
  expect((await scrollPort()).scrollTop).toBe(140);
  rerender(<IqChat sessionId={nextId} />);
  await screen.findByText(nextId);
  expect((await scrollPort()).scrollTop).toBe(900);
});

it.each([
  { position: "at the bottom", before: 400, after: 720, anchored: false },
  { position: "scrolled up", before: 120, after: 120, anchored: false },
  {
    position: "scrolled up with browser scroll anchoring",
    before: 120,
    after: 440,
    anchored: true,
  },
])(
  "P2-W4-EVAL-M1 preserves the transcript position $position when Grill details arrive",
  async ({ before, after, anchored }) => {
    compactViewport();
    const answer = "Alder Foods FY2025 cash conversion improved.";
    const chain = chainAt(1, "stopped", 2);
    const chainReply = H.makeDeferred();
    const session = H.makeSession({
      messages: [
        H.makeMessage({
          body: answer,
          isChainStep: true,
          typedResult: {
            ...stale,
            kind: "step_output",
            reviewState: "current",
            chainId: chain.id,
            stepId: "step-0",
            payload: { dimensions: { period: "FY2025" } },
          },
        }),
      ],
    });
    H.mockFetch((input) => {
      const path = H.urlOf(input);
      if (path === base) return H.jsonReply(session);
      if (path === chainsPath) return chainReply.promise;
      return H.pendingResponse();
    });
    const scrollHeight = vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(400);
    render(<IqChat sessionId={H.TEST_SID} />);
    const messages = await screen.findByRole("list", { name: "Messages" });
    const transcript = requireElement(messages.closest(".overflow-y-auto"));
    const scrollTo = vi.fn();
    Object.defineProperty(transcript, "scrollTo", { value: scrollTo });
    expect(within(messages).getByText(answer)).toBeVisible();
    expect(within(messages).queryByText("Grill step answer")).toBeNull();
    expect(transcript.scrollTop).toBe(400);
    if (before !== 400) {
      transcript.scrollTop = before;
      fireEvent.scroll(transcript);
    }

    let adjustScrollAnchor = anchored;
    scrollHeight.mockImplementation(function (this: Element) {
      if (this !== transcript || !this.textContent.includes("Grill step answer")) return 400;
      if (adjustScrollAnchor) {
        adjustScrollAnchor = false;
        this.scrollTop += 320;
      }
      return 720;
    });
    chainReply.resolve(H.jsonReply({ chains: [chain] }));
    expect(await within(messages).findByText("Grill step answer")).toBeVisible();
    expect(transcript.scrollHeight).toBe(720);
    expect(transcript.scrollTop).toBe(after);

    transcript.scrollTop = 120;
    fireEvent.scroll(transcript);
    fireEvent.click(screen.getByRole("tab", { name: "Note" }));
    fireEvent.click(screen.getByRole("tab", { name: "Ask" }));
    expect(
      within(await screen.findByRole("list", { name: "Messages" })).getByText(answer),
    ).toBeVisible();
    expect(transcript.scrollTop).toBe(120);
    expect(scrollTo).not.toHaveBeenCalled();
  },
);
