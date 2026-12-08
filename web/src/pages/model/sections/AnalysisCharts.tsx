import type { ReactNode } from "react";
import { BulletChart } from "@/components/chart/BulletChart";
import { DumbbellChart } from "@/components/chart/DumbbellChart";
import type { Headroom, Segments } from "../slice/types";
import { ChartCard, END_HEADING, cellRows, chartTrace } from "./shared";

/** The section's own focus ring when the index moves focus to it. */
export const JUMP_TARGET =
  "scroll-mt-4 outline-focus focus-visible:outline-2 focus-visible:outline-offset-4";

function SectionCard({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} tabIndex={-1} aria-label={title} className={JUMP_TARGET}>
      <ChartCard>{children}</ChartCard>
    </section>
  );
}

function chartCommon<C>(data: {
  title: string;
  subtitle: string;
  note: string;
  trace: string | null;
  head: string[];
  rows: readonly { label: string; cells: C[]; trace: string | null }[];
}) {
  return {
    title: data.title,
    as: "h3" as const,
    subtitle: data.subtitle,
    note: data.note,
    actions: chartTrace(data.trace, data.title),
    table: {
      head: data.head,
      endHeading: END_HEADING,
      rows: cellRows(data.rows, data.title),
    },
  };
}

/** Headroom to covenants and rating triggers: one bar per measure against its dashed level. */
export function HeadroomSection({ id, data }: { id: string; data: Headroom }) {
  return (
    <SectionCard id={id} title={data.title}>
      <BulletChart
        {...chartCommon(data)}
        rows={data.rows.map(({ label, sub, value, target, axisMax, text }) => ({
          label,
          sub,
          value,
          target,
          axisMax,
          text,
        }))}
      />
    </SectionCard>
  );
}

/** EBITDA margin by segment: an earlier and a later mark per row on one shared axis. */
export function SegmentsSection({ id, data }: { id: string; data: Segments }) {
  return (
    <SectionCard id={id} title={data.title}>
      <DumbbellChart
        {...chartCommon(data)}
        names={data.names}
        axis={data.axis}
        rows={data.rows.map(({ label, from, to, text }) => ({ label, from, to, text }))}
      />
    </SectionCard>
  );
}
