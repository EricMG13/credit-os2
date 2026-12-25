import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ConnectedRun as Run } from "./api";
import type { PublishedRun } from "./publishedReport";
import { ReportRecord } from "./report/Record";
import { RunProgress } from "./RunProgress";
import { copilotStatus, packageStatus, RuntimeDiagnostics, summary } from "./RuntimeDiagnostics";

it("describes a failed Copilot check", () => {
  expect(copilotStatus("unavailable", "ready")).toBe("Could not be verified");
  expect(copilotStatus("ready", "ready")).toBe("Ready");
  expect(copilotStatus("ready", "unavailable")).toBe("Not available");
  const report = {
    interpreter: "ready",
    offline: "ready",
    cli: "unavailable",
    sdk_import: "ready",
    ocr: { state: "unchecked", component: null },
    packages: [],
  };
  expect(summary(report)).toBe(
    "Offline review can run, and the maintainer can check the Copilot installation and sign-in. " +
      "Live runs are not checked.",
  );
});

it("advises Python repair only when the interpreter does not match the release", () => {
  const report = {
    offline: "unavailable",
    cli: "not_checked",
    sdk_import: "unknown",
    ocr: { state: "ready", component: null },
    packages: [],
  };
  expect(summary({ ...report, interpreter: "unavailable" })).toBe(
    "Ask the installation maintainer to repair Python before running offline review. " +
      "Live runs are not checked.",
  );
  for (const interpreter of ["ready", "unknown"]) {
    expect(summary({ ...report, interpreter })).toBe(
      "Ask the installation maintainer to restore the verified runtime before running offline review. " +
        "Live runs are not checked.",
    );
  }
});

it("shows the recorded package load state alongside its issue", () => {
  render(<>{packageStatus({ load_state: "installed_only", issue: "wrong_wheel" })}</>);
  expect(screen.getByText("Installed, not loaded · Incompatible package build")).toBeVisible();
});

const record: Run = {
  id: "case",
  issuer_name: "Issuer",
  as_of: "2026-11-17",
  pathway: "credit_snapshot",
  status: "running",
  reason: "",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["Report", "waiting"],
  ],
  observed_at: "2026-11-17T12:00:00Z",
  execution: "synthetic",
  cap: "25",
  spent: "0",
  events: [],
};
const publication = {
  folder: "case",
  issuer: "Issuer",
  title: "Issuer credit view",
  period: "2026",
  asOf: "2026-11-17",
  pathway: "credit_snapshot",
  modules: {},
  record: { steps: [] },
  evidence: {
    sources: [],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    downloads: [],
    zip: null,
    record: { hashes: [], instructions: [], calls: [], cap: "25" },
  },
} as PublishedRun;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function respond(value: unknown) {
  const fetch = vi.fn((input: string) => {
    if (!input.startsWith("/connected/")) throw new Error("unexpected test request");
    return Promise.resolve(new Response(JSON.stringify(value)));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

it("shows startup package observations and combines maintenance actions", async () => {
  respond({
    available: true,
    release: null,
    python: "3.13.17",
    architecture: "64-bit",
    interpreter: "ready",
    offline: "ready",
    cli: "unavailable",
    sdk_import: "unavailable",
    ocr: { state: "missing", component: "tesseract" },
    rollback: "ready",
    packages: [
      {
        name: "annotated-types",
        required: true,
        declared: "0.7.0",
        installed: "0.7.0",
        loaded: null,
        load_state: "installed_only",
        issue: null,
      },
      {
        name: "pypdfium2",
        required: false,
        declared: "5.15.2",
        installed: "5.15.2",
        loaded: null,
        load_state: "installed_only",
        issue: "import_failed",
      },
    ],
  });
  render(<RuntimeDiagnostics />);
  expect(await screen.findByText("Previous release kept, checked at rollback")).toBeVisible();
  expect(screen.getByText("Tesseract is missing")).toBeVisible();
  expect(screen.getByText("Not available")).toBeVisible();
  const table = screen.getByRole("region", { name: "Packages at startup" });
  expect((await within(table).findAllByRole("row"))[1]).toHaveTextContent("pypdfium2 (optional)");
  expect(
    screen.getByText(
      "The table shows which packages were loaded when Credit OS started, packages with an issue " +
        "first. Installed, not loaded is normal for rows with no issue. " +
        "Those packages load when a task needs them.",
    ),
  ).toBeVisible();
  expect(
    screen.getByText(
      "Offline review can run despite an issue with pypdfium2, and the maintainer can restore " +
        "the verified runtime, check the Copilot installation and sign-in, and set up OCR for " +
        "scanned PDFs. Live runs are unavailable because the Copilot package did not load.",
    ),
  ).toBeVisible();
});

it("C1-028 labels an accepted blocked output while downstream modules are still running", async () => {
  const fetch = respond({
    ...record,
    module_outputs: [
      {
        module: "CP-0",
        assessment: "not-assessable",
        provenance: "new-response",
        response_sha256: "a".repeat(64),
      },
    ],
  });
  render(<RunProgress id="case" mode="synthetic" />);
  const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
  expect(within(pipeline).getByText("Not assessable")).toBeVisible();
  expect(screen.getByRole("progressbar", { name: "Modules finished" })).toHaveAttribute(
    "aria-valuetext",
    "1 of 2 modules",
  );
  expect(screen.getByText("1 of 2")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0]?.[0]).toBe("/connected/activity/case");
});

it("C1-028 says which completed output lacks assessment metadata instead of guessing", async () => {
  respond({
    ...record,
    module_outputs: [{ module: "CP-0", assessment: null, provenance: null, response_sha256: null }],
  });
  render(<RunProgress id="case" mode="synthetic" />);
  expect(
    await screen.findByText("No assessment status is recorded for Source readiness."),
  ).toBeVisible();
  expect(screen.getByRole("progressbar", { name: "Modules finished" })).toHaveAttribute(
    "aria-valuetext",
    "1 of 2 modules",
  );
  expect(screen.getByText("1 of 2")).toBeVisible();
});

it("C1-028 keeps current recorded assessment when older report metadata omits its optional field", async () => {
  vi.stubGlobal("fetch", (input: string) =>
    Promise.resolve(
      new Response(
        JSON.stringify(
          input.includes("/connected/report/")
            ? { id: "case", issuer: "Issuer", asOf: "2026-11-17", pathway: "credit_snapshot" }
            : {
                ...record,
                status: "finished",
                module_outputs: [
                  {
                    module: "CP-0",
                    assessment: "not-assessable",
                    provenance: "new-response",
                    response_sha256: "a".repeat(64),
                  },
                ],
              },
        ),
      ),
    ),
  );
  render(<RunProgress id="case" mode="synthetic" />);
  await screen.findByRole("link", { name: "Open report" });
  const pipeline = screen.getByRole("list", { name: "Modules in this run" });
  expect(within(pipeline).getByText("Not assessable")).toBeVisible();
});

it.each([
  ["listed", "This run is listed in the current library."],
  ["not-listed", "This run is not listed in the current library."],
  [null, "Library admission is not recorded in this run record."],
])("C5-033 draws the actual %s admission state", async (admission, text) => {
  respond({ ...record, library_admission: admission });
  render(<ReportRecord run={publication} entries={[]} mode="synthetic" />);
  expect(await screen.findByText(text)).toBeVisible();
});

it("C5-033 lists exact retained and new-response provenance without claiming paid execution", async () => {
  respond({
    ...record,
    module_outputs: [
      {
        module: "CP-0",
        assessment: "not-assessable",
        provenance: "retained-response",
        response_sha256: "a".repeat(64),
      },
      {
        module: "CP-1",
        assessment: "readable",
        provenance: "new-response",
        response_sha256: "b".repeat(64),
      },
    ],
  });
  render(<ReportRecord run={publication} entries={[]} mode="synthetic" />);
  const section = await screen.findByRole("region", { name: "Response provenance" });
  expect(within(section).getByText("Reused retained response")).toBeVisible();
  expect(within(section).getByText("Response recorded for this run")).toBeVisible();
  expect(within(section).getByText("a".repeat(64))).toBeVisible();
  expect(within(section).getByText("b".repeat(64))).toBeVisible();
  expect(section.textContent).not.toMatch(/paid|provider call|analytical success/i);
});

it.each([
  [null, "Original execution provenance is not recorded in this run record."],
  [[], "No current accepted module responses are recorded."],
  [
    [{ module: "CP-0", assessment: null, provenance: null, response_sha256: null }],
    "Response provenance unavailable",
  ],
])(
  "C5-033 keeps absent, recorded-empty and unavailable provenance distinct",
  async (outputs, text) => {
    respond({ ...record, module_outputs: outputs });
    render(<ReportRecord run={publication} entries={[]} mode="synthetic" />);
    expect(await screen.findByText(text)).toBeVisible();
  },
);
