import { CoverageWorkbench } from "./workbench/CoverageWorkbench";

export function Coverage({ readOnly = false }: { readOnly?: boolean }) {
  const initialSearch = new URLSearchParams(window.location.search);
  return <CoverageWorkbench readOnly={readOnly} initialSearch={initialSearch} />;
}
