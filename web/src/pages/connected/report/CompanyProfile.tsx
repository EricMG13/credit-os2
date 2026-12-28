import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import {
  blocked,
  evidencePath,
  methodNote,
  readParagraph,
  type OutputEntry,
  type Row,
  type Section,
  type Table,
} from "../publishedReport";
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

const GAP_VALUE =
  /^(?:[-–—]+(?=\s|$)|(?:n\/?a|not (?:stated|supplied|available|disclosed|applicable)|\[?insufficient information\]?)(?![\w]))/i;

const cleanFactValue = (text: string | undefined) => {
  const value = filled(text);
  return value && !GAP_VALUE.test(value.trim()) ? value : undefined;
};

const normKey = (text: string | undefined) =>
  (text ?? "")
    .replace(/^C\d+\s+/, "")
    .trim()
    .toLowerCase();

function companyDescriptionTables(entry: OutputEntry): Table[] {
  return entry.sections
    .filter(
      (section) =>
        section.heading.toLowerCase().includes("company_description") ||
        /^(?:T\d+[A-Z]?\.\d+\s+)?Company description$/i.test(section.heading.trim()) ||
        section.blocks.some(
          (block) =>
            block.type === "table" && block.tableId?.toLowerCase() === "company_description",
        ),
    )
    .flatMap(({ blocks }) => blocks)
    .filter((block): block is Table => block.type === "table");
}

function registerEntry(entry: OutputEntry): { table: Table; row: Row } | undefined {
  const legacy = registerRow(entry);
  if (legacy) return legacy;
  const tables = companyDescriptionTables(entry).filter((table) =>
    table.headers.some((header) => header.trim().toLowerCase() === DESCRIPTION.toLowerCase()),
  );
  const [only] = tables;
  const [row] = only?.rows ?? [];
  if (tables.length !== 1 || only?.rows.length !== 1 || !row) return undefined;
  return { table: only, row };
}

function registerColumn(entry: OutputEntry, columnName: string) {
  const found = registerEntry(entry);
  if (!found) return undefined;
  const at = found.table.headers.findIndex(
    (header) => header.trim().toLowerCase() === columnName.toLowerCase(),
  );
  const text = at >= 0 ? filled(found.row.cells[at]) : undefined;
  return text ? { text, line: found.row.line } : undefined;
}

function keyValueMatch(tables: readonly Table[], keys: readonly string[]) {
  const wanted = new Set(keys.map((key) => key.toLowerCase()));
  const rows = tables.flatMap((table) =>
    table.rows.filter((row) => wanted.has(normKey(row.cells[0]))),
  );
  if (rows.length > 1) return "ambiguous" as const;
  const [only] = rows;
  if (!only) return undefined;
  const raw =
    only.cells.length >= 3 && /^(?:documentary fact|analyst|management)/i.test(only.cells[1] ?? "")
      ? only.cells[2]
      : only.cells[1];
  const text = filled(raw);
  return text ? { text, line: only.line } : undefined;
}

function tablesNamed(entry: OutputEntry, headings: readonly string[], tableIds: readonly string[]) {
  const targetHeadings = new Set(headings.map((h) => h.toLowerCase()));
  const targetIds = new Set(tableIds.map((id) => id.toLowerCase()));
  return entry.sections
    .filter(
      (section) =>
        targetHeadings.has(section.heading.trim().toLowerCase()) ||
        section.blocks.some(
          (block) => block.type === "table" && targetIds.has(block.tableId?.toLowerCase() ?? ""),
        ),
    )
    .flatMap(({ blocks }) => blocks)
    .filter((block): block is Table => block.type === "table");
}

function snapshotField(entry: OutputEntry, fieldId: string) {
  const tables = tablesNamed(
    entry,
    ["cp1a.cp_model_snapshot_fields", "CP-MODEL snapshot fields"],
    ["cp1a.cp_model_snapshot_fields"],
  );
  for (const table of tables) {
    const idAt = table.headers.findIndex((h) => h.trim().toLowerCase() === "field_id");
    const valAt = table.headers.findIndex((h) => h.trim().toLowerCase() === "value");
    if (idAt < 0 || valAt < 0) continue;
    const match = table.rows.find((row) => normKey(row.cells[idAt]) === fieldId.toLowerCase());
    if (!match) continue;
    const text = cleanFactValue(match.cells[valAt]);
    if (text) return { text, line: match.line };
  }
  return undefined;
}

function proseDescription(entry: OutputEntry) {
  const section: Section | undefined = entry.sections.find((sec) =>
    /^(?:\d+[.)]\s*)?(?:Business description|Company description|Company overview)$/i.test(
      sec.heading.trim(),
    ),
  );
  if (!section) return undefined;
  for (const block of section.blocks) {
    if (block.type !== "text" || methodNote(block.text)) continue;
    const body = readParagraph(block.text).body.replaceAll("**", "").replaceAll("`", "");
    const text = cleanFactValue(body);
    if (text) return { text, line: block.line };
  }
  return undefined;
}

function readProfileSources(entry: OutputEntry) {
  return {
    descriptionTables: companyDescriptionTables(entry),
    profileTables: tablesNamed(entry, ["Company profile"], ["company_profile"]),
    modelTables: tablesNamed(
      entry,
      [
        "Company, business and revenue model",
        "Company and operating model",
        "Business and transaction snapshot",
      ],
      ["company_operating_model"],
    ),
  };
}

type ProfileSources = ReturnType<typeof readProfileSources>;

/** First hit wins: the register, Company profile, snapshot fields, model table, or Business description prose. */
function describeCompany(entry: OutputEntry, sources: ProfileSources) {
  const reg = registerColumn(entry, DESCRIPTION);
  if (reg) return reg;

  const regKv = keyValueMatch(sources.descriptionTables, [
    "Business description",
    "Company description",
    "Business",
    "Overview",
  ]);
  if (regKv === "ambiguous") return undefined;
  if (regKv) return regKv;

  const legacyProfile = profileCell(entry, "Business");
  const profileHit = keyValueMatch(sources.profileTables, [
    "Business",
    "Business description",
    "Company description",
    "Core business",
    "Core activities",
    "Description",
  ]);
  if (profileHit === "ambiguous") return undefined;
  if (legacyProfile?.text) return { text: legacyProfile.text, line: legacyProfile.line };
  if (profileHit) return profileHit;

  const snapshot = snapshotField(entry, "business_description");
  if (snapshot) return snapshot;

  const modelHit = keyValueMatch(sources.modelTables, [
    "Company description",
    "Business description",
    "Business",
    "Company overview",
  ]);
  if (modelHit && modelHit !== "ambiguous") return modelHit;

  return proseDescription(entry);
}

function cleanText(text: string | undefined, pathway?: string | null) {
  const kept = text && !citesFileOrPage(text) ? proseWithoutMachinery(text, pathway) : "";
  return kept && !GAP_VALUE.test(kept.trim()) ? kept : undefined;
}

/** Sector: the register's Sector cell, then profile/snapshot/model tables. */
function sectorOf(entry: OutputEntry, sources: ProfileSources, pathway?: string | null) {
  const reg = registerColumn(entry, "Sector");
  const prof =
    profileCell(entry, "Sector and segments") ??
    (() => {
      const hit = keyValueMatch(sources.profileTables, [
        "Sector and segments",
        "Sector",
        "Industry",
      ]);
      return hit === "ambiguous" ? undefined : hit;
    })();
  const snap = snapshotField(entry, "sector");
  const mod = keyValueMatch(sources.modelTables, ["Sector", "Industry"]);
  const candidate = reg ?? prof ?? snap ?? (mod === "ambiguous" ? undefined : mod);
  const text = cleanText(candidate?.text, pathway);
  return text && candidate ? { text, line: candidate.line } : undefined;
}

function overviewFactsOf(
  entry: OutputEntry,
  sources: ProfileSources,
  pathway: string | null | undefined,
  sectorText: string | undefined,
) {
  const pick = (keys: readonly string[], registerCol?: string) => {
    const candidates = [
      registerCol ? registerColumn(entry, registerCol) : undefined,
      keyValueMatch(sources.profileTables, keys),
      keyValueMatch(sources.modelTables, keys),
    ];
    for (const candidate of candidates) {
      if (!candidate || candidate === "ambiguous") continue;
      const text = cleanText(candidate.text, pathway);
      if (text) return { text, line: candidate.line };
    }
    return undefined;
  };
  const items: { label: string; value: string }[] = [];
  const hq = pick(["Headquarters", "Country", "Country and legal domicile", "Domicile"], "Country");
  if (hq) items.push({ label: "Headquarters", value: hq.text });
  const markets = pick(["End markets", "End markets / concentration"]);
  if (markets && markets.text !== sectorText)
    items.push({ label: "End markets", value: markets.text });
  const employees = pick(["Employees", "Headcount"]);
  if (employees) items.push({ label: "Employees", value: employees.text });
  return items;
}

/** The header and Audit use the same selected profile fields and their authored lines. */
export function companyProfileContent(entry: OutputEntry, pathway?: string | null) {
  if (blocked(entry)) return { kind: "blocked" } as const;
  if (!entry.selected) return { kind: "alternate" } as const;
  const sources = readProfileSources(entry);
  const sector = sectorOf(entry, sources, pathway);
  return {
    kind: "available",
    described: describeCompany(entry, sources),
    sector,
    facts: overviewFactsOf(entry, sources, pathway, sector?.text),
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
  const { described, sector, facts } = profile;
  const shown =
    described && !citesFileOrPage(described.text) && proseWithoutMachinery(described.text, pathway);
  const referenced = described !== undefined && !shown;
  return (
    <div className="flex min-w-0 flex-col gap-1 pt-1">
      {sector && <p className="text-caption text-text-tertiary">{sector.text}</p>}
      {described ? (
        <p
          data-trace-item
          className={`${TRACE_HOST} flex items-start gap-2 text-small text-text-primary`}
        >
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
      {facts.length > 0 && (
        <dl className="flex flex-wrap gap-x-4 gap-y-1 pt-0.5 text-caption text-text-tertiary">
          {facts.map((fact) => (
            <div key={fact.label} className="flex items-baseline gap-1">
              <dt className="font-medium text-text-secondary">{fact.label}:</dt>
              <dd>{fact.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
