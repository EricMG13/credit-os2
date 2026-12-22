import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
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
const question = { name: "Question" };
const click = async (name: string | RegExp) =>
  fireEvent.click(await screen.findByRole("button", { name }));
const box = () => screen.getByRole("textbox", question);
const type = (value: string) => fireEvent.change(box(), { target: { value } });
const posts = (path: string) =>
  vi.mocked(fetch).mock.calls
    .filter(([input, init]) => H.urlOf(input) === path && init?.method === "POST")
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
    issuers: [{ key, name: "Example P", hasRun: true }, { key: "id:q", name: "Example Q" }],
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

it("keeps sidebar search during loading and opens the inspector for activity", async () => {
  const queries = { queries: [{ id: 1, shown: "Query" }] };
  serve((path) => (path.endsWith("/queries") ? H.jsonReply(queries) : undefined));
  const view = render(<IqChat />);
  expect(await screen.findByRole("button", { name: "Example P" })).toBeVisible();
  expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "Desk" } });
  view.rerender(<IqChat sessionId={sid} />);
  expect(screen.getByRole("status", { name: "Loading chat" })).toBeVisible();
  expect(screen.getByRole("searchbox")).toBe(search);
  expect(await screen.findByRole("region", { name: "Outbound queries" })).toBeVisible();
});

it.each([direct, review, "multi", draft])("routes %s selections on Enter", async (id) => {
  const skills = id === "multi" ? [direct, review] : [id];
  serve(() => undefined);
  render(<IqChat sessionId={sid} />);
  const editor = await screen.findByRole("textbox", question);
  for (const skill of skills) await pick("/", skill);
  await pick("@Ex", "Example P");
  if (id === draft) await pick("@Ex", "Example Q");
  type(stepPrompt);
  fireEvent.keyDown(editor, { key: "Enter" });
  if (id === draft) {
    expect(await screen.findByText("Select a single issuer to draft a run.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Remove Example Q" })).toBeVisible();
    expect(editor).toHaveValue(stepPrompt);
    return;
  }
  const expected =
    id === direct
      ? { rev: 1, text: stepPrompt, topicIds: [key], skillIds: skills }
      : { skills, topics: [key], mode: "auto", stepPrompt };
  await waitFor(() => {
    expect(posts(base + (id === direct ? "/messages" : "/chains/plan"))).toEqual([expected]);
  });
});

it.each([false, true])("preserves private-warning inputs (workflow=%s)", async (workflow) => {
  const chain = { sessionId: sid, id: "c", rev: 1, mode: "auto", state: "queued", steps: [] };
  const pins = [{ key, run: "run", digest: "digest", label: "public" as const }];
  const messages = [
    H.makeMessage({ id: 1, role: "analyst", body: stepPrompt }),
    H.makeMessage({ state: "interrupted", pins, skillIds: [direct] }),
  ];
  const path = base + (workflow ? "/chains/c/continue" : "/messages");
  serve((url) => {
    if (url === base && !workflow) return H.jsonReply(H.makeSession({ messages }));
    if (url === `${base}/chains`) return H.jsonReply({ chains: workflow ? [chain] : [] });
    if (url === path) return H.jsonReply({ error: "private_figure_warning" }, 409);
  });
  if (workflow) sessionStorage.setItem(`iq-step-prompt:${sid}:c`, stepPrompt);
  render(<IqChat sessionId={sid} />);
  await click(workflow ? /^Continue$/ : "Retry");
  await click("Send anyway");
  sessionStorage.removeItem(`iq-step-prompt:${sid}:c`);
  const body = workflow
    ? { rev: 1, stepPrompt }
    : { rev: 1, text: stepPrompt, topicIds: [key], skillIds: [direct] };
  expect(posts(path)).toEqual([body, { ...body, acknowledgePrivateWarning: true }]);
});

it.each([false, true])("retains the pre-turn draft (private=%s)", async (privateFile) => {
  const upload = H.makeDeferred();
  serve((path, method) => {
    if (path === sessions && method === "POST") return H.jsonReply(H.makeSession(), 201);
    if (path === `${base}/files`) return upload.promise;
  });
  const navigate = (path: string) => {
    const sessionId = path === "/iq" ? undefined : sid;
    view.rerender(<IqChat sessionId={sessionId} navigate={navigate} />);
  };
  const view = render(<IqChat navigate={navigate} />);
  await pick("@Ex", "Example P");
  type(stepPrompt);
  await click("Attach file");
  fireEvent.change(screen.getByLabelText("Attach file"), {
    target: { files: [new File(["Desk note"], "note.txt")] },
  });
  const name = privateFile ? "Private file" : "Public file";
  fireEvent.click(screen.getByRole("radio", { name }));
  await click(/^Attach$/);
  if (privateFile) {
    type("Question @Ex");
    upload.resolve(Response.json({ error: "label_would_rise" }, { status: 409 }));
    await click("Start a separate chat");
    H.sendChatPrompt("New question");
    await waitFor(() => {
      expect(posts(sessions)).toHaveLength(2);
    });
  } else {
    upload.resolve(Response.json({ id: 1, rev: 2 }, { status: 201 }));
    expect(await screen.findByRole("textbox", question)).toHaveValue(stepPrompt);
    expect(screen.getByRole("button", { name: "Remove Example P" })).toBeVisible();
  }
});
