import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { request } from "./api";
import { useResource } from "./useResource";

type Package = {
  name: string;
  required: boolean;
  declared: string | null;
  installed: string | null;
  loaded: string | null;
  load_state: string;
  issue: string | null;
};

type Diagnostic = {
  available: boolean;
  release: string | null;
  python: string | null;
  architecture: string | null;
  interpreter: string;
  offline: string;
  cli: string;
  sdk_import: string;
  rollback: string;
  ocr: { state: string; component: string | null };
  packages: Package[];
};

const card =
  "cs-standard-card grid min-w-0 gap-3 rounded-ds-lg border border-border-hairline bg-surface-card";
const read = (signal: AbortSignal) =>
  request<Diagnostic>("/connected/admin/runtime-diagnostics", { signal });

const issues: Record<string, string> = {
  ambiguous: "Multiple installations found",
  wrong_wheel: "Incompatible package build",
  import_failed: "Package could not load",
  missing: "Not installed",
  metadata_error: "Cannot read package information",
  native_file_outside_release: "Package file outside the managed installation",
  native_hash_mismatch: "Package file failed verification",
  import_identity_mismatch: "Loaded package differs from the verified installation",
};

const loadStates: Record<string, string> = {
  loaded: "Loaded",
  installed_only: "Installed, not loaded",
};

export function packageStatus(row: Pick<Package, "load_state" | "issue">) {
  const state = loadStates[row.load_state] ?? "Load state unknown";
  if (row.issue) {
    const issue = issues[row.issue] ?? row.issue.replaceAll("_", " ");
    const label = row.issue === "missing" ? issue : `${state} · ${issue}`;
    return <span className="text-warning-text">{label}</span>;
  }
  return state;
}
const columns: DataTableColumn<Package>[] = [
  {
    key: "name",
    header: "Package",
    cell: (row) => (row.required ? row.name : `${row.name} (optional)`),
  },
  { key: "required", header: "Required version", numeric: true, cell: (row) => row.declared },
  { key: "installed", header: "Installed", numeric: true, cell: (row) => row.installed },
  { key: "loaded", header: "Loaded", numeric: true, cell: (row) => row.loaded },
  { key: "status", header: "Status", cell: packageStatus },
];

const packageTable = { label: "Packages at startup", columns, rowId: (row: Package) => row.name };
const components: Record<string, string> = {
  pdftoppm: "Poppler",
  tesseract: "Tesseract",
  language_data: "English OCR data",
};
const ocrIssues: Record<string, string> = {
  unconfigured: "is not configured",
  missing: "is missing",
  denied: "could not be opened",
  timed_out: "did not respond in time",
  unchecked: "check is pending (refresh for the result)",
  probe_failed: "failed its check",
};

const interpreterStates: Record<string, string> = {
  ready: "matches the release",
  unavailable: "does not match the release",
};

export function copilotStatus(cli: string, sdkImport: string) {
  if (sdkImport === "unavailable") return "Not available";
  if (cli === "ready") return "Ready";
  return cli === "not_checked" ? "Not checked" : "Could not be verified";
}

export function summary(
  report: Pick<Diagnostic, "interpreter" | "offline" | "ocr" | "cli" | "sdk_import" | "packages">,
) {
  const first = report.packages.find((row) => row.issue);
  const live =
    report.sdk_import === "unavailable"
      ? "Live runs are unavailable because the Copilot package did not load."
      : "Live runs are not checked.";
  if (report.interpreter === "unavailable")
    return `Ask the installation maintainer to repair Python before running offline review. ${live}`;
  if (report.offline !== "ready") {
    const startingWith = first ? `, starting with ${first.name},` : "";
    return `Ask the installation maintainer to restore the verified runtime${startingWith} before running offline review. ${live}`;
  }
  const needsOcr = !["ready", "unchecked", "path"].includes(report.ocr.state);
  const actions = [
    Boolean(first) && "restore the verified runtime",
    report.cli === "unavailable" && "check the Copilot installation and sign-in",
    needsOcr && "set up OCR for scanned PDFs",
  ].filter((action) => action !== false);
  if (!actions.length) return `Offline review can run. ${live}`;
  const work = new Intl.ListFormat("en-US").format(actions);
  const issue = first ? ` despite an issue with ${first.name}` : "";
  return `Offline review can run${issue}, and the maintainer can ${work}. ${live}`;
}

export function RuntimeDiagnostics() {
  const { value: report, error } = useResource(read);
  if (!report?.available) {
    const status = report ? "Diagnostics are unavailable." : "Loading diagnostics…";
    return (
      <p role={error ? "alert" : "status"} className="text-small text-text-small-strong">
        {error ? "Diagnostics could not be loaded. Refresh the page to try again." : status}
      </p>
    );
  }
  const { cli, interpreter, ocr, rollback, sdk_import } = report;
  const component = components[ocr.component ?? ""] ?? "OCR";
  const ocrIssue = ocrIssues[ocr.state];
  const ocrLabel = ocrIssue ? `${component} ${ocrIssue}` : "Ready";
  const missingArchive = "The previous release's archive is missing";
  const noArchive = rollback === "archive_missing" ? missingArchive : "No previous release";
  const machine = [report.python, report.architecture].filter(Boolean).join(" ") || "Unknown";
  const packages = [...report.packages].sort((a, b) => Number(!a.issue) - Number(!b.issue));
  const facts = {
    Release: report.release?.slice(0, 12) ?? "Unknown",
    Python: `${machine}, ${interpreterStates[interpreter] ?? "match not known"}`,
    Copilot: copilotStatus(cli, sdk_import),
    OCR: ocr.state === "path" ? "Uses the tools on PATH, not checked" : ocrLabel,
    Rollback: rollback === "ready" ? "Previous release kept, checked at rollback" : noArchive,
  };
  return (
    <section aria-labelledby="runtime-diagnostics" className={card}>
      <h2 id="runtime-diagnostics" className="font-display text-h3 text-text-primary">
        Runtime diagnostics
      </h2>
      <p role="status" className="text-body text-text-primary">
        {summary(report)}
      </p>
      <dl className="grid grid-cols-2 gap-3 text-small sm:grid-cols-3 lg:grid-cols-5">
        {Object.entries(facts).map(([label, text]) => (
          <div key={label}>
            <dt className="text-text-small-strong">{label}</dt>
            <dd className="font-medium text-text-primary tabular-nums">{text}</dd>
          </div>
        ))}
      </dl>
      <p className="text-small text-text-small-strong">
        The table shows which packages were loaded when Credit OS started, packages with an issue
        first. Installed, not loaded is normal for rows with no issue. Those packages load when a
        task needs them.
      </p>
      <DataTable {...packageTable} rows={packages} rowHeight={32} />
    </section>
  );
}
