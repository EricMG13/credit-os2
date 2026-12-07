import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import {
  ANNUAL_SUMMARY,
  SNAPSHOT_CONTEXT,
  setUpConnectedPage,
  standingApart,
  toContext,
  toPurpose,
} from "./connectedTesting";

setUpConnectedPage();
const file = new File(["filing"], "annual.txt", { type: "text/plain" });
const telecom = "Telecommunications";
const software = "Software / Services";
const L1_OF: Record<string, string> = { [telecom]: "Communications", [software]: "Technology" };
const CAT = {
  l1: ["Communications", "Technology"],
  l2ByL1: { Communications: ["Telecommunications"], Technology: ["Software / Services"] },
};
const json = (v: unknown) => Promise.resolve(Response.json(v));
const reply = (s: string, matchState = "unique") =>
  json({ matchState, classification: { suggestedSector: s, l1: L1_OF[s] }, catalog: CAT });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

function mockFetch(matchImpl: (url: string) => Promise<Response>) {
  const urls: string[] = [];
  const replies: Record<string, unknown> = {
    "/connected/context": SNAPSHOT_CONTEXT,
    "/api/submissions": { id: "s1" },
    "/api/submissions/s1/files?name=annual.txt": { name: file.name },
    "/api/submissions/s1/reading": { documents: ANNUAL_SUMMARY.documents, ignored: [], error: "" },
    "/api/submissions/s1/summary": ANNUAL_SUMMARY,
  };
  const fetchReply = (p: string) => {
    if (p.startsWith("/connected/market/match")) {
      urls.push(p);
      return matchImpl(p);
    }
    if (p.startsWith("/api/issuers/")) return json({ latest_run: "", runs: 0, latest_as_of: "" });
    if (Object.hasOwn(replies, p)) return json(replies[p]);
    throw new Error(`Unexpected request ${p}`);
  };
  vi.stubGlobal("fetch", standingApart(fetchReply));
  return urls;
}

async function enterContext(name?: string, reenter = false) {
  if (reenter) click(/Documents/);
  const box = await screen.findByLabelText("Issuer name");
  if (name !== undefined) fireEvent.change(box, { target: { value: name } });
  if (!reenter) {
    change("As-of date", "2026-10-31");
    change("Your name", "Ana L");
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  }
  await toPurpose();
  await toContext();
}
const openDetails = () => fireEvent.click(screen.getByRole("heading", { name: "Issuer details" }));
const sector = () => screen.getByLabelText("Sector");

it("prefills unique match, syncs L1/L2, preserves manual edit & invalidates review", async () => {
  const urls = mockFetch(() => reply(telecom));
  render(<ConnectedApp path="/start" search="?issuer=Acme%20Holdings" mode="live" />);
  expect(await screen.findByLabelText("Issuer name", {}, { timeout: 5000 })).toHaveValue(
    "Acme Holdings",
  );
  expect(urls).toHaveLength(0);
  await enterContext();
  openDetails();
  await waitFor(() => expect(sector()).toHaveValue(telecom));
  expect(screen.getByText("Suggested from RV Book — editable")).toBeVisible();
  expect(screen.getByLabelText("Sector level 1")).toHaveValue("Communications");
  expect(screen.getByLabelText("Sector level 2")).toHaveValue("Telecommunications");
  click("Review run");
  fireEvent.click(await screen.findByRole("checkbox", { name: /Approve:/ }));
  click("Edit context");
  change("Sector level 1", "Technology");
  change("Sector level 2", "Software / Services");
  expect(sector()).toHaveValue(software);
  expect(screen.getByLabelText("Sector level 2")).toHaveValue("Software / Services");
  expect(screen.queryByText("Suggested from RV Book — editable")).toBeNull();
  click("Review run");
  expect(await screen.findByRole("checkbox", { name: /Approve:/ })).not.toBeChecked();
});

it("discards superseded responses and leaves Sector blank when the next match is stale", async () => {
  let resolveFirst!: (res: Response) => void;
  const urls = mockFetch((u) =>
    u.includes("Acme")
      ? new Promise<Response>((r) => (resolveFirst = r))
      : reply(software, u.includes("Gamma") ? "stale" : "unique"),
  );
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  await waitFor(() => {
    expect(urls).toHaveLength(1);
  });
  await enterContext("Beta", true);
  await waitFor(() => expect(sector()).toHaveValue(software));
  await act(() => reply(telecom).then(resolveFirst));
  expect(sector()).toHaveValue(software);
  await enterContext("Gamma", true);
  openDetails();
  expect(
    await screen.findByText("RV Book is stale — confirm or enter sector manually"),
  ).toBeVisible();
  expect(sector()).toHaveValue("");
}, 15_000);

it("fires zero /connected/market/match requests in synthetic mode", async () => {
  const urls = mockFetch(() => reply(telecom));
  render(<ConnectedApp path="/start" mode="synthetic" />);
  await enterContext("Acme");
  await act(() => new Promise((r) => setTimeout(r, 300)));
  expect(urls).toHaveLength(0);
}, 15_000);
