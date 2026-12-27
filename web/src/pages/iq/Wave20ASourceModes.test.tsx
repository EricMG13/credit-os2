import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

H.installIqTestCleanup();
const sessions = "/connected/iq/sessions";
const base = `${sessions}/${H.TEST_SID}`;
const cleanId = "c".repeat(32);
const prompt = "What is Alder's 2027 guidance?";
const deskHistory = H.makeMessage({ body: "Guidance from the prior desk run." });
const issuers = [
  { issuerKey: "id:alder-foods", name: "Alder Foods" },
  { issuerKey: "id:alder-packaging", name: "Alder Packaging" },
];
const question = () => screen.findByRole("textbox", { name: "Question" });
const click = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const posts = (path: string) =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([input, init]) => H.urlOf(input) === path && init?.method === "POST")
    .map(([, init]) => H.parseRequestBody(init));
const sends = () => posts(`${base}/messages`);
const accepted = () => H.jsonReply({ rev: 2, messageId: 4, lastSeq: 2 }, 202);
const banner = "Retained desk history in scope — not a clean chat";
const internalOnly = "Send using Credit OS only";
const capabilities = { queue: true, memory: true, fork: false, webSearch: true };

function open(
  session: Partial<SessionReply> = {},
  routes: (path: string, init?: RequestInit) => Promise<Response> | undefined = () => undefined,
) {
  H.mockFetch((input, init) => {
    const path = H.urlOf(input);
    const reply = routes(path, init);
    if (reply) return reply;
    if (path === base) return H.jsonReply(H.makeSession({ capabilities, ...session }));
    if (path === `${base}/chains`) return H.jsonReply({ chains: [] });
    if (path === `${base}/run-drafts`) return H.jsonReply({ drafts: [] });
    return H.pendingResponse();
  });
  const navigate = vi.fn();
  return { ...render(<IqChat sessionId={H.TEST_SID} navigate={navigate} />), navigate };
}

it("EX-20A-FE-01 starts an empty chat with Credit OS off and the draft unsent", async () => {
  const { navigate, rerender } = open({ messages: [deskHistory], label: "private" }, (path) => {
    if (path === sessions) return H.jsonReply({ id: cleanId, rev: 1, label: "public" }, 201);
    if (path === `${sessions}/${cleanId}`) return H.jsonReply(H.makeSession({ id: cleanId }));
  });
  fireEvent.change(await question(), { target: { value: prompt } });
  await click("Credit OS");
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  await click("Start clean");
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${cleanId}`);
  });
  rerender(<IqChat sessionId={cleanId} navigate={navigate} />);
  expect(await question()).toHaveValue(prompt);
  expect(screen.getByRole("button", { name: "Credit OS" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.queryByText(deskHistory.body)).toBeNull();
  expect(sends()).toEqual([]);
  expect(posts(`${sessions}/${cleanId}/messages`)).toEqual([]);
});

it.each([false, true])(
  "EX-20A-FE-01 keeps history and restores disclosure (server choice %s)",
  async (serverChoice) => {
    const session = { messages: serverChoice ? [] : [deskHistory], label: "private" as const };
    const { unmount } = open(session, (path) => {
      if (path !== `${base}/messages`) return;
      if (serverChoice && sends().length === 1)
        return H.jsonReply(
          { error: "clean_mode_choice_required", defaultAction: "start_clean" },
          409,
        );
      return H.jsonReply({ rev: 2, messageId: 4, lastSeq: 2, retainedHistoryScope: true }, 202);
    });
    fireEvent.change(await question(), { target: { value: prompt } });
    await click("Credit OS");
    if (serverChoice) await click("Send");
    expect(await screen.findByRole("button", { name: "Start clean" })).toBeVisible();
    await click("Keep history");
    expect(await question()).toHaveValue(prompt);
    expect(screen.getByText(banner)).toBeVisible();
    expect(sends()).toHaveLength(serverChoice ? 1 : 0);
    await click("Send");
    expect(sends().at(-1)).toEqual({
      rev: 1,
      text: prompt,
      cosEnabled: false,
      retainHistory: true,
    });
    unmount();
    open({ label: "private", retainedHistoryScope: true }, (path) =>
      path === `${base}/messages` ? accepted() : undefined,
    );
    expect(await screen.findByText(banner)).toBeVisible();
    fireEvent.change(await question(), { target: { value: prompt } });
    await click("Send");
    expect(sends()).toEqual([{ rev: 1, text: prompt, cosEnabled: false, retainHistory: true }]);
  },
);

const unavailable = "Web search is not enabled in this workbench.";
it.each([
  ["web_search_unavailable", "web_search_disabled", true, true, unavailable],
  ["web_search_unavailable", "web_search_disabled", false, false, unavailable],
  [
    "settings_unreadable",
    "settings_unreadable",
    true,
    false,
    "Web search is unavailable because workspace settings could not be verified.",
  ],
  [
    "web_search_locked",
    "file_scan_incomplete",
    true,
    false,
    "Web search is locked because an attachment scan is incomplete.",
  ],
  ["web_search_locked", "private_session", true, true, "Web search is locked in private chats"],
] as const)(
  "EX-20A-FE-02 shows %s / %s (Credit OS %s)",
  async (error, reason, cos, allowInternalOnly, message) => {
    open({}, (path) => {
      if (path !== `${base}/messages`) return;
      return sends().length === 1
        ? H.jsonReply({ error, reason, allowInternalOnly }, 409)
        : accepted();
    });
    await click("Web search");
    if (!cos) await click("Credit OS");
    H.sendChatPrompt(prompt);
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(await question()).toHaveValue(prompt);
    expect(sends()).toEqual([
      { rev: 1, text: prompt, webEnabled: true, ...(cos ? {} : { cosEnabled: false }) },
    ]);
    if (allowInternalOnly) {
      await click(internalOnly);
      expect(sends()[1]).toEqual({ rev: 1, text: prompt, webEnabled: false });
    } else {
      expect(screen.queryByRole("button", { name: internalOnly })).toBeNull();
    }
  },
);

it("EX-20A-FE-03a picks the named issuer and preserves the exact draft until Send", async () => {
  open({}, (path) => {
    if (path !== `${base}/messages`) return;
    return sends().length === 1
      ? H.jsonReply({ error: "ambiguous_issuer", candidates: issuers }, 409)
      : accepted();
  });
  const draft = `  ${prompt}  `;
  await question();
  H.sendChatPrompt(draft);
  await click("Alder Foods");
  expect(screen.getByRole("button", { name: "Remove Alder Foods" })).toBeVisible();
  expect(await question()).toHaveValue(draft);
  expect(sends()).toHaveLength(1);
  await click("Send");
  expect(sends()[1]).toEqual({ rev: 1, text: prompt, topicIds: [issuers[0]?.issuerKey] });
});

it.each(["terms gap", "single issuer", "two issuers"])(
  "EX-20A-FE-03b binds readiness through plan, start and rerun (%s)",
  async (scenario) => {
    const selected = issuers.slice(0, scenario === "two issuers" ? 2 : 1);
    const topics = selected.map(({ issuerKey }) => issuerKey);
    const receiptIds = Object.fromEntries(topics.map((key) => [key, `receipt-${key}`]));
    const termsVersion = scenario === "terms gap" ? "DOC-X1" : "DOC-P1";
    const steps = topics.map((topicKey, idx) => ({
      idx,
      topicKey,
      skillId: "covenants",
      dependsOn: [],
      stepHoldPercent: null,
    }));
    const plan = {
      planKey: "plan",
      mode: "auto",
      steps,
      evidenceOutcome: "use_run",
      fitsBudget: true,
      holdPercent: null,
    };
    const chain = {
      ...plan,
      id: "chain",
      sessionId: H.TEST_SID,
      rev: 1,
      state: "ready",
      steps: steps.map((step) => ({ ...step, state: "ready" })),
      thesisDrift: { pinnedN: 1, latestN: 2, stale: true },
    };
    const check = `${base}/evidence-check`;
    const ready = { status: "ready", items: [] };
    open({}, (path, init) => {
      if (path.startsWith("/connected/iq/skills"))
        return H.jsonReply({
          skills: [
            {
              id: "covenants",
              name: "Covenants",
              stage: 3,
              blurb: "Review terms",
              mode: "read",
              topicScope: "many",
              requiresEvidenceCheck: true,
              viewFirstPoints: [],
              available: true,
            },
          ],
        });
      if (path.startsWith("/connected/iq/topics"))
        return H.jsonReply({
          issuers: issuers.map(({ issuerKey, name }) => ({ key: issuerKey, name, hasRun: true })),
          watchlists: [],
          sectors: ready,
          industries: ready,
          markets: { available: false, items: [] },
        });
      if (path === check) {
        const query = H.parseRequestBody(init) as { issuerKey: string };
        return H.jsonReply({
          outcome: "use_run",
          label: "Run available",
          gaps: [],
          offers: ["use_run"],
          runFolder: "P1",
          query,
          readinessReceiptId: receiptIds[query.issuerKey],
        });
      }
      if (path === `${base}/chains/plan`)
        return scenario === "terms gap"
          ? H.jsonReply({ error: "readiness_terms_gap" }, 409)
          : H.jsonReply(plan);
      if (path === `${base}/chains` && init?.method === "POST") return H.jsonReply(chain, 201);
    });
    async function pick(trigger: string, name: string) {
      fireEvent.change(await question(), { target: { value: trigger } });
      fireEvent.click(await screen.findByRole("option", { name: new RegExp(name) }));
    }
    await pick("/", "Covenants");
    for (const { name } of selected) await pick("@", name);
    fireEvent.change(await screen.findByRole("textbox", { name: "Terms version" }), {
      target: { value: termsVersion },
    });
    await click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    expect(posts(check)).toEqual(topics.map((issuerKey) => ({ issuerKey, termsVersion })));
    const request = {
      skills: ["covenants"],
      topics,
      termsVersion,
      mode: "auto",
      ...(topics.length === 1
        ? { readinessReceiptId: receiptIds[topics[0] ?? ""] }
        : { readinessReceiptIds: receiptIds }),
    };
    await click("Plan workflow");
    expect(posts(`${base}/chains/plan`)).toEqual([request]);
    if (scenario === "terms gap") {
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "The requested terms version could not be verified.",
      );
      expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
      expect(posts(`${base}/chains`)).toEqual([]);
    } else {
      await click("Start");
      expect(posts(`${base}/chains`)).toEqual([request]);
      await click("Re-run");
      expect(posts(`${base}/chains/plan`)).toEqual([request, request]);
    }
  },
);
