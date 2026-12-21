import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as V2 from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

const BASE = `/connected/iq/sessions/${H.TEST_SID}`;
const SKILL: V2.SkillItem = {
  id: "eq",
  stage: 3,
  name: "eq",
  blurb: "R",
  mode: "read",
  topicScope: "one",
  requiresEvidenceCheck: true,
  viewFirstPoints: ["d"],
  available: true,
  slice: 2,
  unavailableReason: null,
};
const READY = { status: "ready" as const, items: [] };
const MKT = { available: false, reason: null, items: [] };
const TOPICS: V2.TopicsReply = {
  issuers: [
    { key: "id:a", name: "Issuer Alpha", asOf: null, hasRun: false },
    { key: "id:b", name: "Issuer Beta", asOf: null, hasRun: false },
  ],
  watchlists: [],
  sectors: READY,
  industries: READY,
  markets: MKT,
};
const NO_RUN: V2.EvidenceReply = {
  outcome: "use_files",
  label: "no run",
  offers: ["use_files", "draft_run"],
  gaps: [],
  runFolder: null,
};
const PLAN: V2.ChainPlanReply = {
  planKey: "k".repeat(64),
  mode: "auto",
  thesisVersionId: 1,
  evidenceOutcome: "use_run",
  holdPercent: "24.0%",
  fitsBudget: true,
  steps: [{ idx: 0, skillId: "eq", topicKey: "id:b", dependsOn: [], stepHoldPercent: "24.0%" }],
};

async function pickCmd(trigger: string, label: RegExp) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: trigger } });
  fireEvent.click(await screen.findByRole("option", { name: label }));
}

H.installIqTestCleanup();

describe("CR6 IQ chat hardening", () => {
  it("CR6-02: clears evidence on topic change and drops late checks", async () => {
    const planBodies: unknown[] = [];
    const evGate = H.makeDeferred();
    let holdEv = false;
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === BASE) return H.jsonReply(H.makeSession());
      if (u.startsWith("/connected/iq/skills")) return H.jsonReply({ skills: [SKILL] });
      if (u.startsWith("/connected/iq/topics")) return H.jsonReply(TOPICS);
      if (u === `${BASE}/chains`) return H.jsonReply({ chains: [] });
      if (u === `${BASE}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u === `${BASE}/evidence-check`) return holdEv ? evGate.promise : H.jsonReply(NO_RUN);
      if (u === `${BASE}/chains/plan`) {
        planBodies.push(H.parseRequestBody(init));
        return H.jsonReply(PLAN);
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    await pickCmd("/", /eq/);
    await pickCmd("@", /Issuer Alpha/);
    fireEvent.click(screen.getByRole("button", { name: "Check evidence" }));
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Remove Issuer Alpha" }));
    expect(screen.queryByRole("region", { name: "Evidence check" })).toBeNull();
    await pickCmd("@", /Issuer Beta/);
    fireEvent.click(screen.getByRole("button", { name: "Plan workflow" }));
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    const firstPlan = planBodies[0] as { topics?: string[]; evidenceOutcome?: unknown };
    expect(firstPlan.topics).toEqual(["id:b"]);
    expect(firstPlan.evidenceOutcome).toBeUndefined();

    holdEv = true;
    fireEvent.click(screen.getByRole("button", { name: "Remove Issuer Beta" }));
    await pickCmd("@", /Issuer Alpha/);
    fireEvent.click(screen.getByRole("button", { name: "Check evidence" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove Issuer Alpha" }));
    await pickCmd("@", /Issuer Beta/);
    evGate.resolve(Response.json(NO_RUN));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Check evidence" })).toBeEnabled();
    });
    expect(screen.queryByRole("region", { name: "Evidence check" })).toBeNull();
  });

  it("CR6-03: locks composer during initial send and allows drafting while running", async () => {
    const sendGate = H.makeDeferred();
    const sentBodies: unknown[] = [];
    const warn = { error: "private_figure_warning", matchedCount: 1, scanIncomplete: false };
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === BASE) return H.jsonReply(H.makeSession());
      if (u === `${BASE}/chains`) return H.jsonReply({ chains: [] });
      if (u === `${BASE}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u === `${BASE}/messages`) {
        const body = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        sentBodies.push(body);
        return body.acknowledgePrivateWarning
          ? H.jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202)
          : sendGate.promise;
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    const box = await screen.findByRole("textbox");
    H.sendChatPrompt("Secret 42.5");
    expect(box).toBeDisabled();
    fireEvent.change(box, { target: { value: "Edited safe text" } });
    expect(box).toHaveValue("Secret 42.5");
    sendGate.resolve(Response.json(warn, { status: 409 }));
    expect(await screen.findByText("Private figure warning")).toBeVisible();
    expect(box).toBeDisabled();
    expect(box).toHaveValue("Secret 42.5");
    fireEvent.click(screen.getByRole("button", { name: "Send anyway" }));
    await waitFor(() => {
      expect(sentBodies).toHaveLength(2);
    });
    expect(sentBodies[1]).toEqual({
      rev: 1,
      text: "Secret 42.5",
      acknowledgePrivateWarning: true,
    });
    await waitFor(() => {
      expect(box).toBeEnabled();
    });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("CR6-04: serializes session creation across workflow and chat", async () => {
    const createGate = H.makeDeferred();
    let createCalls = 0;
    let view: ReturnType<typeof render> | null = null;
    const nav = vi.fn((path: string) => {
      if (path.startsWith("/iq/s/")) {
        view?.rerender(<IqChat sessionId={path.slice(6)} navigate={nav} />);
      }
    });
    H.mockFetch((input) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions") {
        createCalls += 1;
        return createCalls === 1
          ? createGate.promise
          : H.jsonReply({ id: H.TEST_SID, label: "public", rev: 1 }, 201);
      }
      if (u.startsWith("/connected/iq/skills")) return H.jsonReply({ skills: [SKILL] });
      if (u.startsWith("/connected/iq/topics")) return H.jsonReply(TOPICS);
      if (u === `${BASE}/chains`) return H.jsonReply({ chains: [] });
      if (u === `${BASE}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u === `${BASE}/chains/plan`) return H.jsonReply(PLAN);
      if (u === `${BASE}/messages`) {
        return H.jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
      }
      return H.pendingResponse();
    });
    view = render(<IqChat navigate={nav} />);
    await pickCmd("/", /eq/);
    await pickCmd("@", /Issuer Beta/);
    fireEvent.click(screen.getByRole("button", { name: "Plan workflow" }));
    expect(createCalls).toBe(1);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "Race message" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(createCalls).toBe(1);
    createGate.resolve(Response.json({ id: H.TEST_SID, label: "public", rev: 1 }, { status: 201 }));
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    expect(createCalls).toBe(1);
    expect(screen.getByRole("button", { name: "Start" })).toBeEnabled();
    expect(box).toBeEnabled();

    view.rerender(<IqChat key={2} navigate={nav} />);
    H.sendChatPrompt("New chat prompt");
    await waitFor(() => {
      expect(nav).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    });
    await waitFor(() => {
      expect(screen.getByRole("textbox")).toBeEnabled();
    });
  });

  it("CR6-05: ignores duplicate turn insertion when reload beats send reply", async () => {
    const sendGate = H.makeDeferred();
    const pollGate = H.makeDeferred();
    let gets = 0;
    let polls = 0;
    const sentRevs: number[] = [];
    const reloaded = H.makeSession({
      rev: 3,
      lastSeq: 3,
      messages: [
        H.makeMessage({ id: -10, seq: 1, role: "analyst", body: "Check ratio" }),
        H.makeMessage({ id: 10, seq: 2, body: "Final answer." }),
      ],
    });
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === BASE) {
        gets += 1;
        return H.jsonReply(gets === 1 ? H.makeSession({ rev: 1, lastSeq: 1 }) : reloaded);
      }
      if (u === `${BASE}/chains`) return H.jsonReply({ chains: [] });
      if (u === `${BASE}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u.startsWith(`${BASE}/events`)) {
        polls += 1;
        return polls === 1 ? pollGate.promise : H.pendingResponse();
      }
      if (u === `${BASE}/messages`) {
        sentRevs.push(H.parseMsgBody(init).rev);
        return sentRevs.length === 1
          ? sendGate.promise
          : H.jsonReply({ rev: 4, messageId: 11, lastSeq: 4 }, 202);
      }
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    H.sendChatPrompt("Check ratio");
    const doneBody = JSON.stringify({ state: "complete", rev: 3 });
    pollGate.resolve(
      H.eventBatchReply([{ seq: 3, messageId: 10, kind: "state", body: doneBody }], 3),
    );
    expect(await screen.findByText("Final answer.")).toBeVisible();
    sendGate.resolve(Response.json({ rev: 2, messageId: 10, lastSeq: 2 }, { status: 202 }));
    await waitFor(() => {
      expect(screen.getByRole("textbox")).toBeEnabled();
    });
    expect(screen.getAllByText("Check ratio")).toHaveLength(1);
    expect(screen.queryByText("Draft")).toBeNull();
    H.sendChatPrompt("Follow-up");
    await waitFor(() => {
      expect(sentRevs).toEqual([1, 3]);
    });
  });

  it("CR6-06: clears stopping and reloads when Stop returns stopped=false", async () => {
    const sendGate = H.makeDeferred();
    let gets = 0;
    H.mockFetch((input) => {
      const u = H.urlOf(input);
      if (u === BASE) {
        gets += 1;
        return H.jsonReply(H.makeSession());
      }
      if (u === `${BASE}/chains`) return H.jsonReply({ chains: [] });
      if (u === `${BASE}/run-drafts`) return H.jsonReply({ drafts: [] });
      if (u === `${BASE}/messages`) return sendGate.promise;
      if (u === `${BASE}/stop`) return H.jsonReply({ stopped: false });
      return H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    H.sendChatPrompt("Will fail");
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => {
      expect(gets).toBe(2);
    });
    sendGate.resolve(
      Response.json({ error: "runtime_unavailable", message: "Runtime off." }, { status: 409 }),
    );
    expect(await screen.findByText("Runtime off.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });
});
