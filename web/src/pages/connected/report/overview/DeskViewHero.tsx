import { ArrowRight } from "@untitledui/icons";
import type { ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import type { LeadingBlock } from "../../iq/api";
import { getSnapshot, publishedRunForFolder } from "../../publishedReport";
import { asOfDate } from "../../runFigures";
import { IssuerDraftLinks, SurfaceAsk, useSurfaceReturn } from "../../selectionReturn";

type Leader = NonNullable<LeadingBlock["leader"]> & { coverageOwner?: boolean };
export type DeskLeading = Omit<LeadingBlock, "leader"> & { leader: Leader | null };

export function analystRunLine({
  runAvailable,
  runAsOf,
}: Pick<Leader, "runAvailable" | "runAsOf">) {
  if (!runAvailable) {
    return runAsOf === null
      ? "run no longer available"
      : `run no longer available (${asOfDate(runAsOf)})`;
  }
  return runAsOf === null ? null : `written on the run of ${asOfDate(runAsOf)}`;
}

function OpenDeskResearch({ issuer, issuerKey }: { issuer: string; issuerKey?: string | null }) {
  const { pathname } = window.location;
  const segment = /^\/report\/([^/]+)\/?$/u.exec(pathname)?.[1];
  const { view } = useSurfaceReturn("report", Boolean(segment));
  const issuerId = async () => {
    if (issuerKey || !segment) return issuerKey ?? undefined;
    // The desk card receives the display name. Resolve the stable ID from its exact run.
    const folder = decodeURIComponent(segment);
    const snapshot = await getSnapshot(new AbortController().signal, folder);
    return snapshot
      ? (publishedRunForFolder(snapshot.workspace.runs, folder)?.[1].issuerKey ?? undefined)
      : undefined;
  };
  return (
    <SurfaceAsk
      view={view}
      rowId="overview"
      issuerId={issuerId}
      defaultHash="#overview"
      available={Boolean(segment)}
    >
      <Button
        href={"/iq?issuer=" + encodeURIComponent(issuer)}
        color="link-gray"
        size="sm"
        className="min-h-8 w-fit text-text-small-strong"
        iconTrailing={ArrowRight}
      >
        Open in Research Notes
      </Button>
    </SurfaceAsk>
  );
}

export function DeskViewHero({
  leading,
  researchIssuer,
  researchIssuerKey,
  as: Heading = "h3",
  children,
}: {
  leading: DeskLeading;
  researchIssuer?: string;
  researchIssuerKey?: string | null;
  as?: "h3" | "h4";
  children?: ReactNode;
}) {
  const { leader } = leading;
  if (leader === null) return null;

  const pinned = leader.coverageOwner === true;
  const date = leader.committedAt.slice(0, 10);
  const runLine = analystRunLine(leader);
  return (
    <section className="grid min-w-0 gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle p-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <Heading className="text-lead font-medium text-text-primary">Published desk view</Heading>
        {pinned ? (
          <Badge size="sm" color="gray" className="bg-surface-card text-text-small-strong">
            Coverage owner / House view
          </Badge>
        ) : null}
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 text-small text-text-small-strong tabular-nums">
        <Badge
          size="sm"
          color="gray"
          className="border border-border-control bg-surface-inverse text-text-on-action ring-0"
        >
          {leader.grade}
        </Badge>
        <span className="font-medium wrap-anywhere">{leader.author.name}</span>
        <time dateTime={date}>{asOfDate(date)}</time>
        {runLine === null ? null : <span>{runLine}</span>}
      </div>
      {children}
      {researchIssuer && <OpenDeskResearch issuer={researchIssuer} issuerKey={researchIssuerKey} />}
      {researchIssuer && <IssuerDraftLinks issuerId={researchIssuerKey} />}
    </section>
  );
}
