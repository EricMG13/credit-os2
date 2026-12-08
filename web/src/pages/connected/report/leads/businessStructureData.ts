import { decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import type { OutputEntry, Table } from "../../publishedReport";
import { columnOf, tableUnder } from "./kit/tables";
import { CELL_IN_EVIDENCE, leadingMillions, mapOf, readerCell, registerTable } from "./read";

const INSTRUMENT =
  /\b(?:term loans?|notes|bonds?|debentures?|credit facilit(?:y|ies)|revolver|debt facilit(?:y|ies)|bridge facilit(?:y|ies)|(?:new |secured |unsecured |senior |subordinated )debt)\b/i;
const RETIRED = /\b(?:redeem(?:ed|s)?|redemption|repaid|repayment|tender)\b/i;
const COMPLETED =
  /^(?:(?:historical\s*[—–-]\s*)?(?:completed|issued|outstanding|drawn|closed|active|entered into))\b/i;
const NONE = /^(?:not (?:stated|supplied|available)|none|[—–-])\b/i;
const TRANSACTION_MONEY =
  /\b(USD|US\$|[A-Z]{3})\s*([\d,.]+)\s*([Bb]illions?|[Bb][Nn]|[Mm]illions?|[Mm])\b/;

function debtTable(entry: OutputEntry) {
  return (
    tableUnder(entry, "Chart data: Debt instruments") ??
    tableUnder(entry, "Debt instruments") ??
    registerTable(entry, "debt_instruments", ["Instrument", "Issuer", "Amount", "Reporting unit"])
  );
}

function nameOf(name: string) {
  const label = readerCell(name.trim());
  return label && label !== CELL_IN_EVIDENCE && !NONE.test(label) && !/^[—–-]$/.test(label)
    ? label
    : null;
}

function typedDebt(table: Table) {
  const nameAt = columnOf(table, "Instrument");
  const issuerAt = columnOf(table, "Issuer");
  const amountAt = columnOf(table, "Amount");
  const unitAt = columnOf(table, "Reporting unit");
  if ([nameAt, issuerAt, amountAt, unitAt].some((at) => at < 0)) return null;
  return table.rows.flatMap(({ cells, line }) => {
    const name = nameOf(cells[nameAt] ?? "");
    const issuer = nameOf(cells[issuerAt] ?? "");
    const exact = (cells[amountAt] ?? "").trim();
    const unit = (cells[unitAt] ?? "").trim();
    const value = readDecimal(exact);
    const amount = moneyCode(unit) && value && value.n >= 0n ? displayNumber(exact, unit) : null;
    return name ? [{ name, issuer, amount, line }] : [];
  });
}

function instrumentIssuer(name: string, nodes: string[]) {
  const candidates = nodes.filter((node) => name.startsWith(`${node} `));
  return candidates.length === 1 ? (candidates[0] ?? null) : null;
}

function transactionTable(entry: OutputEntry) {
  return (
    registerTable(entry, "transaction_summary", ["Transaction", "Status"]) ??
    tableUnder(entry, "Transaction and capital allocation summary") ??
    tableUnder(entry, "Transaction summary")
  );
}

function transactionAmount(text: string) {
  const lead = leadingMillions(text);
  const exactLead = lead && /\b([\d,.]+) ?(?:million|m)\b/.exec(lead.written)?.[1];
  if (lead && exactLead && lead.value >= 0) {
    return displayNumber(exactLead, `${lead.currency} millions`);
  }
  const match = TRANSACTION_MONEY.exec(text);
  if (!match) return null;
  const [, rawCurrency, digits, unitWord] = match;
  const currency = rawCurrency?.toUpperCase() === "US$" ? "USD" : rawCurrency?.toUpperCase();
  const parsed = readDecimal(digits ?? "");
  if (!currency || !digits || !parsed || parsed.n < 0n) return null;
  const scale = /^(?:billions?|bn)$/i.test(unitWord ?? "") ? 3 : 0;
  const scaled =
    scale > 0
      ? decimalText(parsed.n, parsed.places - scale, false)
      : decimalText(parsed.n, parsed.places, false);
  return displayNumber(scaled, `${currency} millions`);
}

function cleanInstrumentTitle(raw: string) {
  const stripped = raw
    .replace(
      /\s*\([^)]*\b(?:USD|US\$|[A-Z]{3})\s*[\d,.]+\s*(?:[Bb]illions?|[Bb][Nn]|[Mm]illions?|[Mm])[^)]*\)/g,
      "",
    )
    .replace(
      /,\s*(?:USD|US\$|[A-Z]{3})\s*[\d,.]+\s*(?:[Bb]illions?|[Bb][Nn]|[Mm]illions?|[Mm])\b.*$/,
      "",
    )
    .replace(
      /^(?:USD|US\$|[A-Z]{3})\s*[\d,.]+\s*(?:[Bb]illions?|[Bb][Nn]|[Mm]illions?|[Mm])\s+/,
      "",
    )
    .trim();
  return nameOf(stripped || raw);
}

function legacyDebt(entry: OutputEntry, nodes: string[]) {
  const table = transactionTable(entry);
  if (!table) return [];
  const labelAt = columnOf(table, "Transaction");
  const statusAt = columnOf(table, "Status");
  if (labelAt < 0 || statusAt < 0) return [];
  return table.rows.flatMap(({ cells, line }) => {
    const cellText = cells[labelAt] ?? "";
    const colon = cellText.indexOf(":");
    const description = colon >= 0 ? cellText.slice(0, colon) : cellText;
    const rest = colon >= 0 ? cellText.slice(colon + 1) : cellText;
    const status = cells[statusAt]?.trim() ?? "";
    if (!INSTRUMENT.test(description) || !COMPLETED.test(status)) return [];
    if (RETIRED.test(description) || RETIRED.test(status)) return [];
    const title = cleanInstrumentTitle(description);
    const amount = transactionAmount(rest) ?? (colon >= 0 ? transactionAmount(description) : null);
    if (!title || !amount) return [];
    const issuer = instrumentIssuer(title, nodes);
    return [
      {
        name: issuer ? title.slice(issuer.length).trim() : title,
        issuer,
        amount,
        line,
      },
    ];
  });
}

export function businessStructure(entry: OutputEntry) {
  const current = mapOf(entry, "corporate and debt structure");
  const map = current.state === "absent" ? mapOf(entry, "ownership and control") : current;
  const nodes =
    map.state === "ready" ? [...new Set(map.edges.flatMap(({ from, to }) => [from, to]))] : [];
  const table = debtTable(entry);
  const written = table ? typedDebt(table) : null;
  return {
    map,
    instruments: written ?? legacyDebt(entry, nodes),
    debtLine: written ? table?.line : undefined,
  };
}
