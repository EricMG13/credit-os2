// The signal page group, mounted by the live connected app (/signal via live/place.ts).
// Add a page as a route object below with a literal `path: "/…"` property starting with /signal/.
import type { ReactElement } from "react";
import type { Route } from "../route-table";
import { SignalPage, type SignalPageKind } from "./SignalPage";

function page(kind: SignalPageKind) {
  return (params: Record<string, string>): ReactElement => (
    <SignalPage kind={kind} params={params} />
  );
}

export const signalRoutes: readonly Route[] = [
  {
    path: "/signal/:scene/feed/:view",
    home: "/signal/main/feed/for-you",
    layout: "bleed",
    title: "Signal",
    render: page("feed"),
  },
  {
    path: "/signal/:scene/briefings",
    layout: "bleed",
    title: "Signal",
    render: page("briefings"),
  },
  { path: "/signal/:scene/topic/:topic", layout: "bleed", title: "Signal", render: page("topic") },
  {
    path: "/signal/:scene/issuer/:issuer",
    layout: "bleed",
    title: "Signal",
    render: page("issuer"),
  },
  { path: "/signal/:scene/group/:group", layout: "bleed", title: "Signal", render: page("group") },
  {
    path: "/signal/:scene/group/:group/thread/:thread",
    layout: "bleed",
    title: "Signal",
    render: page("thread"),
  },
  {
    path: "/signal/:scene/digest/:digest",
    layout: "bleed",
    title: "Signal",
    render: page("digest"),
  },
  {
    path: "/signal/:scene/settings/:section",
    layout: "bleed",
    title: "Signal",
    render: page("settings"),
  },
];
