import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { leadProps } from "./lead.fixture";

export function readinessPage(entry: OutputEntry) {
  const { snapshot, run, view } = leadProps(entry);
  return (
    <Modules
      view={{
        ...view,
        modules: [{ id: "CP-0", name: "Source readiness", state: "Delivered", outputs: [entry] }],
      }}
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
    />
  );
}
