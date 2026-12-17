import {
  Children,
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  type ReactNode,
} from "react";
import { ArrowDownLeft, ArrowUpRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { serviceText } from "../api";
import { useWidth } from "../coverage/useWidth";

const SingleRowContext = createContext(false);

export function WorkbenchBentoRow({
  children,
  stretch = false,
}: {
  children: ReactNode;
  stretch?: boolean;
}) {
  const single = Children.toArray(children).length <= 1;
  return (
    <div
      className={`@container grid min-w-0 gap-4 empty:hidden ${stretch ? "items-stretch" : "items-start"} ${single ? "grid-cols-1 [&>*]:col-span-full" : "grid-cols-12"}`}
    >
      <SingleRowContext.Provider value={single}>{children}</SingleRowContext.Provider>
    </div>
  );
}

type Props = {
  title: string;
  subtitle?: string;
  kind: "chart" | "table" | "mixed";
  activeView?: "chart" | "table";
  defaultSpan?: 6 | 12;
  expanded: boolean;
  onToggleExpand: () => void;
  minPlotWidth?: number;
  expandRevealsDetail?: boolean;
  headerActions?: ReactNode;
  children: ReactNode;
};

export function WorkbenchBentoCard({
  title,
  subtitle,
  kind,
  activeView,
  defaultSpan = 6,
  expanded,
  onToggleExpand,
  minPlotWidth = 460,
  expandRevealsDetail = false,
  headerActions,
  children,
}: Props) {
  const heading = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [plotRef, width] = useWidth<HTMLDivElement>(520);
  const singleRow = useContext(SingleRowContext);
  const stacked = defaultSpan === 6 && width > 0 && width < minPlotWidth;
  const canExpand =
    kind !== "table" &&
    activeView !== "table" &&
    (expandRevealsDetail || (defaultSpan === 6 && !stacked && !singleRow));
  const isExpanded = expanded && canExpand;
  const Icon = isExpanded ? ArrowDownLeft : ArrowUpRight;

  useEffect(() => {
    if (!isExpanded) return;
    const collapse = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"], dialog[open]')) return;
      onToggleExpand();
      trigger.current?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", collapse);
    return () => {
      document.removeEventListener("keydown", collapse);
    };
  }, [isExpanded, onToggleExpand]);

  return (
    <section
      aria-labelledby={heading}
      className={`cs-cov-card relative min-w-0 tabular-nums ${defaultSpan === 12 || stacked || (isExpanded && !singleRow) ? "col-span-12" : "col-span-6"}`}
    >
      <header className="mb-4 flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="mr-auto">
          <h2 id={heading} className="text-base font-semibold">
            {serviceText(title)}
          </h2>
          {subtitle && <p className="text-small text-text-small-strong">{serviceText(subtitle)}</p>}
        </div>
        {headerActions}
        {canExpand && (
          <Button
            ref={trigger}
            size="sm"
            color="tertiary"
            className="min-h-8 py-1.5"
            aria-expanded={isExpanded}
            aria-label={`${isExpanded ? "Collapse" : "Expand"} ${serviceText(title)}`}
            iconTrailing={Icon}
            onPress={onToggleExpand}
          >
            {isExpanded ? "Collapse" : "Expand"}
          </Button>
        )}
      </header>
      {/* Measure the half-row plot footprint even at full span, so resizing can restore the pair. */}
      <div
        ref={plotRef}
        aria-hidden="true"
        className="invisible absolute h-px w-[calc(50cqw-2*var(--spacing)-2*var(--cs-pad-card)-2px)] max-w-full"
      />
      {children}
    </section>
  );
}
