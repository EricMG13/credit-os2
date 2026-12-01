import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { PublishedTraceProvider } from "../PublishedTrace";
import { leadProps } from "./lead.fixture";

export function marketPage(handoff: OutputEntry) {
  const entry = { ...handoff, output: { ...handoff.output, sha256: "a".repeat(64) } };
  const { snapshot, run, view } = leadProps(entry);
  const workspace = { ...snapshot, chips: {} };
  return (
    <PublishedTraceProvider
      snapshot={workspace}
      folder={run.folder}
      entries={[entry]}
      route="modules/CP-3D"
    >
      <Modules
        module="CP-3D"
        view={{
          ...view,
          modules: [
            { id: "CP-3D", name: "Market-implied risk", state: "Delivered", outputs: [entry] },
          ],
        }}
        run={run}
        snapshot={workspace}
      />
    </PublishedTraceProvider>
  );
}
