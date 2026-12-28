import { publishedChart } from "./charts";
import { LegacyVisualsBase, type LegacyVisualsProps } from "./LimitsVisual";

export { LegacyForecast } from "./LegacyForecast";

export function LegacyVisuals(props: LegacyVisualsProps) {
  return <LegacyVisualsBase {...props} drawChart={publishedChart} />;
}
