import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { leadProps } from "./lead.fixture";

export function legalPage(entry: OutputEntry, others: OutputEntry[] = []) {
  const { snapshot, run, view } = leadProps(entry, others);
  return (
    <Modules
      view={{
        ...view,
        modules: [{ id: "CP-4", name: "Legal & covenants", state: "Delivered", outputs: [entry] }],
      }}
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
    />
  );
}
