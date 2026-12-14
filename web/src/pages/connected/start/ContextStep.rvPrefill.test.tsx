import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
import { chooseControl } from "./testControls";

setUpConnectedPage();
const file = new File(["filing"], "annual.txt", { type: "text/plain" });
const telecom = "Telecommunications";
const software = "Software & Tech Services";
const L1_OF: Record<string, string> = { [telecom]: "Communications", [software]: "Technology" };
const json = (v: unknown) => Promise.resolve(Response.json(v));
const cell = (text: string) => ({ text, kind: "text" });
const LOANS = [
  {
    bloombergId: cell("BL4471234"),
    figi: cell("BBG00NB1TLB1"),
    loanType: cell("Term Loan B"),
    ranking: cell("First Lien"),
    maturity: { text: "2029-06-30", kind: "date" },
    size: { text: "500", kind: "number" },
  },
  {
    bloombergId: cell("BL4471235"),
    figi: cell("BBG00NB1TLB2"),
    loanType: cell("Term Loan B"),
    ranking: cell("Second Lien"),
    maturity: { text: "2030-06-30", kind: "date" },
    size: { text: "250", kind: "number" },
  },
];
const reply = (s: string, matchState = "unique") =>
  json({
    matchState,
    classification: { suggestedSector: s, l1: L1_OF[s], l2: s, bicsL1: L1_OF[s], bicsL2: s },
    loans: LOANS,
  });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const change = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

function mockFetch(
  matchImpl: (url: string) => Promise<Response>,
  identity: Record<string, unknown> = {},
) {
  const urls: string[] = [];
  /** The context of each summary request, in order. */
  const summaries: Record<string, unknown>[] = [];
  const replies: Record<string, unknown> = {
    "/connected/context": {
      ...SNAPSHOT_CONTEXT,
      identity: { ...SNAPSHOT_CONTEXT.identity, ...identity },
    },
    "/api/submissions": { id: "s1" },
    "/api/submissions/s1/files?name=annual.txt": { name: file.name },
    "/api/submissions/s1/reading": { documents: ANNUAL_SUMMARY.documents, ignored: [], error: "" },
  };
  const fetchReply = (p: string, init?: RequestInit) => {
    if (p.startsWith("/connected/market/match")) {
      urls.push(p);
      return matchImpl(p);
    }
    if (p.startsWith("/api/issuers/")) return json({ latest_run: "", runs: 0, latest_as_of: "" });
    if (p === "/api/submissions/s1/summary") {
      const { context } = JSON.parse(init?.body as string) as { context: Record<string, unknown> };
      summaries.push(context);
      // The service's digest covers the whole context, as `folder_digest` does.
      return json({ ...ANNUAL_SUMMARY, digest: `digest:${JSON.stringify(context)}` });
    }
    if (Object.hasOwn(replies, p)) return json(replies[p]);
    throw new Error(`Unexpected request ${p}`);
  };
  vi.stubGlobal("fetch", standingApart(fetchReply));
  return Object.assign(urls, { summaries });
}

async function enterContext(name?: string, reenter = false, caseKind?: string) {
  if (reenter) click(/Documents/);
  const box = await screen.findByLabelText("Issuer name");
  if (name !== undefined) fireEvent.change(box, { target: { value: name } });
  if (!reenter) {
    change("As-of date", "2026-10-31");
    change("Your name", "Ana L");
    fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  }
  await toPurpose();
  if (caseKind) chooseControl("Case kind", caseKind);
  await toContext();
}
const openDetails = () => {
  const trigger = screen.getByRole("button", { name: /^Issuer details\b/u });
  if (trigger.getAttribute("aria-expanded") !== "true") fireEvent.click(trigger);
};
const level1 = () => screen.getByLabelText("Sector level 1");
const level2 = () => screen.getByLabelText("Sector level 2");
const optionsOf = (select: HTMLElement) =>
  [...select.querySelectorAll("option")].map((node) => node.textContent);
const loan = (id: string) => screen.getByRole("checkbox", { name: new RegExp(id) });

it(
  "prefills unique match, syncs L1/L2, preserves manual edit & invalidates review",
  { timeout: 15_000 },
  async () => {
    const urls = mockFetch(() => reply(telecom));
    render(<ConnectedApp path="/start" search="?issuer=Acme%20Holdings" mode="live" />);
    expect(await screen.findByLabelText("Issuer name", {}, { timeout: 5000 })).toHaveValue(
      "Acme Holdings",
    );
    expect(urls).toHaveLength(0);
    await enterContext();
    openDetails();
    await waitFor(() => expect(level2()).toHaveValue(telecom));
    expect(screen.getByText("Suggested from RV Book — editable")).toBeVisible();
    expect(level1()).toHaveValue("Communications");
    click("Review run");
    fireEvent.click(await screen.findByRole("checkbox", { name: /Approve:/ }));
    expect(urls.summaries.at(-1)).toMatchObject({
      identity: { sector: telecom, sector_l1: "Communications", sector_l2: telecom },
    });
    click(/^Everything Submit sends\b/u);
    click("Edit context");
    openDetails();
    change("Sector level 1", "Technology");
    expect(level2()).toHaveValue("");
    change("Sector level 2", software);
    expect(level2()).toHaveValue(software);
    expect(screen.queryByText("Suggested from RV Book — editable")).toBeNull();
    click("Review run");
    expect(await screen.findByRole("checkbox", { name: /Approve:/ })).not.toBeChecked();
    expect(urls.summaries.at(-1)).toMatchObject({
      identity: { sector: software, sector_l1: "Technology", sector_l2: software },
    });
  },
);

it("discards superseded responses and fills the sector of a stale match, with its hint", async () => {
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
  await waitFor(() => expect(level2()).toHaveValue(software));
  await act(() => reply(telecom).then(resolveFirst));
  expect(level2()).toHaveValue(software);
  await enterContext("Gamma", true);
  openDetails();
  expect(
    await screen.findByText("RV Book is stale — confirm or enter sector manually"),
  ).toBeVisible();
  await waitFor(() => expect(level2()).toHaveValue(software));
  // A stale match lists its loans, none ticked: the analyst confirms.
  expect(loan("BL4471234")).not.toBeChecked();
}, 15_000);

it("says so when the RV Book sector is not in the BICS list, and leaves the selects blank", async () => {
  mockFetch(() =>
    json({
      matchState: "unique",
      classification: { l1: "Gaming", l2: "Casinos", bicsL1: null, bicsL2: null },
      loans: [],
    }),
  );
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  expect(
    await screen.findByText(
      "RV Book sector Gaming / Casinos is not in the BICS list. Choose a sector.",
    ),
  ).toBeVisible();
  expect(level1()).toHaveValue("");
  expect(screen.getByText("The matched RV Book rows carry no loan id.")).toBeVisible();
});

it("AK-L8: level 1 lists the eleven BICS names when the match is unavailable", async () => {
  mockFetch(() => json({ matchState: "unavailable", classification: null, loans: [] }));
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  expect(optionsOf(level1())).toEqual([
    "Choose level 1",
    "Communications",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Materials",
    "Real Estate",
    "Technology",
    "Utilities",
  ]);
  expect(level2()).toBeDisabled();
});

it("AK-L9: level 2 lists the names under Technology", async () => {
  mockFetch(() => json({ matchState: "unavailable", classification: null, loans: [] }));
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  change("Sector level 1", "Technology");
  expect(optionsOf(level2())).toEqual([
    "Choose level 2",
    "Software & Tech Services",
    "Tech Hardware & Semiconductors",
  ]);
});

it("AK-L10: the request carries only the ticked loan, ids as written", async () => {
  const urls = mockFetch(() => reply(telecom));
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  await waitFor(() => expect(loan("BL4471234")).toBeChecked());
  expect(loan("BL4471235")).toBeChecked();
  fireEvent.click(loan("BL4471235"));
  click("Review run");
  await screen.findByRole("checkbox", { name: /Approve:/ });
  expect(urls.summaries.at(-1)).toMatchObject({
    identity: { loan_ids: [{ bloomberg_id: "BL4471234", figi: "BBG00NB1TLB1" }] },
  });
});

it("D429: a unique match ticks every loan only when the carried context has none; carried ones stay as carried", async () => {
  const urls = mockFetch(() => reply(telecom), {
    issuer_name: "Acme",
    loan_ids: [{ bloomberg_id: " BL4471235 ", figi: "BBG00NB1TLB2" }],
  });
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext();
  openDetails();
  await waitFor(() => expect(level2()).toHaveValue(telecom));
  expect(loan("BL4471235")).toBeChecked();
  expect(loan("BL4471234")).not.toBeChecked();
  click("Review run");
  await screen.findByRole("checkbox", { name: /Approve:/ });
  const sent = urls.summaries.at(-1) as { identity: { loan_ids: unknown[] } };
  expect(sent.identity.loan_ids).toHaveLength(1);
  expect(sent.identity.loan_ids[0]).toMatchObject({ figi: "BBG00NB1TLB2" });
});

it("words the empty loan line by the match: nothing while pending, no match, or no loan id", async () => {
  mockFetch(() => json({ matchState: "unmatched", classification: null, loans: [] }));
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  expect(screen.queryByText(/No RV Book match|carry no loan id/)).toBeNull();
  expect(await screen.findByText("No RV Book match.")).toBeVisible();
});

it("lists only loans with an id, once each, and no free-text entry", async () => {
  mockFetch(() =>
    json({
      matchState: "unique",
      classification: null,
      loans: [
        LOANS[0],
        LOANS[0],
        { bloombergId: { missing: true }, figi: { missing: true }, loanType: cell("Term Loan A") },
        { bloombergId: { missing: true }, figi: cell(" BBG00NB1TLB9 ") },
      ],
    }),
  );
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  await waitFor(() => expect(loan("BL4471234")).toBeChecked());
  const group = screen.getByRole("group", { name: "Issuer's loans in the RV Book" });
  expect(within(group).getAllByRole("checkbox")).toHaveLength(2);
  expect(within(group).queryByRole("textbox")).toBeNull();
  expect(loan("BBG00NB1TLB9")).toBeChecked();
});

it("AK-L11: the equity ticker box is there for a private case and no checkbox is", async () => {
  mockFetch(() => json({ matchState: "unavailable", classification: null, loans: [] }));
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme", false, "private");
  openDetails();
  expect(screen.getByLabelText("Equity ticker")).toBeVisible();
  expect(screen.queryByRole("checkbox", { name: /Listed equity/ })).toBeNull();
});

it("D381: listed_equity follows the equity ticker, even from a context copied with it true", async () => {
  const urls = mockFetch(
    () => json({ matchState: "unavailable", classification: null, loans: [] }),
    { listed_equity: true },
  );
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme", false, "private");
  click("Review run");
  await screen.findByRole("checkbox", { name: /Approve:/ });
  expect(urls.summaries.at(-1)).toMatchObject({ identity: { listed_equity: false } });
  click(/^Everything Submit sends\b/u);
  click("Edit context");
  openDetails();
  change("Equity ticker", "NBRG");
  click("Review run");
  await screen.findByRole("checkbox", { name: /Approve:/ });
  expect(urls.summaries.at(-1)).toMatchObject({
    identity: { ticker: "NBRG", listed_equity: true },
  });
});

it("AK-L12: a Bloomberg ticker edited after approval clears the approval and changes the digest", async () => {
  const urls = mockFetch(() =>
    json({ matchState: "unavailable", classification: null, loans: [] }),
  );
  render(<ConnectedApp path="/start" mode="live" />);
  await enterContext("Acme");
  openDetails();
  click("Review run");
  fireEvent.click(await screen.findByRole("checkbox", { name: /Approve:/ }));
  expect(screen.getByRole("checkbox", { name: /Approve:/ })).toBeChecked();
  click(/^Everything Submit sends\b/u);
  click("Edit context");
  openDetails();
  change("Bloomberg ticker", "NBRG US Equity");
  click("Review run");
  expect(await screen.findByRole("checkbox", { name: /Approve:/ })).not.toBeChecked();
  const [approved, edited] = urls.summaries.slice(-2);
  expect(approved).not.toHaveProperty("identity.bloomberg_ticker");
  expect(edited).toMatchObject({ identity: { bloomberg_ticker: "NBRG US Equity" } });
  expect(JSON.stringify(approved)).not.toBe(JSON.stringify(edited));
});

it("fires zero /connected/market/match requests in synthetic mode", async () => {
  const urls = mockFetch(() => reply(telecom));
  render(<ConnectedApp path="/start" mode="synthetic" />);
  await enterContext("Acme");
  await act(() => new Promise((r) => setTimeout(r, 300)));
  expect(urls).toHaveLength(0);
}, 15_000);
