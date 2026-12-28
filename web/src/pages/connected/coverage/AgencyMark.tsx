import { cx } from "@/utils/cx";

/** One agency's rating as written: the symbol, its watch mark (R15-27) kept apart, and its date as written. */
export type AgencyRating = {
  agency: string;
  symbol: string;
  watch: string | null;
  date: string | null;
};

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

/** A date drawn as `30 Sep 2024` where it is written as `2024-09-30`; any other writing stays as written. */
export function dateText(written: string): string {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(written.trim());
  const month = iso ? Number(iso[2]) : 0;
  const day = iso ? Number(iso[3]) : 0;
  return iso && month >= 1 && month <= 12 && day >= 1 && day <= 31
    ? `${String(day)} ${MONTHS[month - 1] ?? ""} ${iso[1] ?? ""}`
    : written.trim();
}

/**
 * One agency's rating as written (D-11): the symbol, a watch mark beside it (R15-27) and its date in
 * the header form `30 Sep 2024`. With no date the rating stands alone and says so in its title and
 * for a screen reader (R16-6).
 */
export function AgencyMark({ item, stacked = false }: { item: AgencyRating; stacked?: boolean }) {
  return (
    <span
      className={cx(
        "inline-flex items-baseline gap-x-1.5",
        stacked ? "flex-col leading-tight" : "flex-wrap",
      )}
      title={item.date === null ? "date not stated" : undefined}
    >
      <span className="inline-flex items-baseline gap-1">
        <span className="font-medium">{item.symbol}</span>
        {item.watch !== null && (
          <span className="cs-cov-watch" title={`on watch ${item.watch}`}>
            <span className="sr-only">on watch </span>
            {item.watch}
          </span>
        )}
      </span>
      {item.date === null ? (
        <span className="sr-only">, date not stated</span>
      ) : (
        <span className="text-caption text-text-small-strong">{dateText(item.date)}</span>
      )}
    </span>
  );
}
