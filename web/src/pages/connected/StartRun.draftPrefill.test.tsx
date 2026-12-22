import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { StartRun } from "./StartRun";
import { setUpConnectedPage, standingApart, toContext, toPurpose } from "./start/connectedTesting";
import { DOCUMENTS, FILING, summaryFor } from "./start/goldenFixtures";

setUpConnectedPage();
afterEach(() => {
  window.history.replaceState(null, "", "/");
});

const ID = "a".repeat(32);
const LOOKUP = `/connected/iq/run-drafts/${ID}`;
const ISSUER_ID_NOTICE =
  "Start Run can’t use the drafted issuer ID as-is. Review the Issuer ID below first.";
const TEMPLATE = {
  run: {
    as_of: "2025-12-31",
    pathway: "credit_snapshot",
    case_kind: "public",
    run_type: "research",
  },
  identity: { issuer_name: "", issuer_id: "" },
  pathway_profiles: {
    credit_snapshot: { typical_minutes: null, depth: 3 },
    earnings_update: { typical_minutes: null, depth: 2 },
  },
};
const AUTHORIZED = {
  id: ID,
  issuerKey: "id:xp-2",
  issuerName: "Example P",
  purpose: "earnings_update",
  label: "public",
  state: "draft",
};
const EARLIER = {
  issuer_id: "earlier-issuer",
  issuer_name: "Earlier issuer",
  context: TEMPLATE,
  files: [],
  level: "basic",
  modules: [],
  max_turns: 32,
};

function service(
  draft = () => Response.json(AUTHORIZED),
  template = TEMPLATE,
  collision?: { id: string; issuerName: string },
  latestPrior?: typeof EARLIER,
) {
  const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>((path) => {
    if (path === LOOKUP) return Promise.resolve(draft());
    if (path === "/connected/context") return Promise.resolve(Response.json(template));
    if (path === "/api/runs/earlier/inputs") return Promise.resolve(Response.json(EARLIER));
    if (latestPrior && path === `/api/issuers/${latestPrior.issuer_id}`)
      return Promise.resolve(Response.json({ latest_run: "latest" }));
    if (latestPrior && path === "/api/runs/latest/inputs")
      return Promise.resolve(Response.json(latestPrior));
    if (collision && path === `/api/issuers/${collision.id}`)
      return Promise.resolve(
        Response.json({ latest_run: "other-run", issuer_name: collision.issuerName }),
      );
    if (path.startsWith("/api/issuers/")) return Promise.resolve(Response.json({ latest_run: "" }));
    if (path === "/api/submissions") return Promise.resolve(Response.json({ id: "sub-1" }));
    if (path.startsWith("/api/submissions/sub-1/files?"))
      return Promise.resolve(Response.json({ name: FILING.name }));
    if (path === "/api/submissions/sub-1/reading")
      return Promise.resolve(Response.json({ documents: DOCUMENTS, ignored: [], error: "" }));
    if (path === "/api/submissions/sub-1/summary")
      return Promise.resolve(Response.json(summaryFor("20", ["CP-0"])));
    return Promise.resolve(Response.json({ error: "Not found." }, { status: 404 }));
  });
  vi.stubGlobal("fetch", standingApart(fetchMock));
  return fetchMock;
}

async function documentsToPurpose() {
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2025-09-30" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [FILING] } });
  await toPurpose();
}

async function reviewEarnings() {
  await toContext();
  fireEvent.change(screen.getByLabelText(/^Current period/), { target: { value: "Q3-2025" } });
  fireEvent.change(screen.getByLabelText(/^Prior period/), { target: { value: "Q2-2025" } });
  fireEvent.click(screen.getByRole("button", { name: "Review run" }));
  expect(await screen.findByRole("button", { name: "Submit run" })).toBeDisabled();
}

it("prefills the authorized draft and leaves the analyst to enter dates and submit", async () => {
  const fetchMock = service(() => Response.json({ ...AUTHORIZED, label: "private" }));
  const navigate = vi.fn();
  window.history.replaceState(
    null,
    "",
    `/start?issuer=Wrong&draft=${ID}&draft=other&purpose=credit_snapshot`,
  );
  render(<StartRun mode="live" navigate={navigate} initialIssuer="Wrong" />);
  expect(await screen.findByLabelText("Issuer name")).toHaveValue("Example P");
  expect(screen.getByLabelText("Issuer ID")).toHaveValue("xp-2");
  expect(screen.getByLabelText("As-of date")).toHaveValue("");
  expect(screen.queryByRole("button", { name: "Submit run" })).toBeNull();

  await documentsToPurpose();
  expect(screen.getByRole("radio", { name: "Earnings Update" })).toBeChecked();
  expect(screen.getByRole("button", { name: "Private", pressed: true })).toBeVisible();
  await reviewEarnings();
  const summary = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
  const answers: unknown = JSON.parse(typeof summary === "string" ? summary : "{}");
  expect(answers).toMatchObject({
    context: {
      run: { pathway: "earnings_update", run_type: "earnings", case_kind: "private" },
      identity: { issuer_id: "xp-2", issuer_name: "Example P" },
    },
  });
  expect(fetchMock.mock.calls.map(([path]) => path)).toContain(LOOKUP);
  expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/submit"))).toBe(false);
  expect(navigate).not.toHaveBeenCalled();
});

it("keeps synthetic case kind and resolves a private draft's name collision", async () => {
  const fetchMock = service(
    () =>
      Response.json({
        ...AUTHORIZED,
        issuerKey: "name:Example Z",
        issuerName: "Example Z",
        label: "private",
      }),
    { ...TEMPLATE, run: { ...TEMPLATE.run, case_kind: "synthetic" } },
    { id: "example-z", issuerName: "A different issuer" },
  );
  render(<StartRun mode="synthetic" navigate={vi.fn()} draftId={ID} />);
  expect(await screen.findByLabelText("Issuer name")).toHaveValue("Example Z");
  expect(screen.getByLabelText("Issuer ID")).toHaveValue("example-z");
  await documentsToPurpose();
  expect(screen.getByRole("button", { name: "Synthetic test case", pressed: true })).toBeVisible();
  await reviewEarnings();
  const summary = fetchMock.mock.calls.find(([path]) => path.endsWith("/summary"))?.[1]?.body;
  const answers: unknown = JSON.parse(typeof summary === "string" ? summary : "{}");
  expect(answers).toMatchObject({
    context: {
      run: { case_kind: "synthetic" },
      identity: { issuer_id: "example-z-2958f2c1", issuer_name: "Example Z" },
    },
  });
});

it("uses the issuer slug and shows a notice when the drafted ID is unsupported", async () => {
  service(() => Response.json({ ...AUTHORIZED, issuerKey: "id:desk_123" }));
  render(<StartRun mode="live" navigate={vi.fn()} draftId={ID} />);
  expect(await screen.findByLabelText("Issuer ID")).toHaveValue("example-p");
  expect(screen.getByText(ISSUER_ID_NOTICE)).toBeVisible();
  await documentsToPurpose();
  expect(screen.getByRole("radio", { name: "Earnings Update" })).toBeChecked();
});

it("restores the drafted collision ID after undoing an issuer name edit", async () => {
  service(() => Response.json({ ...AUTHORIZED, issuerKey: "id:example-p-2" }));
  render(<StartRun mode="live" navigate={vi.fn()} draftId={ID} />);
  const issuer = await screen.findByLabelText("Issuer name");
  const issuerId = screen.getByLabelText("Issuer ID");
  expect(issuerId).toHaveValue("example-p-2");
  expect(screen.queryByText(ISSUER_ID_NOTICE)).toBeNull();
  fireEvent.change(issuer, { target: { value: "Example Px" } });
  expect(issuerId).toHaveValue("example-px");
  fireEvent.change(issuer, { target: { value: "Example P" } });
  expect(issuerId).toHaveValue("example-p-2");
});

it("keeps private case kind and the locked issuer ID when carrying public inputs", async () => {
  const confirm = vi.fn(() => true);
  vi.stubGlobal("confirm", confirm);
  service(
    () => Response.json({ ...AUTHORIZED, issuerKey: "id:example-p-2", label: "private" }),
    TEMPLATE,
    undefined,
    { ...EARLIER, issuer_id: "example-p-2", issuer_name: "Example P" },
  );
  render(<StartRun mode="live" navigate={vi.fn()} draftId={ID} />);
  fireEvent.click(await screen.findByRole("button", { name: "Use inputs from latest run" }));
  await screen.findByText(/Using an earlier run as a starting point/);
  expect(confirm).toHaveBeenCalledOnce();
  const issuerId = screen.getByLabelText("Issuer ID");
  expect(issuerId).toHaveAttribute("readonly");
  fireEvent.change(screen.getByLabelText("Issuer name"), { target: { value: "Example Px" } });
  expect(issuerId).toHaveValue("example-p-2");
  await documentsToPurpose();
  expect(screen.getByRole("button", { name: "Private", pressed: true })).toBeVisible();
});

it("loads the earlier run first and skips draft lookup when from is present", async () => {
  const fetchMock = service();
  window.history.replaceState(null, "", "/start?from=wrong");
  render(<StartRun mode="live" navigate={vi.fn()} from="earlier" draftId={ID} />);
  expect(await screen.findByLabelText("Issuer name")).toHaveValue("Earlier issuer");
  expect(fetchMock.mock.calls.map(([path]) => path)).not.toContain(LOOKUP);
});

it("reads a trimmed prior run from the URL before looking up the draft", async () => {
  const fetchMock = service();
  window.history.replaceState(null, "", `/start?from=%20earlier%20&from=other&draft=${ID}`);
  render(<StartRun mode="live" navigate={vi.fn()} />);
  expect(await screen.findByLabelText("Issuer name")).toHaveValue("Earlier issuer");
  expect(fetchMock.mock.calls.map(([path]) => path)).not.toContain(LOOKUP);
});

it.each([undefined, "", "   "] as const)("ignores a blank prior run from %s", async (from) => {
  window.history.replaceState(null, "", `/start?from=&draft=${ID}`);
  service();
  render(<StartRun mode="live" navigate={vi.fn()} from={from} />);
  expect(await screen.findByLabelText("Issuer name")).toHaveValue("Example P");
  expect(screen.queryByText(/No earlier run was found/)).toBeNull();
});

it("returns to a name-based issuer ID when the analyst changes the drafted issuer", async () => {
  service();
  render(<StartRun mode="live" navigate={vi.fn()} draftId={ID} />);
  const issuer = await screen.findByLabelText("Issuer name");
  fireEvent.change(issuer, { target: { value: "Another issuer" } });
  expect(screen.getByLabelText("Issuer ID")).toHaveValue("another-issuer");
});

it.each([
  ["a missing draft", () => Response.json({}, { status: 404 })],
  ["a refused draft", () => Response.json({}, { status: 403 })],
  ["an inactive purpose", () => Response.json({ ...AUTHORIZED, purpose: "short_snapshot" })],
  [
    "a failed connection",
    () => {
      throw new TypeError("Failed to fetch");
    },
  ],
] as const)("opens the normal form for %s", async (_case, response) => {
  service(response);
  render(<StartRun mode="live" navigate={vi.fn()} draftId={ID} initialIssuer="Wrong" />);
  expect(await screen.findByText(/Could not load the drafted run/)).toBeVisible();
  const issuer = screen.getByLabelText("Issuer name");
  expect(issuer).toHaveValue("");
  fireEvent.change(issuer, { target: { value: "Another issuer" } });
  expect(issuer).toHaveValue("Another issuer");
});
