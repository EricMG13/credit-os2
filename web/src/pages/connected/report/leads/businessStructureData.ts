import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { readDecimal } from "@/utils/decimalText";
import type { OutputEntry, Table } from "../../publishedReport";
import { columnOf, tableUnder } from "./kit/tables";
import { CELL_IN_EVIDENCE, leadingMillions, mapOf, readerCell } from "./read";

const INSTRUMENT = /\b(?:term loans?|notes|bonds?|debentures?|credit facility|revolver)\b/i;
const RETIRED = /\b(?:redeem(?:ed|s)?|redemption|repaid|repayment|tender)\b/i;
const COMPLETED = /^(?:completed|issued|outstanding|drawn)\b/i;
const NONE = /^(?:not (?:stated|supplied|available)|none|[—–-])\b/i;

function debtTable(entry: OutputEntry) {
  return tableUnder(entry, "Chart data: Debt instruments") ?? tableUnder(entry, "Debt instruments");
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

function legacyDebt(entry: OutputEntry, nodes: string[]) {
  const table = tableUnder(entry, "transaction_summary");
  if (!table) return [];
  const labelAt = columnOf(table, "Transaction");
  const statusAt = columnOf(table, "Status");
  return table.rows.flatMap(({ cells, line }) => {
    const [description = "", rest = ""] = (cells[labelAt] ?? "").split(":");
    const status = cells[statusAt]?.trim() ?? "";
    if (!INSTRUMENT.test(description) || !COMPLETED.test(status)) return [];
    if (RETIRED.test(description) || RETIRED.test(status)) return [];
    const title = nameOf(description);
    const written = leadingMillions(rest);
    const exact = written && /\b([\d,.]+) ?(?:million|m)\b/.exec(written.written)?.[1];
    if (!title || !written || !exact || written.value < 0) return [];
    const issuer = instrumentIssuer(title, nodes);
    return [
      {
        name: issuer ? title.slice(issuer.length).trim() : title,
        issuer,
        amount: displayNumber(exact, `${written.currency} millions`),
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
