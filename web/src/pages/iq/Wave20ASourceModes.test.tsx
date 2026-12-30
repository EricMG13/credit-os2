import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

it("sends in clean mode after reopening a session with no desk history", async () => {
  const messages = [
    H.makeMessage({ id: 1, role: "analyst", body: "A clean question" }),
    H.makeMessage({ id: 2, seq: 2, body: "A clean answer" }),
  ];
  open({ deskHistory: false, messages }, (path) =>
    path === `${base}/messages` ? accepted() : undefined,
  );
  await click("Credit OS");
  expect(screen.queryByRole("button", { name: "Start clean" })).toBeNull();
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  H.sendChatPrompt(prompt);
  expect(sends()).toEqual([
    {
      rev: 1,
      text: prompt,
      cosEnabled: false,
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
    },
  ]);
});

it("offers the history choice after a desk send in a previously clean session", async () => {
  open({ deskHistory: false }, (path) => (path === `${base}/messages` ? accepted() : undefined));
  fireEvent.change(await question(), { target: { value: prompt } });
  await click("Send");
  await waitFor(() => expect(screen.getByRole("button", { name: "Credit OS" })).toBeEnabled());
  await click("Credit OS");
  expect(await screen.findByRole("button", { name: "Start clean" })).toBeVisible();
});

it("allows cancelling a queued follow-up with Credit OS off", async () => {
  const queuePath = `${base}/queue`;
  const item = {
    id: 31,
    body: "Check maturities next",
    position: 1,
    topicIds: [],
    acceptPrivate: false,
    createdAt: "2026-12-27T02:00:00Z",
  };
  const empty = { items: [], paused: true, pauseCause: "stopped" };
  open({ queued: { ...empty, items: [item] } }, (path) =>
    path === `${queuePath}/31` ? H.jsonReply(empty) : undefined,
  );
  await click("Credit OS");
  expect(screen.getByRole("button", { name: "Cancel follow-up 1" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Resume queue" })).toBeDisabled();
  await click("Cancel follow-up 1");
  expect(fetch).toHaveBeenCalledWith(
    `${queuePath}/31`,
    expect.objectContaining({ method: "DELETE" }),
  );
  expect(posts(`${queuePath}/resume`)).toEqual([]);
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
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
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
    expect(sends()).toEqual([
      {
        rev: 1,
        text: prompt,
        cosEnabled: false,
        retainHistory: true,
        operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
      },
    ]);
  },
);

const unavailable = "Web search is not enabled in this workbench.";
const incompleteScan = "The private scans are incomplete.";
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
  ["web_search_locked", "file_scan_incomplete", true, false, incompleteScan],
  ["web_search_locked", "private_session", true, true, "Web search is locked in private chats"],
] as const)(
  "EX-20A-FE-02 shows %s / %s (Credit OS %s)",
  async (error, reason, cos, allowInternalOnly, message) => {
    open({}, (path) => {
      if (path !== `${base}/messages`) return;
      return sends().length === 1
        ? H.jsonReply(
            { error, reason, allowInternalOnly, ...(message === incompleteScan && { message }) },
            409,
          )
        : accepted();
    });
    await click("Web search");
    if (!cos) await click("Credit OS");
    H.sendChatPrompt(prompt);
    expect((await screen.findByRole("alert")).textContent).toBe(message);
    expect(await question()).toHaveValue(prompt);
    expect(sends()).toEqual([
      {
        rev: 1,
        text: prompt,
        webEnabled: true,
        ...(cos ? {} : { cosEnabled: false }),
        operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
      },
    ]);
    if (allowInternalOnly) {
      await click(internalOnly);
      expect(sends()[1]).toEqual({
        rev: 1,
        text: prompt,
        webEnabled: false,
        operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
      });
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
  expect(sends()[1]).toEqual({
    rev: 1,
    text: prompt,
    topicIds: [issuers[0]?.issuerKey],
    operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
  });
});

const termsGap = "Requested terms version: DOC-X1. Run terms version: DOC-P1.";
it.each(["terms gap", "single issuer", "two issuers", "readiness_stale", "readiness_required"])(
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
          ? H.jsonReply({ error: "readiness_terms_gap", message: termsGap }, 409)
          : H.jsonReply(plan);
      if (path === `${base}/chains` && init?.method === "POST")
        return scenario.startsWith("readiness_")
          ? H.jsonReply({ error: scenario }, 409)
          : H.jsonReply(chain, 201);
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
      expect((await screen.findByRole("alert")).textContent).toBe(termsGap);
      expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
      expect(posts(`${base}/chains`)).toEqual([]);
    } else {
      await click("Start");
      expect(posts(`${base}/chains`)).toEqual([request]);
      if (scenario.startsWith("readiness_")) {
        expect(await screen.findByRole("alert")).toHaveTextContent(
          scenario === "readiness_stale"
            ? "The underlying run changed."
            : "Check evidence for each selected issuer",
        );
      } else {
        await click("Re-run");
        expect(posts(`${base}/chains/plan`)).toEqual([request, request]);
      }
    }
  },
);

const check = `${base}/evidence-check`;
const planPath = `${base}/chains/plan`;
const chainsPath = `${base}/chains`;
const continuePath = `${chainsPath}/chain/continue`;
const covenant = {
  id: "covenants",
  name: "Covenants",
  stage: 3,
  blurb: "Review terms",
  mode: "read",
  topicScope: "many",
  requiresEvidenceCheck: true,
  viewFirstPoints: [],
  available: true,
};
const step = {
  idx: 0,
  topicKey: "id:a",
  skillId: "covenants",
  dependsOn: [],
  stepHoldPercent: null,
};
const plan = {
  planKey: "plan",
  mode: "auto",
  steps: [step],
  evidenceOutcome: "use_run",
  fitsBudget: true,
};
const drifted = {
  ...plan,
  id: "chain",
  sessionId: H.TEST_SID,
  rev: 1,
  state: "needs_you",
  steps: [{ ...step, state: "needs_you" }],
  thesisDrift: { pinnedN: 1, latestN: 2, stale: true },
};
const topic = (key: string, name: string) => ({ key, name, hasRun: true });
const alias = { ...topic("id:secret42", "Shared Public"), publicKey: "name:Shared Public" };
const group = { status: "ready", items: [] };
const watchlist = { key: "watchlist:wl-1", name: "Desk watchlist", memberKeys: ["id:a", "id:b"] };
const listed = {
  issuers: [topic("id:a", "Alder Foods"), topic("id:b", "Alder Packaging"), alias],
  watchlists: [watchlist],
  sectors: group,
  industries: group,
  markets: { available: false, items: [] },
};
const catalog = (path: string) => {
  if (path.startsWith("/connected/iq/topics")) return H.jsonReply(listed);
  if (path.startsWith("/connected/iq/skills")) return H.jsonReply({ skills: [covenant] });
};
async function pickOption(trigger: string, name: string) {
  fireEvent.change(await question(), { target: { value: trigger } });
  fireEvent.click(await screen.findByRole("option", { name: new RegExp(name) }));
}
async function terms(value: string) {
  fireEvent.change(await screen.findByRole("textbox", { name: "Terms version" }), {
    target: { value },
  });
}
function evidence(init?: RequestInit, outcome = "use_run") {
  const query = H.parseRequestBody(init) as { issuerKey: string; termsVersion?: string };
  return H.jsonReply({
    outcome,
    label: outcome,
    gaps: [],
    offers: [outcome],
    query,
    runFolder: outcome === "use_run" ? "P1" : null,
    readinessReceiptId: `receipt-${query.issuerKey}-${query.termsVersion ?? ""}`,
  });
}

it.each([false, true])(
  "blocks desk workflow requests with Credit OS off (history choice %s)",
  async (pending) => {
    open({ messages: pending ? [deskHistory] : [] }, (path, init) => {
      if (path === chainsPath && init?.method !== "POST") return H.jsonReply({ chains: [drifted] });
      if (path === planPath) return H.jsonReply(plan);
      if (path === continuePath)
        return H.jsonReply(
          { error: "view_first_required", missingPoints: ["direction"], chain: drifted },
          409,
        );
      return catalog(path);
    });
    await pickOption("/", "Covenants");
    await pickOption("@", "Alder Foods");
    await click("Plan workflow");
    await click("Continue");
    const save = await screen.findByRole("button", { name: "Save view-first" });
    await click("Credit OS");
    expect(Boolean(screen.queryByRole("button", { name: "Start clean" }))).toBe(pending);
    for (const name of [
      "Continue",
      "Start",
      "Check evidence",
      "Plan workflow",
      "Re-run",
      "Save view-first",
    ]) {
      const button = screen.getByRole("button", { name });
      expect(button).toBeDisabled();
      fireEvent.click(button);
    }
    const form = save.closest("form");
    if (!form) throw new Error("Expected a view-first form");
    fireEvent.submit(form);
    expect(posts(continuePath)).toHaveLength(1);
    expect(posts(planPath)).toHaveLength(1);
    for (const path of [chainsPath, check, `${base}/view-first`, `${base}/queue`])
      expect(posts(path)).toEqual([]);
  },
);

const notePath = "/connected/iq/notes/17";
const draftNote = {
  id: 17,
  rev: 1,
  status: "draft",
  title: "Alder review",
  text: "Saved",
  mnpi_label: "public",
};
const selectTab = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));

it("keeps unsaved bound note text when Start clean is requested from Ask", async () => {
  open({ ideaId: 17, messages: [deskHistory] }, (path) => {
    if (path === notePath) return H.jsonReply(draftNote);
    if (path === sessions) return H.jsonReply({ id: cleanId, rev: 1, label: "public" }, 201);
  });
  await question();
  selectTab("Note");
  const draft = await screen.findByRole("textbox", { name: "Note text" });
  fireEvent.change(draft, { target: { value: "Unsaved edits" } });
  selectTab("Ask");
  await click("Credit OS");
  await click("Start clean");
  expect(posts(sessions)).toEqual([]);
  expect(screen.getByRole("alert")).toHaveTextContent(/save or discard.*note edits/i);
  selectTab("Note");
  expect(draft).toBeVisible();
  expect(draft).toHaveValue("Unsaved edits");
});

it("keeps bound note edits made while Start clean waits for session creation", async () => {
  vi.stubGlobal("matchMedia", undefined);
  const pending = H.makeDeferred();
  const { navigate } = open({ ideaId: 17, messages: [deskHistory] }, (path, init) => {
    if (path === notePath) return H.jsonReply(draftNote);
    if (path === sessions && init?.method === "POST") return pending.promise;
  });
  await question();
  selectTab("Note");
  const draft = await screen.findByRole("textbox", { name: "Note text" });
  await click("Show Ask beside note");
  await click("Credit OS");
  await click("Start clean");
  expect(posts(sessions)).toHaveLength(1);
  fireEvent.change(draft, { target: { value: "Typed while creating the chat" } });
  await act(async () => {
    pending.resolve(Response.json({ id: cleanId, rev: 1, label: "public" }, { status: 201 }));
    await pending.promise;
  });
  expect(navigate).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent(/save or discard.*note edits/i);
  expect(draft).toBeVisible();
  expect(draft).toHaveValue("Typed while creating the chat");
});

it("preserves the direct Note tab and draft when the first send drops the query string", async () => {
  vi.stubGlobal("matchMedia", undefined);
  H.mockFetch((input) => {
    const path = H.urlOf(input);
    if (path === notePath) return H.jsonReply(draftNote);
    if (path === sessions) return H.jsonReply(H.makeSession(), 201);
    if (path === `${base}/messages`) return accepted();
    return H.pendingResponse();
  });
  const navigate = vi.fn();
  const { rerender } = render(<IqChat search="?note=17" navigate={navigate} />);
  const draft = await screen.findByRole("textbox", { name: "Note text" });
  fireEvent.change(draft, { target: { value: "Unsaved edits" } });
  await click("Show Ask beside note");
  fireEvent.change(await question(), { target: { value: prompt } });
  await click("Send");
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
  });
  rerender(<IqChat search="" sessionId={H.TEST_SID} navigate={navigate} />);
  expect(screen.getByRole("tab", { name: "Note", selected: true })).toBeVisible();
  expect(draft).toBeVisible();
  expect(draft).toHaveValue("Unsaved edits");
});

it.each([false, true])(
  "checks each entitled issuer once and forwards its receipt (aggregate %s)",
  async (aggregate) => {
    open({}, (path, init) => {
      if (path === check) {
        const { issuerKey } = H.parseRequestBody(init) as { issuerKey: string };
        return evidence(
          init,
          issuerKey === alias.publicKey || issuerKey === "id:a"
            ? "use_run"
            : aggregate
              ? "use_files"
              : "draft_run",
        );
      }
      if (path === planPath) return H.jsonReply(plan);
      if (path === chainsPath && init?.method === "POST") return H.jsonReply(drifted, 201);
      return catalog(path);
    });
    await pickOption("/", "Covenants");
    await pickOption("@", aggregate ? watchlist.name : alias.name);
    if (aggregate) await pickOption("@", "Alder Foods");
    await terms("DOC-P1");
    await click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toHaveTextContent(
      aggregate ? "use_files" : "use_run",
    );
    expect(posts(check)).toEqual(
      (aggregate ? ["id:a", "id:b"] : [alias.publicKey]).map((issuerKey) => ({
        issuerKey,
        termsVersion: "DOC-P1",
      })),
    );
    const receipt = aggregate
      ? { readinessReceiptIds: { "id:a": "receipt-id:a-DOC-P1", "id:b": "receipt-id:b-DOC-P1" } }
      : { readinessReceiptId: "receipt-name:Shared Public-DOC-P1" };
    await click("Plan workflow");
    await click("Start");
    const topics = aggregate ? [watchlist.key, "id:a"] : [alias.key];
    for (const path of [planPath, chainsPath])
      expect(posts(path)).toEqual([
        { skills: ["covenants"], topics, termsVersion: "DOC-P1", mode: "auto", ...receipt },
      ]);
  },
);

it("checks the public alias when an issuer was picked from an ambiguity refusal", async () => {
  open({}, (path, init) => {
    if (path === `${base}/messages`)
      return H.jsonReply(
        { error: "ambiguous_issuer", candidates: [{ issuerKey: alias.key, name: alias.name }] },
        409,
      );
    if (path === check) {
      const { issuerKey } = H.parseRequestBody(init) as { issuerKey: string };
      return evidence(init, issuerKey === alias.publicKey ? "use_run" : "draft_run");
    }
    return catalog(path);
  });
  await question();
  H.sendChatPrompt(prompt);
  await click(alias.name);
  await pickOption("/", "Covenants");
  await terms("DOC-P1");
  await click("Check evidence");
  expect(await screen.findByRole("region", { name: "Evidence check" })).toHaveTextContent(
    "use_run",
  );
  expect(posts(check)).toEqual([{ issuerKey: "name:Shared Public", termsVersion: "DOC-P1" }]);
});

it.each([true, false])(
  "checks an empty sector with an issuer selected (%s)",
  async (withIssuer) => {
    const sector = { key: "sector:Empty", name: "Empty sector", memberKeys: [] };
    open({}, (path, init) => {
      if (path.startsWith("/connected/iq/topics"))
        return H.jsonReply({ ...listed, sectors: { ...group, items: [sector] } });
      if (path === check) return evidence(init);
      if (path === planPath) return H.jsonReply(plan);
      return catalog(path);
    });
    await pickOption("/", "Covenants");
    if (withIssuer) await pickOption("@", "Alder Foods");
    await pickOption("@", sector.name);
    await terms("DOC-P1");
    await click("Check evidence");
    if (!withIssuer) {
      expect(await screen.findByRole("alert")).toHaveTextContent(/select an issuer or a group/i);
      expect(posts(check)).toEqual([]);
      return;
    }
    expect(await screen.findByRole("region", { name: "Evidence check" })).toHaveTextContent(
      "use_run",
    );
    expect(posts(check)).toEqual([{ issuerKey: "id:a", termsVersion: "DOC-P1" }]);
    await click("Plan workflow");
    expect(posts(planPath)).toEqual([
      {
        skills: ["covenants"],
        topics: ["id:a", "sector:Empty"],
        mode: "auto",
        termsVersion: "DOC-P1",
        readinessReceiptIds: { "id:a": "receipt-id:a-DOC-P1" },
      },
    ]);
  },
);

it("plans a stale setup chain without the composer's covenant terms", async () => {
  const step = { ...drifted.steps[0], skillId: "set-up-issuer" };
  open({}, (path) => {
    if (path === chainsPath) return H.jsonReply({ chains: [{ ...drifted, steps: [step] }] });
    if (path === planPath) return H.jsonReply({ ...plan, steps: [step] });
    return catalog(path);
  });
  await pickOption("/", "Covenants");
  await pickOption("@", "Alder Foods");
  await terms("DOC-P1");
  await click("Re-run");
  await screen.findByRole("region", { name: "Workflow plan" });
  expect(posts(planPath)).toEqual([
    { skills: ["set-up-issuer"], topics: ["id:a"], mode: "auto", evidenceOutcome: "use_run" },
  ]);
  expect(posts(check)).toEqual([]);
});

it("checks evidence again before planning a reloaded covenant chain with the requested terms", async () => {
  open({}, (path, init) => {
    if (path === chainsPath) return H.jsonReply({ chains: [drifted] });
    if (path === check) return evidence(init);
    if (path === planPath) return H.jsonReply(plan);
    return catalog(path);
  });
  await terms("DOC-P1");
  await click("Re-run");
  await screen.findByRole("region", { name: "Workflow plan" });
  expect(posts(check)).toEqual([{ issuerKey: "id:a", termsVersion: "DOC-P1" }]);
  expect(posts(planPath)).toEqual([
    {
      skills: ["covenants"],
      topics: ["id:a"],
      mode: "auto",
      termsVersion: "DOC-P1",
      readinessReceiptId: "receipt-id:a-DOC-P1",
    },
  ]);
});

it.each(["draft_run", "use_files"])(
  "only offers verified file work and clears readiness after upload (%s)",
  async (outcome) => {
    open({}, (path, init) => {
      if (path === check) return evidence(init, outcome);
      if (path === planPath) return H.jsonReply({ ...plan, evidenceOutcome: outcome });
      if (path === `${base}/files`) return H.jsonReply({ id: 1, rev: 2 }, 201);
      return catalog(path);
    });
    await pickOption("/", "Covenants");
    await pickOption("@", "Alder Foods");
    await click("Check evidence");
    const card = await screen.findByRole("region", { name: "Evidence check" });
    expect(Boolean(within(card).queryByRole("button", { name: "Work from files (no run)" }))).toBe(
      outcome === "use_files",
    );
    await click("Plan workflow");
    await screen.findByRole("region", { name: "Workflow plan" });
    await click("Attach file");
    fireEvent.change(screen.getByLabelText("Attach file"), {
      target: { files: [new File(["Note"], "note.txt")] },
    });
    fireEvent.click(screen.getByRole("radio", { name: "Public file" }));
    await click("Attach");
    await waitFor(() => {
      for (const name of ["Evidence check", "Workflow plan"])
        expect(screen.queryByRole("region", { name })).toBeNull();
    });
  },
);

it("clears a local retained-scope choice when Credit OS is restored", async () => {
  open({ messages: [deskHistory] });
  await click("Credit OS");
  await click("Keep history");
  expect(screen.getByText(banner)).toBeVisible();
  await click("Credit OS");
  expect(screen.queryByText(banner)).toBeNull();
});

it("preserves the web request when confirming a private turn", async () => {
  open({}, (path) => {
    if (path === `${base}/messages`)
      return sends().length === 1 ? H.jsonReply({ error: "label_would_rise" }, 409) : accepted();
  });
  await click("Web search");
  H.sendChatPrompt(prompt);
  await click("Turn this chat private");
  expect(sends()[1]).toEqual({
    rev: 1,
    text: prompt,
    webEnabled: true,
    acceptPrivate: true,
    operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
  });
  const [initial, confirmed] = sends() as { operationId: string }[];
  expect(confirmed?.operationId).not.toBe(initial?.operationId);
});

it("clears a source refusal when the analyst removes a skill", async () => {
  open({}, (path) => {
    if (path.startsWith("/connected/iq/skills"))
      return H.jsonReply({ skills: [{ ...covenant, requiresEvidenceCheck: false }] });
    if (path === `${base}/messages`) return H.jsonReply({ error: "web_search_unavailable" }, 409);
  });
  await pickOption("/", "Covenants");
  await click("Web search");
  H.sendChatPrompt(prompt);
  expect(await screen.findByRole("alert")).toHaveTextContent(unavailable);
  await click("Remove Covenants");
  expect(screen.queryByRole("alert")).toBeNull();
});
