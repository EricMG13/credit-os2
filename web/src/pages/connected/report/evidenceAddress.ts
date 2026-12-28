/**
 * Whether an Evidence address (the part after `#evidence/`) opens Audit records on load. Kept
 * apart from Evidence.tsx so the report reader can ask before that chunk loads.
 */
export function opensAuditRecords(target: string) {
  const section = target.split("/")[0];
  return section === "record" || section === "checks";
}
