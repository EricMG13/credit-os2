import { Bento } from "../overview/Tile";
import { withDraws } from "./draws";
import { LaneTile, MapTile } from "./parts";
import { BusinessRevenueMix } from "./BusinessRevenueMix";
import { businessMixTable } from "./businessMix";
import { eventsOf, leadHref, mapOf, drawsNothing, statedInProse } from "./read";
import type { LeadProps } from "./types";
/** CP-1A: what the business is, who controls it, and what the deal changed. */
export const BusinessLead = withDraws(
  function BusinessLead(props: LeadProps) {
    const { entry, run } = props;
    if (drawsNothing(entry)) return null;
    const href = leadHref(props);
    const operating = mapOf(entry, "operating model to credit");
    const ownership = mapOf(entry, "ownership and control");
    // A map or a lane the module wrote as prose only is the frame's, in the module's words.
    const map = (read: typeof operating, name: string, absent: string) => (span: 8 | 12) =>
      !statedInProse(entry, `Map: ${name}`) && (
        <MapTile map={read} href={href} span={span} label={name} title={name} absent={absent} />
      );
    const opMap = map(
      operating,
      "Operating model to credit",
      "This page could not read the operating model.",
    );
    const ownMap = map(
      ownership,
      "Ownership and control",
      "This page could not read who owns and controls the issuer.",
    );

    // The dated history takes a row of its own, after the maps: there it has the width for its
    // time axis, and it never stacks a long list beside a short map.
    const history = !statedInProse(entry, "Events: Issuer history") && (
      <LaneTile
        lane={eventsOf(entry, "Issuer history")}
        span={12}
        label="Issuer history"
        title="Issuer history"
        href={href}
        asOf={run.asOf}
      />
    );
    return (
      <Bento>
        <BusinessRevenueMix register={businessMixTable(entry)} href={href} />
        {ownMap(12)}
        {history}
        {opMap(12)}
      </Bento>
    );
  },
  ["maps", "events"],
);
