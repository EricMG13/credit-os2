import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { SessionReply } from "./api";
import { checkEvidence } from "./apiV2";
import { IqChat } from "./IqChat";
import * as H from "./iqTestHelpers";

const sessionPath = `/connected/iq/sessions/${H.TEST_SID}`;
const notePath = "/connected/iq/notes/17";
const answer = "Liquidity is adequate.";
const dimensions = {
  scope: "verified",
  event_id: "not_supplied",
  event_date: "not_supplied",
  period: "mismatch",
  instrument: "not_supplied",
  terms_version: "not_applicable",
} as const;

H.installIqTestCleanup();
afterEach(() => {
  window.history.replaceState(null, "", "/");
});

function serve(session: SessionReply, extra: Record<string, unknown> = {}) {
  H.mockFetch((input, init) => {
    const path = H.urlOf(input).split("?")[0] ?? "";
    if (path === sessionPath) return H.jsonReply(session);
    if (path === `${sessionPath}/messages` && init?.method === "POST") {
      return H.jsonReply({ rev: 2, messageId: 4, lastSeq: 2 }, 202);
    }
    const reply = extra[path];
    return reply === undefined ? H.pendingResponse() : H.jsonReply(reply);
  });
}

const calls = (path: string) =>
  vi.mocked(fetch).mock.calls.filter(([input]) => H.urlOf(input) === path);
const button = (name: string) => screen.getByRole("button", { name, exact: true });
const select = (name: string) => fireEvent.click(screen.getByRole("tab", { name, exact: true }));

it.each([false, true])("sends search choices with web lock %s", async (webLocked) => {
  serve(H.makeSession({ webLocked, webLockReason: webLocked ? "File scan incomplete" : null }));
  render(<IqChat sessionId={H.TEST_SID} />);
  const web = await screen.findByRole("button", { name: "Web search" });
  expect(web).toHaveAttribute("aria-pressed", "false");
  if (webLocked) {
    expect(web).toBeDisabled();
    expect(screen.getByText("File scan incomplete")).toBeVisible();
  }
  fireEvent.click(web);
  fireEvent.click(button("Credit OS"));
  expect(button("Credit OS")).toHaveAttribute("aria-pressed", "false");
  expect(web).toHaveAttribute("aria-pressed", String(!webLocked));
  H.sendChatPrompt("How much cash is available?");
  await waitFor(() => {
    const [post] = calls(`${sessionPath}/messages`);
    expect(post).toBeDefined();
    expect(H.parseRequestBody(post?.[1])).toEqual({
      rev: 1,
      text: "How much cash is available?",
      cosEnabled: false,
      ...(webLocked ? {} : { webEnabled: true }),
    });
  });
});

it("renders retained provenance and evidence breakdowns and focuses Sources", async () => {
  serve(
    H.makeSession({
      messages: [
        H.makeMessage({
          body: answer,
          provenance: [{ id: "claim-1", kind: "Cited" }],
          hasUncheckedProse: true,
        }),
      ],
      toolEvents: [
        {
          id: 3,
          messageId: 2,
          seqKey: "2:1",
          toolName: "run_figures",
          phase: "end",
          outcome: "ok",
          at: "2026-12-23T00:00:00Z",
          evidenceBreakdown: { dimensions },
        },
      ],
    }),
  );
  render(<IqChat sessionId={H.TEST_SID} />);
  expect(await screen.findByText("Analyst prose — unchecked")).toBeVisible();
  fireEvent.click(button("Used 1 tool"));
  const evidence = screen.getByRole("region", { name: "Evidence breakdown" });
  expect(within(evidence).getByText("Mismatch")).toBeVisible();
  fireEvent.click(button("Cited"));
  expect(screen.getByRole("tab", { name: "Sources", selected: true })).toHaveFocus();
});

it("loads the linked note on first visit and appends to its unsaved draft", async () => {
  serve(
    H.makeSession({
      ideaId: 17,
      messages: [H.makeMessage({ body: answer })],
      staleness: { deltaBps: "45", summary: "Spread widened from 340 to 385 bps." },
    }),
    {
      [notePath]: {
        id: 17,
        rev: 1,
        status: "draft",
        title: "Liquidity review",
        text: "Original draft.",
        mnpi_label: "public",
      },
    },
  );
  render(<IqChat sessionId={H.TEST_SID} />);
  const add = await screen.findByRole("button", { name: "Add to note" });
  expect(calls(notePath)).toHaveLength(0);
  expect(calls("/connected/iq/notes")).toHaveLength(0);
  select("Note");
  expect(await screen.findByRole("heading", { name: "Review suggested (+45 bps)" })).toBeVisible();
  const draft = screen.getByRole("textbox", { name: "Note text" });
  fireEvent.change(draft, { target: { value: "Unsaved edit." } });
  select("Ask");
  expect(screen.queryByRole("textbox", { name: "Note text" })).toBeNull();
  fireEvent.click(add);
  expect(screen.getByRole("textbox", { name: "Note text" })).toBe(draft);
  await waitFor(() => {
    expect(draft).toHaveValue("Unsaved edit.\n\nLiquidity is adequate.");
  });
  expect(button("Save draft")).toBeEnabled();
  expect(calls(notePath)).toHaveLength(1);
});

it("prefills a contextual question without submitting or looking up the issuer", () => {
  window.history.replaceState(null, "", "/iq?issuer=Cafe%20Holdings&prompt=What%20changed%3F");
  H.mockFetch(H.pendingResponse);
  render(<IqChat />);
  expect(screen.getByRole("textbox", { name: "Question" })).toHaveValue("What changed?");
  expect(vi.mocked(fetch).mock.calls.map(([input]) => H.urlOf(input))).toEqual([
    "/connected/iq/sessions",
  ]);
});

it("uses the structured evidence endpoint when a dimension is supplied", async () => {
  const reply = { dimensions };
  H.mockFetch(() => H.jsonReply(reply));
  const query = { issuerKey: "id:cafe", period: "FY 2026", terms_version: "1" };
  expect(await checkEvidence(H.TEST_SID, query)).toEqual(reply);
  const [post] = calls("/connected/iq/evidence");
  expect(H.parseRequestBody(post?.[1])).toEqual(query);
});
