import { createElement as h, Fragment, type ComponentProps } from "react";
import { OverlaidTrendsView, trendsId, trendsTab } from "./OverlaidTrendsView";
export function ChartsCompareLens(props: ComponentProps<typeof OverlaidTrendsView>) {
  const className = "min-h-8 rounded-ds-sm bg-surface-selected px-3 text-small font-medium";
  const tab = { id: trendsTab, role: "tab", "aria-selected": true, "aria-controls": trendsId };
  const heading = h("button", { ...tab, className, type: "button" }, "Overlaid Trends");
  return h(Fragment, null, h("div", { role: "tablist" }, heading), h(OverlaidTrendsView, props));
}
