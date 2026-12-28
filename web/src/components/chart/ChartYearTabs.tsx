import { useState, type ReactNode } from "react";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";

type Year = { id: string; label: string; chart: ReactNode };

export function ChartYearTabs({
  label,
  years,
}: {
  label: string;
  years: readonly [Year, ...Year[]];
}) {
  const [selected, setSelected] = useState(years[0].id);
  const current = years.some(({ id }) => id === selected) ? selected : years[0].id;
  return (
    <Tabs
      selectedKey={current}
      onSelectionChange={(key) => {
        setSelected(String(key));
      }}
    >
      <TabList aria-label={label} type="underline">
        {years.map(({ id, label }) => (
          <Tab key={id} id={id}>
            {label}
          </Tab>
        ))}
      </TabList>
      {years.map(({ id, chart }) => (
        <TabPanel key={id} id={id}>
          {chart}
        </TabPanel>
      ))}
    </Tabs>
  );
}
