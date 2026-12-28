import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { leadProps } from "./lead.fixture";

export function refinancingPage(entry: OutputEntry, asOf: string | null = null) {
  const { snapshot, run, view } = leadProps(entry);
  return (
    <Modules
      view={{
        ...view,
        modules: [{ id: "CP-3C", name: "Refinancing & LME", state: "Delivered", outputs: [entry] }],
      }}
      run={{ ...run, asOf }}
      snapshot={{ ...snapshot, chips: {} }}
    />
  );
}
