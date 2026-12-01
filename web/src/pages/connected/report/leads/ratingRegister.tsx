import { MissingValue } from "@/components/gap/MissingValue";
import { periodLabel } from "@/utils/periodLabel";
import type { Table } from "../../publishedReport";
import { LeadFigure, statedGap, Trace } from "./parts";
import { CELL_IN_EVIDENCE, uniqueColumnOf, readerCell } from "./read";
import { sourceOf, writtenTable } from "./written";

export const REGISTER = "Rating register";

type Href = (line?: number) => string;
const PAST_WORD = /\b(?:superseded|withdrawn|replaced|historical)\b/i;
const CURRENT_START = /^(?:current|affirmed)\b/i;
const CLAUSE_BREAK = /[;,.()–—]|\s-\s/;
// The only clauses where a past word is about the outlook or watch. Each must match a whole clause,
// so "rating and outlook withdrawn" or "outlook withdrawn with the rating" matches none.
const PAST = "(?:superseded|withdrawn|replaced|historical)";
const QUALIFIERS = "(?:(?:the|prior|previous|earlier|stable|positive|negative|developing)\\s+)*";
const SUBJECT = `${QUALIFIERS}(?:rating\\s+)?(?:outlook|(?:credit\\s*)?watch)(?:\\s+(?:positive|negative|developing))?`;
const MONTH = "(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*";
const DATED = `(?:\\s+(?:on|in|as of|since))?(?:\\s+\\d{1,2})?(?:\\s+${MONTH})?(?:\\s+\\d[\\d/-]*)?`;
const OUTLOOK_PAST = [
  `${SUBJECT}(?:\\s+(?:was|is|has been))?\\s+${PAST}(?:${DATED}|\\s+by\\s+(?:an?\\s+)?${SUBJECT})`,
  `${PAST}\\s+${SUBJECT}`,
].map((pattern) => new RegExp(`^(?:(?:with|but)\\s+)?${pattern}$`, "i"));

/**
 * A past word anywhere makes the rating past, unless a Current or Affirmed status applies it to the
 * outlook or watch. Any other wording counts as past: the row stays under "Other rating records".
 * The store's `_PAST_RATING` is narrower: it reads only a status that starts with the word.
 */
function pastRating(status: string) {
  if (!PAST_WORD.test(status)) return false;
  if (!CURRENT_START.test(status)) return true;
  return status
    .replace(CURRENT_START, "")
    .split(CLAUSE_BREAK)
    .map((clause) => clause.trim())
    .some((clause) => PAST_WORD.test(clause) && !OUTLOOK_PAST.some((rule) => rule.test(clause)));
}
const INDIRECT = /\b(?:secondary|unverified|unresolved)\b/i;
const COMMON = ["Moody's", "S&P", "Fitch"];

function present(text: string) {
  return text && text !== CELL_IN_EVIDENCE && !/^[–—-]$/.test(text) && !statedGap(text) ? text : "";
}

function ratingRows(table: Table) {
  const headers = {
    agency: uniqueColumnOf(table, "agency"),
    scope: uniqueColumnOf(table, "issuer/instrument"),
    rating: uniqueColumnOf(table, "rating"),
    outlook: uniqueColumnOf(table, "outlook/watch"),
    date: uniqueColumnOf(table, "effective date"),
    status: uniqueColumnOf(table, "status"),
    notches: uniqueColumnOf(table, "notches to next trigger"),
  };
  return table.rows.map(({ cells, line }) => {
    const cell = (column: number) => readerCell(cells[column] ?? "");
    const agency = present(cell(headers.agency)) || "Agency not stated";
    const status = cell(headers.status);
    // The written cell without emphasis marks, before any reader screening.
    const written = (cells[headers.status] ?? "").replaceAll("*", "").replaceAll("`", "").trim();
    const date = present(cell(headers.date));
    const notches = (cells[headers.notches] ?? "").trim();
    const individual = agency !== "Agency not stated" && !agency.includes("/");
    return {
      line,
      agency,
      individual,
      status,
      dated: date ? periodLabel(date, { kind: "event" }) : "",
      scope: present(cell(headers.scope)),
      rating: present(cell(headers.rating)),
      outlook: present(cell(headers.outlook)),
      notches: /^\d+$/.test(notches) ? notches : undefined,
      hasNotches: headers.notches >= 0,
      other: !individual || pastRating(written) || INDIRECT.test(status),
    };
  });
}

type Rating = ReturnType<typeof ratingRows>[number];

function RatingLine({ row, href }: { row: Rating; href: Href }) {
  return (
    <li className="grid min-w-0 gap-1 border-t border-border-hairline py-3 first:border-t-0">
      <div className="flex min-w-0 items-start justify-between gap-2">
        <div className="min-w-0">
          {row.scope && <p className="text-small wrap-anywhere text-text-secondary">{row.scope}</p>}
          <p className="text-h4 font-medium tabular-nums">{row.rating || "–"}</p>
        </div>
        <Trace
          href={href(row.line)}
          name={row.scope ? `${row.agency} · ${row.scope}` : row.agency}
        />
      </div>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3 gap-y-0.5 text-small">
        <dt className="text-text-tertiary">Outlook</dt>
        <dd className="wrap-anywhere">{row.outlook || "–"}</dd>
        <dt className="text-text-tertiary">Effective date</dt>
        <dd className="tabular-nums">{row.dated || "–"}</dd>
      </dl>
      {present(row.status) && (
        <p className="text-small wrap-anywhere text-text-secondary">{row.status}</p>
      )}
      {row.hasNotches && (
        <p className="text-small text-text-secondary">
          <span className="font-medium tabular-nums">{row.notches ?? "–"}</span>{" "}
          {row.notches === "1" ? "notch" : "notches"} to next trigger
        </p>
      )}
    </li>
  );
}

export function RatingRegister({ table, href }: { table: Table; href: Href }) {
  const rows = ratingRows(table);
  const columns = new Map<string, { name: string; rows: Rating[] }>();
  for (const row of rows) {
    if (!row.individual || INDIRECT.test(row.status)) continue;
    const key = row.agency.toLowerCase();
    const group = columns.get(key) ?? { name: row.agency, rows: [] };
    if (!row.other) group.rows.push(row);
    columns.set(key, group);
  }
  const agencies =
    columns.size > 0 ? [...columns.values()] : COMMON.map((name) => ({ name, rows: [] }));
  const other = rows.filter((row) => row.other);
  return (
    <LeadFigure
      span={12}
      title={REGISTER}
      label={REGISTER}
      trace={<Trace href={href(table.line)} name={REGISTER} />}
      figure={
        <div className="grid min-w-0 gap-4">
          <div className="grid min-w-0 grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
            {agencies.map(({ name, rows: own }) => (
              <section
                key={name}
                aria-label={name}
                className="min-w-0 rounded-ds-sm border border-border-hairline p-3"
              >
                <h4 className="text-small font-medium text-text-primary">{name}</h4>
                {own.length ? (
                  <ul aria-label={`${name} ratings`}>
                    {own.map((row) => (
                      <RatingLine key={row.line} row={row} href={href} />
                    ))}
                  </ul>
                ) : (
                  <MissingValue
                    subject={`${name} rating`}
                    reason="No current verified rating is stated here."
                    evidenceHref={href(table.line)}
                  />
                )}
              </section>
            ))}
          </div>
          {other.length > 0 && (
            <details className="rounded-ds-sm border border-border-hairline p-3">
              <summary className="cursor-pointer text-small font-medium text-text-link">
                Other rating records
              </summary>
              <ul className="grid min-w-0 gap-2 pt-2">
                {other.map((row) => (
                  <li key={row.line} className="min-w-0 border-t border-border-hairline pt-2">
                    <h4 className="text-small font-medium">{row.agency}</h4>
                    <ul>
                      <RatingLine row={row} href={href} />
                    </ul>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      }
      table={writtenTable(sourceOf(table), href)}
    />
  );
}
