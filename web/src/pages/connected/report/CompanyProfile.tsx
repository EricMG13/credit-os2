import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import { blocked, evidencePath, type OutputEntry } from "../publishedReport";
import { citesFileOrPage, proseWithoutMachinery } from "./moduleRecordsModel";
import { DESCRIPTION, filled, profileCell, registerRow } from "./IdentityBand";
import { PublishedSource } from "./PublishedTrace";

/*
 * What Business & governance says the issuer is. These are the rules the report header used for
 * its business description before the redesign moved it here: the company_description register
 * over the Company profile's Business row; two candidate rows are a gap, never a guess; text
 * through readerText (in proseWithoutMachinery); a description that cites a file or register id is not printed, only its
 * place in Evidence; a register code it cites goes with the words that cite it, or, where that
 * leaves no clean sentence, the description is not printed either.
 */

const NO_DESCRIPTION = "Business description not in this run";
const IN_EVIDENCE = "Business description in Evidence";
const ON_SELECTED = "The business description is shown for the selected output.";

/** First hit wins: the register, then the Company profile `Business` row. */
function describeCompany(entry: OutputEntry) {
  const register = registerRow(entry);
  const registered =
    register && filled(register.row.cells[register.table.headers.indexOf(DESCRIPTION)]);
  if (register && registered) return { text: registered, line: register.row.line };
  const business = profileCell(entry, "Business");
  return business?.text ? { text: business.text, line: business.line } : undefined;
}

/** Sector: the register's Sector cell, then the profile's `Sector and segments`. */
function sectorOf(entry: OutputEntry, pathway?: string | null) {
  const register = registerRow(entry);
  const registered =
    register && filled(register.row.cells[register.table.headers.indexOf("Sector")]);
  const sector =
    register && registered
      ? { text: registered, line: register.row.line }
      : profileCell(entry, "Sector and segments");
  const text =
    sector?.text && !citesFileOrPage(sector.text) && proseWithoutMachinery(sector.text, pathway);
  return text ? { text, line: sector.line } : undefined;
}

/** The header and Audit use the same selected profile fields and their authored lines. */
export function companyProfileContent(entry: OutputEntry, pathway?: string | null) {
  if (blocked(entry)) return { kind: "blocked" } as const;
  if (!entry.selected) return { kind: "alternate" } as const;
  return {
    kind: "available",
    described: describeCompany(entry),
    sector: sectorOf(entry, pathway),
  } as const;
}

/** The issuer's sector and business description, as Business & governance states them. */
export function CompanyProfile({
  entry,
  folder,
  pathway,
}: {
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const profile = companyProfileContent(entry, pathway);
  if (profile.kind === "blocked") return null;
  if (profile.kind === "alternate")
    return <p className="pt-1 text-small text-text-tertiary">{ON_SELECTED}</p>;
  const { described, sector } = profile;
  const shown =
    described && !citesFileOrPage(described.text) && proseWithoutMachinery(described.text, pathway);
  const referenced = described !== undefined && !shown;
  return (
    <div className="flex min-w-0 flex-col gap-1 pt-1">
      {sector && <p className="text-caption text-text-tertiary">{sector.text}</p>}
      {described ? (
        <p className={`${TRACE_HOST} flex items-start gap-2 text-small text-text-primary`}>
          <span className={referenced ? "min-w-0 text-text-tertiary" : "min-w-0"}>
            {shown || IN_EVIDENCE}
          </span>
          <PublishedSource href={evidencePath(folder, entry, described.line)} name={DESCRIPTION}>
            {DESCRIPTION}
          </PublishedSource>
        </p>
      ) : (
        <p className="text-small text-text-tertiary">{NO_DESCRIPTION}</p>
      )}
    </div>
  );
}
