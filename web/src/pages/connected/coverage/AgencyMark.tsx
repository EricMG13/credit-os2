import { cx } from "@/utils/cx";
import { dateText, type AgencyRating } from "./model";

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
