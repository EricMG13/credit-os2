import { CoverageWorkbench } from "./workbench/CoverageWorkbench";

export function Coverage({ readOnly = false }: { readOnly?: boolean }) {
  const issuer = new URLSearchParams(window.location.search).get("issuer");
  return <CoverageWorkbench readOnly={readOnly} initialIssuerKey={issuer} />;
}
