import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";
const sessions = "/connected/iq/sessions";
const sid = H.TEST_SID;
const base = `${sessions}/${sid}`;
const key = "id:example";
const direct = "set-up-issuer";
const review = "earnings-refresh";
const draft = "draft-run";
const stepPrompt = "Review maturities";
const editedPrompt = "Review next year's maturities";
const click = async (name: string | RegExp) =>
  fireEvent.click(await screen.findByRole("button", { name }));
const box = () => screen.getByRole("textbox", { name: "Question" });
const type = (value: string) => fireEvent.change(box(), { target: { value } });
const posts = (path: string) =>
  vi
    .mocked(fetch)
    .mock.calls.filter(([input, init]) => H.urlOf(input) === path && init?.method === "POST")
    .map(([, init]) => H.parseRequestBody(init));
const empty = { status: "ready", items: [] };
const skill = { stage: 0, available: true, requiresEvidenceCheck: false };
const skillOptions = [
  { ...skill, id: direct, name: direct, mode: "read", viewFirstPoints: [] },
  { ...skill, id: review, name: review, mode: "read", viewFirstPoints: ["call"] },
  { ...skill, id: draft, name: draft, mode: "draft_run", viewFirstPoints: [] },
];
const fixtures: Record<string, unknown> = {
  [base]: H.makeSession(),
  [sessions]: { sessions: [] },
  "/connected/watchlists": { watchlists: [] },
  "/connected/iq/skills": { skills: skillOptions },
  "/connected/iq/topics": {
    issuers: [
      { key, name: "Example P", hasRun: true },
      { key: "id:q", name: "Example Q" },
    ],
    watchlists: [],
    sectors: empty,
    industries: empty,
    markets: empty,
  },
};
function serve(route: (path: string, method?: string) => Promise<Response> | undefined) {
  H.mockFetch((input, init) => {
    const path = H.urlOf(input).split("?")[0] ?? "";
    const data = fixtures[path];
    return route(path, init?.method) ?? (data ? H.jsonReply(data) : H.pendingResponse());
  });
}
async function pick(trigger: string, name: string) {
  type(trigger);
  fireEvent.click(await screen.findByRole("option", { name: new RegExp(name) }));
}
H.installIqTestCleanup();
afterEach(() => {
  sessionStorage.removeItem(`iq-step-prompt:${sid}:c`);
});

const scenarios = [direct, draft, "retry", "plan", "multi", "cleared", "switched"];
it.each(scenarios)("routes and preserves the correct prompt for %s", async (scenario) => {
  const skills = scenario === "multi" ? [direct, review] : [review];
  const sendBody = { rev: 1, text: stepPrompt, topicIds: [key], skillIds: [direct] };
  const chain = { sessionId: sid, id: "c", rev: 1, mode: "auto", state: "queued", steps: [] };
  const pins = [{ key, run: "run", digest: "digest", label: "public" as const }];
  const messages = [
    H.makeMessage({ id: 1, role: "analyst", body: stepPrompt }),
    H.makeMessage({ state: "interrupted", pins, skillIds: [direct] }),
  ];
  const path = base + (scenario === "retry" ? "/messages" : "/chains/c/continue");
  const plans = `${base}/chains/plan`;
  let topicKey = key;
  serve((url, method) => {
    if (url === base && scenario === "retry") return H.jsonReply(H.makeSession({ messages }));
    if (url === plans) {
      const step = { idx: 0, skillId: review, topicKey, dependsOn: [] };
      return H.jsonReply({ mode: "auto", fitsBudget: true, steps: [step] });
    }
    if (url === `${base}/chains`) {
      if (method === "POST") return H.jsonReply(chain, 201);
      return H.jsonReply({ chains: posts(url).length ? [chain] : [] });
    }
    if (url === path) return H.jsonReply({ error: "private_figure_warning" }, 409);
  });
  const view = render(<IqChat sessionId={sid} />);
  if (scenario !== "retry") {
    const editor = await screen.findByRole("textbox", { name: "Question" });
    for (const skillId of scenario === direct || scenario === draft ? [scenario] : skills) {
      await pick("/", skillId);
    }
    await pick("@Ex", "Example P");
    if (scenario === draft) await pick("@Ex", "Example Q");
    type(stepPrompt);
    fireEvent.keyDown(editor, { key: "Enter" });
    if (scenario === draft) {
      expect(await screen.findByText("Select a single issuer to draft a run.")).toBeVisible();
      expect(editor).toHaveValue(stepPrompt);
      return;
    }
    if (scenario === direct) {
      expect(posts(`${base}/messages`)).toEqual([
        { ...sendBody, operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown },
      ]);
      return;
    }
    await screen.findByRole("button", { name: /^Start$/ });
    expect(posts(plans)).toEqual([{ skills, topics: [key], mode: "auto" }]);
    if (scenario === "plan") type(editedPrompt);
    if (scenario === "cleared") type("");
    if (scenario === "switched") {
      await click("Remove Example P");
      expect(screen.queryByRole("button", { name: /^Start$/ })).toBeNull();
      topicKey = "id:q";
      await pick("@Ex", "Example Q");
      await click("Plan workflow");
    }
    await click(/^Start$/);
    await screen.findByRole("button", { name: /^Continue$/ });
    view.unmount();
    render(<IqChat sessionId={sid} />);
  }
  await click(scenario === "retry" ? "Retry" : /^Continue$/);
  await click("Send anyway");
  const prompt = scenario === "plan" ? editedPrompt : scenario === "multi" ? stepPrompt : "";
  const continueBody = { rev: 1, ...(prompt && { stepPrompt: prompt }) };
  const body =
    scenario === "retry"
      ? { ...sendBody, operationId: expect.stringMatching(/^[A-Za-z0-9._:-]{1,128}$/) as unknown }
      : continueBody;
  const replies = posts(path);
  expect(replies).toEqual([body, { ...body, acknowledgePrivateWarning: true }]);
  if (scenario === "retry") {
    const [initial, confirmed] = replies as { operationId: string }[];
    expect(confirmed?.operationId).not.toBe(initial?.operationId);
  }
});

it.each(["public", "private", "cancel"])("retains the pre-turn draft (%s)", async (mode) => {
  const reload = H.makeDeferred();
  serve((path, method) => {
    if (path === sessions && method === "POST") return H.jsonReply(H.makeSession(), 201);
    if (path === base) return reload.promise;
    if (path !== `${base}/files`) return;
    if (mode === "public") return H.jsonReply({ id: 1, rev: 2 }, 201);
    return H.jsonReply({ error: mode === "private" ? "label_would_rise" : "upload_failed" }, 409);
  });
  const navigate = vi.fn((path: string) => {
    view.rerender(<IqChat sessionId={path === "/iq" ? undefined : sid} navigate={navigate} />);
  });
  const view = render(<IqChat navigate={navigate} />);
  await pick("@Ex", "Example P");
  type(stepPrompt);
  await click("Attach file");
  fireEvent.change(screen.getByLabelText("Attach file"), {
    target: { files: [new File(["Desk note"], "note.txt")] },
  });
  const name = mode === "private" ? "Private file" : "Public file";
  fireEvent.click(screen.getByRole("radio", { name }));
  const editor = box();
  await click(/^Attach$/);
  if (mode !== "public") {
    if (mode === "cancel") await screen.findByRole("alert");
    await click(mode === "private" ? "Start a separate chat" : "Cancel");
    H.sendChatPrompt("New question");
    return waitFor(() => {
      expect(posts(sessions)).toHaveLength(2);
    });
  }
  await waitFor(() => {
    expect(navigate).toHaveBeenCalledWith(`/iq/s/${sid}`);
  });
  expect(box()).toBe(editor);
  expect(editor).toHaveValue(stepPrompt);
  expect(screen.getByRole("button", { name: "Remove Example P" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  fireEvent.keyDown(editor, { key: "Enter" });
  expect(posts(sessions)).toHaveLength(1);
  reload.resolve(Response.json(H.makeSession({ rev: 2 })));
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });
});
