import type { ComponentProps } from "react";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { OverlaidTrendsView } from "./OverlaidTrendsView";
import { ScatterAndCurveView } from "./ScatterAndCurveView";
import { SideBySideCompareView } from "./SideBySideCompareView";
type Props = ComponentProps<typeof OverlaidTrendsView> &
  Pick<ComponentProps<typeof ScatterAndCurveView>, "periodKey" | "marketOnly" | "onIssuer"> &
  Pick<ComponentProps<typeof SideBySideCompareView>, "onTrace">;
export function ChartsCompareLens(props: Props) {
  const revisionPending = props.snapshotRevision !== props.cohortRevision;
  return (
    <Tabs className="min-w-0 gap-4">
      <TabList aria-label="Charts and Compare views" className="flex-wrap">
        <Tab id="trends">Overlaid Trends</Tab>
        <Tab id="scatter">Scatter & Curves</Tab>
        <Tab id="compare">Side-by-Side Compare</Tab>
      </TabList>
      <TabPanel id="trends" shouldForceMount className={({ isInert }) => (isInert ? "hidden" : "")}>
        <OverlaidTrendsView {...props} />
      </TabPanel>
      <TabPanel id="scatter">
        <ScatterAndCurveView {...props} {...props.context} />
      </TabPanel>
      <TabPanel id="compare">
        <SideBySideCompareView {...props} revisionPending={revisionPending} />
      </TabPanel>
    </Tabs>
  );
}
