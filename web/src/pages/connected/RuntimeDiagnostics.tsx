import { request } from "./api";
import { useResource } from "./useResource";

type Diagnostic = {
  available: boolean;
  release: string | null;
  python: string | null;
  architecture: string | null;
  platform: string | null;
  interpreter: string;
  offline: string;
  sdk_import: string;
  cli: string;
  rollback: string;
  unlisted_packages: number;
  ocr: { state: string; component: string | null };
  packages: {
    name: string;
    required: boolean;
    declared: string | null;
    installed: string | null;
    loaded: string | null;
    load_state: string;
    issue: string | null;
  }[];
};

const readDiagnostics = (signal: AbortSignal) =>
  request<Diagnostic>("/connected/admin/runtime-diagnostics", { signal });
const shown = (value: string | null) => value ?? "Unknown";
const issueText = (issue: string) =>
  issue === "native_file_outside_release"
    ? "native file outside the release"
    : issue.replaceAll("_", " ");

export function RuntimeDiagnostics() {
  const { value, error } = useResource(readDiagnostics);
  return (
    <section
      className="cs-standard-card grid gap-3 rounded-ds-lg border border-border-hairline bg-surface-card"
      aria-labelledby="runtime-diagnostics"
    >
      <h2 id="runtime-diagnostics" className="font-display text-h3 text-text-primary">
        Runtime diagnostics
      </h2>
      {error ? (
        <p role="alert">Diagnostics could not be loaded. Contact your administrator.</p>
      ) : !value ? (
        <p role="status">Loading diagnostics…</p>
      ) : !value.available ? (
        <p role="status">
          Diagnostics are unavailable. Contact your administrator to check the runtime.
        </p>
      ) : (
        <div className="grid gap-3 text-body text-text-secondary">
          <p role="status">
            Offline runtime: {value.offline}. OCR: {value.ocr.state.replaceAll("_", " ")}
            {value.ocr.component ? ` (${value.ocr.component.replaceAll("_", " ")})` : ""}.
          </p>
          <p>
            Release: {shown(value.release)} · Python: {shown(value.python)} ·{" "}
            {shown(value.architecture)} · {shown(value.platform)}
          </p>
          <p>
            Interpreter: {value.interpreter} · Copilot SDK import: {value.sdk_import} · CLI:{" "}
            {value.cli} · Rollback: {value.rollback}
          </p>
          <p>
            If a required component is unavailable, contact your administrator to repair the
            permitted runtime. Rollback requires a verified compatible prior release.
          </p>
          <h3 className="font-semibold text-text-primary">Packages</h3>
          {value.unlisted_packages > 0 && (
            <p>Some package details are unavailable. Contact your administrator.</p>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  <th scope="col">Package</th>
                  <th scope="col">Declared</th>
                  <th scope="col">Installed</th>
                  <th scope="col">Loaded</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {value.packages.map((item) => (
                  <tr key={item.name}>
                    <th scope="row">
                      {item.name}
                      {item.required ? "" : " (optional)"}
                    </th>
                    <td>{shown(item.declared)}</td>
                    <td>{shown(item.installed)}</td>
                    <td>{shown(item.loaded)}</td>
                    <td>
                      {item.load_state.replaceAll("_", " ")}
                      {item.issue ? ` · ${issueText(item.issue)}` : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
