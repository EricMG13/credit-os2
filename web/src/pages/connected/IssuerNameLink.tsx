import { textLinkClass } from "@/pages/run/TextLink";
import { reportPath } from "./publishedReport";

/**
 * An issuer name that opens the issuer's latest completed report (D362). With no completed
 * report, or a folder that is not a single path segment (`.`, `..`), it is plain text followed
 * by "No report yet".
 */
export function IssuerNameLink({
  name,
  folder,
}: {
  name: string;
  folder: string | null | undefined;
}) {
  const usable = folder && folder !== "." && folder !== "..";
  if (!usable) {
    return (
      <span className="inline-flex items-baseline gap-2">
        <span title={name} className="max-w-[14rem] truncate">
          {name}
        </span>
        <span className="text-text-tertiary">No report yet</span>
      </span>
    );
  }
  return (
    <a
      href={reportPath(folder)}
      title={name}
      className={`${textLinkClass()} max-w-[14rem] truncate`}
    >
      {name}
    </a>
  );
}
