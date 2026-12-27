import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type * as V2 from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

const BASE = `/connected/iq/sessions/${H.TEST_SID}`;
const SID2 = "22222222222222222222222222222222";
const SK0 = { id: "eq", stage: 3, name: "eq", blurb: "R", mode: "read" as const };
const SK1 = { ...SK0, topicScope: "one" as const, requiresEvidenceCheck: true, slice: 2 };
const SK2 = { ...SK1, viewFirstPoints: ["d"], available: true };
const SKILL: V2.SkillItem = { ...SK2, unavailableReason: null };
const R = { status: "ready" as const, items: [] };
const M = { available: false, reason: null, items: [] };
const ISS = [
  { key: "id:a", name: "Issuer Alpha", asOf: null, hasRun: false },
  { key: "id:b", name: "Issuer Beta", asOf: null, hasRun: false },
];
const TP: V2.TopicsReply = { issuers: ISS, watchlists: [], sectors: R, industries: R, markets: M };
const E0 = { outcome: "use_files" as const, label: "no run", gaps: [], runFolder: null };
const NO_RUN: V2.EvidenceReply = { ...E0, offers: ["use_files", "draft_run"] };
const P0 = { planKey: "k".repeat(64), mode: "auto" as const, thesisVersionId: 1 };
const P1 = { ...P0, evidenceOutcome: "use_run" as const, holdPercent: "24.0%", fitsBudget: true };
const PS = { idx: 0, skillId: "eq", topicKey: "id:b", dependsOn: [], stepHoldPercent: "24.0%" };
const PLAN: V2.ChainPlanReply = { ...P1, steps: [PS] };

const btn = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(btn(name));
const evRegion = () => screen.queryByRole("region", { name: "Evidence check" });

function baseRoutes(u: string, sid = H.TEST_SID) {
  const s = `/connected/iq/sessions/${sid}`;
  if (u === s) return H.jsonReply(H.makeSession({ id: sid }));
  if (u === `${s}/chains`) return H.jsonReply({ chains: [] });
  if (u === `${s}/run-drafts`) return H.jsonReply({ drafts: [] });
  if (u.startsWith("/connected/iq/skills")) return H.jsonReply({ skills: [SKILL] });
  if (u.startsWith("/connected/iq/topics")) return H.jsonReply(TP);
  return null;
}

async function pickCmd(trigger: string, label: RegExp) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: trigger } });
  fireEvent.click(await screen.findByRole("option", { name: label }));
}

H.installIqTestCleanup();

describe("CR6 IQ chat hardening", () => {
  it.each([403, 404])("keeps chat open when topic lookup returns %i", async (status) => {
    H.mockFetch((input) => {
      const url = H.urlOf(input);
      if (url.startsWith("/connected/iq/topics")) {
        return H.jsonReply({ error: "not_found", message: "Topics are unavailable." }, status);
      }
      return baseRoutes(url) ?? H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    const box = await screen.findByRole("textbox", { name: "Question" });
    fireEvent.change(box, { target: { value: "Compare @ExP" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Topics are unavailable.");
    expect(box).toBeVisible();
    expect(box).toHaveValue("Compare @ExP");
    fireEvent.keyDown(box, { key: "Escape" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("CR6-02: clears evidence on topic change and drops late checks", async () => {
    const planBodies: unknown[] = [];
    const evGate = H.makeDeferred();
    let holdEv = false;
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === `${BASE}/evidence-check`) return holdEv ? evGate.promise : H.jsonReply(NO_RUN);
      if (u === `${BASE}/chains/plan`) {
        planBodies.push(H.parseRequestBody(init));
        return H.jsonReply(PLAN);
      }
      return baseRoutes(u) ?? H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    await pickCmd("/", /eq/);
    await pickCmd("@", /Issuer Alpha/);
    click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    click("Remove Issuer Alpha");
    expect(evRegion()).toBeNull();
    await pickCmd("@", /Issuer Beta/);
    click("Plan workflow");
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    const firstPlan = planBodies[0] as { topics?: string[]; evidenceOutcome?: unknown };
    expect(firstPlan.topics).toEqual(["id:b"]);
    expect(firstPlan.evidenceOutcome).toBeUndefined();

    holdEv = true;
    click("Remove Issuer Beta");
    await pickCmd("@", /Issuer Alpha/);
    click("Check evidence");
    click("Remove Issuer Alpha");
    await pickCmd("@", /Issuer Beta/);
    evGate.resolve(Response.json(NO_RUN));
    await waitFor(() => {
      expect(btn("Check evidence")).toBeEnabled();
    });
    expect(evRegion()).toBeNull();

    holdEv = false;
    click("Remove Issuer Beta");
    await pickCmd("@", /Issuer Alpha/);
    click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    await pickCmd("@", /Issuer Beta/);
    expect(evRegion()).toBeNull();
    click("Plan workflow");
    await waitFor(() => {
      expect(planBodies).toHaveLength(2);
    });
    const multiPlan = planBodies[1] as { topics?: string[]; evidenceOutcome?: unknown };
    expect(multiPlan.topics).toEqual(["id:a", "id:b"]);
    expect(multiPlan.evidenceOutcome).toBeUndefined();
  });

  it("CR6-02b: aborts checkEvidence if topic changes during createSession", async () => {
    const createGate = H.makeDeferred();
    let evCalls = 0;
    const nav = vi.fn();
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions" && init?.method === "POST") return createGate.promise;
      if (u === `${BASE}/evidence-check`) {
        evCalls += 1;
        return H.jsonReply(NO_RUN);
      }
      return baseRoutes(u) ?? H.pendingResponse();
    });
    render(<IqChat navigate={nav} />);
    await pickCmd("/", /eq/);
    await pickCmd("@", /Issuer Alpha/);
    click("Check evidence");
    click("Remove Issuer Alpha");
    await pickCmd("@", /Issuer Beta/);
    createGate.resolve(Response.json({ id: H.TEST_SID, label: "public", rev: 1 }, { status: 201 }));
    await waitFor(() => {
      expect(nav).toHaveBeenCalledWith(`/iq/s/${H.TEST_SID}`);
    });
    expect(evCalls).toBe(0);
    expect(evRegion()).toBeNull();
  });

  it("CR6-03: locks composer during initial send and allows drafting while running", async () => {
    const sendGate = H.makeDeferred();
    const sentBodies: unknown[] = [];
    const warn = { error: "private_figure_warning", matchedCount: 1, scanIncomplete: false };
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === `${BASE}/messages`) {
        const body = H.parseRequestBody(init) as { acknowledgePrivateWarning?: boolean };
        sentBodies.push(body);
        return body.acknowledgePrivateWarning
          ? H.jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202)
          : sendGate.promise;
      }
      return baseRoutes(u) ?? H.pendingResponse();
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
    click("Send anyway");
    await waitFor(() => {
      expect(sentBodies).toHaveLength(2);
    });
    expect(sentBodies[1]).toEqual({
      operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown,
      rev: 1,
      text: "Secret 42.5",
      acknowledgePrivateWarning: true,
    });
    const [initial, confirmed] = sentBodies as { operationId: string }[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
    await waitFor(() => {
      expect(box).toBeEnabled();
    });
    expect(btn("Send")).toBeDisabled();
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
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === "/connected/iq/sessions" && init?.method === "POST") {
        createCalls += 1;
        return createCalls === 1
          ? createGate.promise
          : H.jsonReply({ id: SID2, label: "public", rev: 1 }, 201);
      }
      for (const sid of [H.TEST_SID, SID2]) {
        const sBase = `/connected/iq/sessions/${sid}`;
        if (u === `${sBase}/chains/plan`) return H.jsonReply(PLAN);
        if (u === `${sBase}/messages`) {
          return H.jsonReply({ rev: 2, messageId: 10, lastSeq: 2 }, 202);
        }
        const r = baseRoutes(u, sid);
        if (r) return r;
      }
      return H.pendingResponse();
    });
    view = render(<IqChat navigate={nav} />);
    await pickCmd("/", /eq/);
    await pickCmd("@", /Issuer Beta/);
    click("Plan workflow");
    expect(createCalls).toBe(1);
    expect(btn("Send")).toBeDisabled();
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "Race message" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(createCalls).toBe(1);
    createGate.resolve(Response.json({ id: H.TEST_SID, label: "public", rev: 1 }, { status: 201 }));
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    expect(createCalls).toBe(1);
    expect(nav).toHaveBeenCalledTimes(1);
    expect(nav).toHaveBeenLastCalledWith(`/iq/s/${H.TEST_SID}`);
    expect(btn("Start")).toBeEnabled();
    expect(box).toBeEnabled();

    view.rerender(<IqChat navigate={nav} />);
    H.sendChatPrompt("New chat prompt");
    await waitFor(() => {
      expect(nav).toHaveBeenCalledTimes(2);
    });
    expect(createCalls).toBe(2);
    expect(nav).toHaveBeenLastCalledWith(`/iq/s/${SID2}`);
    await waitFor(() => {
      expect(screen.getByRole("textbox")).toBeEnabled();
    });
  });

  it("CR6-05: ignores duplicate turn insertion when reload beats send reply", async () => {
    const sendGate = H.makeDeferred();
    const pollGate = H.makeDeferred();
    let [gets, polls] = [0, 0];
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
      return baseRoutes(u) ?? H.pendingResponse();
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

  it("CR6-06: scopes Stop to acknowledged turns and ignores a stale rev=1 reload", async () => {
    const sendGates = [H.makeDeferred(), H.makeDeferred()];
    const stopGate = H.makeDeferred();
    const reloadGate = H.makeDeferred();
    const stopBodies: unknown[] = [];
    let [gets, sends] = [0, 0];
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u === BASE) {
        gets += 1;
        if (gets === 1) return H.jsonReply(H.makeSession({ rev: 1 }));
        return reloadGate.promise;
      }
      if (u === `${BASE}/messages`) {
        sends += 1;
        return (sendGates[sends - 1] ?? sendGates[1])?.promise ?? H.pendingResponse();
      }
      if (u === `${BASE}/stop`) {
        stopBodies.push(H.parseRequestBody(init));
        return stopGate.promise;
      }
      return baseRoutes(u) ?? H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    H.sendChatPrompt("Will fail");
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    expect(stopBodies).toEqual([]);
    sendGates[0]?.resolve(
      Response.json({ error: "runtime_unavailable", message: "Runtime off." }, { status: 409 }),
    );
    expect(await screen.findByText("Runtime off.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    expect(btn("Send")).toBeEnabled();

    H.sendChatPrompt("Accepted turn");
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    sendGates[1]?.resolve(Response.json({ rev: 2, messageId: 10, lastSeq: 2 }, { status: 202 }));
    expect(await screen.findByText("Accepted turn")).toBeVisible();
    expect(screen.getByText("Draft")).toBeVisible();
    click("Stop");
    expect(stopBodies).toEqual([{ messageId: 10 }]);
    expect(btn("Stop")).toBeDisabled();
    stopGate.resolve(Response.json({ stopped: false }));
    await waitFor(() => {
      expect(gets).toBe(2);
      expect(btn("Stop")).toBeEnabled();
    });
    await act(async () => {
      reloadGate.resolve(Response.json(H.makeSession({ rev: 1, messages: [] })));
      await reloadGate.promise;
    });
    expect(screen.getByText("Accepted turn")).toBeVisible();
    expect(screen.getByText("Draft")).toBeVisible();
  });

  it("WB-5: sends publicKey for public evidence check and key for private", async () => {
    const evBodies: unknown[] = [];
    const planBodies: unknown[] = [];
    const mixedIssuer = {
      key: "id:secret42",
      name: "Shared Public",
      publicKey: "name:Shared Public",
      asOf: "2026-10-15",
      hasRun: true,
    };
    const mixedTp: V2.TopicsReply = { ...TP, issuers: [mixedIssuer] };
    const runEv: V2.EvidenceReply = {
      outcome: "use_run",
      label: "public",
      offers: ["use_run"],
      gaps: [],
      runFolder: "P2",
    };
    const runPlan: V2.ChainPlanReply = {
      ...PLAN,
      steps: [{ ...PS, topicKey: "id:secret42" }],
    };
    const privBase = `/connected/iq/sessions/${SID2}`;
    H.mockFetch((input, init) => {
      const u = H.urlOf(input);
      if (u.startsWith("/connected/iq/topics")) return H.jsonReply(mixedTp);
      if (u === `${BASE}/evidence-check` || u === `${privBase}/evidence-check`) {
        evBodies.push(H.parseRequestBody(init));
        return H.jsonReply(runEv);
      }
      if (u === `${BASE}/chains/plan`) {
        planBodies.push(H.parseRequestBody(init));
        return H.jsonReply(runPlan);
      }
      if (u === privBase) return H.jsonReply(H.makeSession({ id: SID2, label: "private" }));
      return baseRoutes(u) ?? baseRoutes(u, SID2) ?? H.pendingResponse();
    });
    const view = render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    await pickCmd("/", /eq/);
    await pickCmd("@", /Shared Public/);
    click("Check evidence");
    expect(await screen.findByRole("region", { name: "Evidence check" })).toBeVisible();
    expect(evBodies).toEqual([{ issuerKey: "name:Shared Public" }]);
    click("Plan workflow");
    expect(await screen.findByRole("region", { name: "Workflow plan" })).toBeVisible();
    expect(planBodies[0]).toMatchObject({ topics: ["id:secret42"] });

    view.unmount();
    render(<IqChat sessionId={SID2} />);
    await screen.findByRole("textbox");
    await pickCmd("/", /eq/);
    await pickCmd("@", /Shared Public/);
    click("Check evidence");
    await waitFor(() => {
      expect(evBodies).toHaveLength(2);
    });
    expect(evBodies[1]).toEqual({ issuerKey: "id:secret42" });
  });

  it("disables CommandMenus chip remove button while sendTurn is in flight", async () => {
    const sendGate = H.makeDeferred();
    H.mockFetch((input) => {
      const u = H.urlOf(input);
      if (u === `${BASE}/messages`) return sendGate.promise;
      return baseRoutes(u) ?? H.pendingResponse();
    });
    render(<IqChat sessionId={H.TEST_SID} />);
    await screen.findByRole("textbox");
    await pickCmd("@", /Issuer Alpha/);
    expect(btn("Remove Issuer Alpha")).toBeEnabled();
    H.sendChatPrompt("In-flight chip check");
    expect(btn("Remove Issuer Alpha")).toBeDisabled();
    sendGate.resolve(
      Response.json({ error: "runtime_unavailable", message: "Runtime off." }, { status: 409 }),
    );
    expect(await screen.findByText("Runtime off.")).toBeVisible();
    await waitFor(() => {
      expect(btn("Remove Issuer Alpha")).toBeEnabled();
    });
  });
});
