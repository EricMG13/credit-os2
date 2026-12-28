import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CleanShell } from "@/clean-sheet/CleanShell";
import type { ReactNode } from "react";
import { format2With, serve } from "../signal/live/test-helpers";
import { SignalLive } from "../signal/live/SignalLive";
import { Coverage } from "./Coverage";
import { folder, publication, text } from "./export/purposeReport.fixture";
import { resetIqCapabilityForTests } from "./iq/api";
import { ReportReader } from "./ReportLibrary";
import {
  createSurfaceSelection,
  resolveReturnTarget,
  selectionReturnDestination,
} from "./selectionReturn";
import { envelope, workbenchMeta } from "./workbench/invariantFixture";

const flags = { workspacePreview: true, selectionWritesEnabled: true };
const api = "/connected/iq/selections/";
const flagsPath = "/connected/iq/workspace-flags";
const ref = "a".repeat(43);
const opaqueUrl = "/iq?selectionRef=" + ref;
const order = ["D", "A", "F", "B", "E", "C"];
const selectedRows = ["D", "F", "C"];
const saved = {
  id: "screen-1",
  revisionToken: "revision-1",
  selectionCreateOperationId: "screen-operation",
  name: "Desk order",
  scope: { kind: "all" },
  recommendationReference: { kind: "none" },
  period: { mode: "latest" },
  sort: [{ field: "issuer.name", dir: "desc" }],
  filter: { op: "and", children: [] },
};
const coverageReturn = {
  originatingRoute: "/coverage",
  screenId: saved.id,
  rowOrder: order,
  selectedRows,
  focusTarget: { role: "row", rowId: "F" },
  scrollPosition: { anchorRowKey: "D", anchorOffsetPx: 0 },
};
const address = () => location.pathname + location.search + location.hash;
const open = window.history.replaceState.bind(window.history, null, "");
const arrival = (route: string, hash = "") => route + "?returnSelectionRef=" + ref + hash;
const reply = (returnView: object) =>
  Response.json({ returnView, viewLabel: "Desk", viewChanged: false });
const selection = { selectionRef: ref };
const chooser = (issuerId: string) => ({
  chooserRef: "chooser-ref",
  operationId: "chooser-operation",
  entries: [{ issuerId }],
});
const mount = (child: ReactNode) =>
  render(
    <CleanShell current="library" iq>
      {child}
    </CleanShell>,
  );

function serveJson(routes: Record<string, () => Response> = {}) {
  const fetcher = vi.fn((url: string) => Promise.resolve(routes[url]?.() ?? defaultReply(url)));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

function defaultReply(url: string) {
  if (url === flagsPath) return Response.json(flags);
  if (url === api + "create") return Response.json(selection);
  return Response.json({}, { status: 404 });
}

async function expectHandoff(source: ReturnType<Parameters<typeof createSurfaceSelection>[1]>) {
  const navigate = vi.fn();
  expect(await createSurfaceSelection(flags, () => source, navigate)).toBe(true);
  expect(navigate).toHaveBeenCalledExactlyOnceWith(opaqueUrl);
}

afterEach(() => {
  cleanup();
  resetIqCapabilityForTests();
  vi.unstubAllGlobals();
  open("/");
});

function coverageService(hostFlags = flags, status = 200) {
  const rows = [...order].sort().map((key) => ({ key, name: "Issuer " + key }));
  return serveJson({
    "/connected/coverage/meta": () => envelope({ ...workbenchMeta, totalCount: rows.length }),
    "/connected/coverage/query": () =>
      envelope({
        rows,
        totalCount: rows.length,
        excludedCounts: { unverified: 0, preview: 0, missing: 0 },
        cohortStats: { count: 6, median: "4.35", q3: "4.5" },
      }),
    "/connected/screens?schema=2": () => Response.json({ screens: [saved] }),
    [flagsPath]: () => Response.json(hostFlags),
    [api + "return"]: () =>
      status === 200 ? reply(coverageReturn) : Response.json({ error: "not_found" }, { status }),
  });
}

it("C1/C7. Creates an opaque Coverage handoff with peer IDs and no cohort figures or model turn", async () => {
  const fetcher = serveJson();
  const request = {
    sourceRef: saved.id,
    operationId: saved.selectionCreateOperationId,
    expectedSourceRevision: saved.revisionToken,
    subjectIssuerId: "D",
    memberChoices: order.map((issuerId) => ({ issuerId, instrumentIds: [] })),
    returnContext: { originatingRoute: "/coverage" },
  };
  await expectHandoff({ kind: "coverage", request });
  expect(fetcher).toHaveBeenCalledExactlyOnceWith(
    api + "create",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify(request),
    }),
  );
  expect(JSON.stringify(fetcher.mock.calls)).not.toMatch(/4\.35|4\.5|Issuer |prompt|cohort/u);
});

it.each([200, 404, 409])(
  "C2/C5. Coverage restores only an authorized return (%i)",
  async (status) => {
    coverageService(flags, status);
    open(arrival("/coverage"));
    mount(<Coverage />);
    const table = within(await screen.findByRole("table", { name: "Monitor Summary Table" }));
    const rows = table.getAllByRole("row").filter((row) => row.hasAttribute("data-return-row"));
    expect(rows.map((row) => row.dataset.returnRow)).toEqual(
      status === 200 ? order : [...order].sort(),
    );
    expect(
      table
        .queryAllByRole("checkbox", { checked: true })
        .map((box) => box.closest("tr")?.dataset.returnRow),
    ).toEqual(status === 200 ? selectedRows : []);
    expect(document.activeElement).toBe(status === 200 ? rows[2] : document.body);
    expect(address()).toBe(status === 200 ? "/coverage" : arrival("/coverage"));
    if (status === 200) {
      expect(table.getByText("4.35x")).toBeVisible();
      expect(await screen.findByRole("button", { name: "Ask in IQ" })).toBeEnabled();
    }
  },
);

it.each([
  { ...flags, selectionWritesEnabled: false },
  { ...flags, workspacePreview: false },
])(
  "C6/C8. Host flag rollback leaves the legacy Coverage link and sends no selection writes",
  async (hostFlags) => {
    const fetcher = coverageService(hostFlags);
    open("/coverage?view=screen-1");
    mount(<Coverage />);
    expect(await screen.findByRole("link", { name: "Ask in Research Notes" })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/iq\?prompt=/u),
    );
    const source = vi.fn(() => undefined);
    expect(await createSurfaceSelection(hostFlags, source)).toBe(false);
    expect(source).not.toHaveBeenCalled();
    expect(fetcher.mock.calls.some(([url]) => url.startsWith(api))).toBe(false);
  },
);

it("C5. Rejects a forged return path", async () => {
  serveJson({ [api + "return"]: () => reply({ originatingRoute: "/report/%2e%2e#overview" }) });
  expect(await resolveReturnTarget(ref)).toBeNull();
});

it("C3. Signal's opaque handoff returns to the issuer room and its Ask action", async () => {
  const hash = "#/signal/live/issuer/1";
  const originatingRoute = "/signal" + hash;
  const returnView = { originatingRoute, focusTarget: { role: "action", rowId: "1" } };
  const service = serve(format2With());
  let releaseLinks!: () => void;
  const links = new Promise<Response>((resolve) => {
    releaseLinks = () => {
      resolve(Response.json({ linked: [{ name: "Tessaly Telecom", libraryKey: "id:tessaly" }] }));
    };
  });
  service.replies.set("GET /connected/signal-linked", () => links);
  service.replies.set("GET " + flagsPath, () => Response.json(flags));
  service.replies.set("POST " + api + "chooser", () => Response.json(chooser("tessaly")));
  service.replies.set("POST " + api + "create", () => Response.json(selection));
  service.replies.set("POST " + api + "return", () => reply(returnView));
  await expectHandoff({ kind: "chooser", issuerId: "id:tessaly", returnContext: returnView });
  expect(service.calls).toEqual(["POST " + api + "chooser", "POST " + api + "create"]);
  expect(await selectionReturnDestination(ref)).toBe(arrival("/signal", hash));
  open(arrival("/signal"));
  mount(<SignalLive />);
  expect(await screen.findByRole("heading", { level: 1, name: "Tessaly Telecom" })).toBeVisible();
  expect(location.search).toContain(ref);
  releaseLinks();
  await waitFor(() => expect(screen.getByRole("button", { name: "Ask in IQ" })).toHaveFocus());
  expect(address()).toBe(originatingRoute);
});

it.each([
  ["#overview", "overview"],
  ["#modules/cp-3", "CP-3"],
])("C4. Restores the actual report section %s and its Ask action", async (hash, rowId) => {
  const { snapshot, run, add } = publication("credit_snapshot");
  run.issuerKey = "id:example";
  add("CP-3", [text("Findings", "Independent module text")]);
  const origin = "/report/" + folder;
  const returnView = { originatingRoute: origin + hash, focusTarget: { role: "action", rowId } };
  const author = { name: "Analyst" };
  const leader = { author, committedAt: "2026-12-02", runAvailable: true, runAsOf: null };
  const leading = { leader, comparison: null, followers: [], withdrawn: [] };
  const capabilities = { iq_access: true };
  const account = { id: 3, display_name: "Analyst", profile_type: "analyst", capabilities };
  const inputs = { leading, canNote: true, notes: [], reviewed: [], withdrawn: [] };
  serveJson({
    [api + "chooser"]: () => Response.json(chooser("example")),
    [api + "return"]: () => reply(returnView),
    ["/connected/snapshot?run=" + folder]: () => Response.json(snapshot),
    "/connected/context": () => Response.json({ iq_inputs: true }),
    ["/connected/iq/inputs?run=" + folder]: () => Response.json(inputs),
    "/auth/me": () => Response.json({ account }),
  });
  await expectHandoff({ kind: "chooser", issuerId: "id:example", returnContext: returnView });
  open(await selectionReturnDestination(ref));
  mount(<ReportReader id={folder} mode="synthetic" />);
  const action = await screen.findByRole("button", { name: "Ask in IQ" });
  await waitFor(() => expect(action).toHaveFocus());
  expect(action.closest("[data-return-row]")).toHaveAttribute("data-return-row", rowId);
  expect(address()).toBe(origin + hash);
});
