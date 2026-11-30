// Signal in the connected app: the Signal screens on the service's snapshot. The page sits at the
// path /signal, edge to edge in the shell, and moves between its screens on the URL hash. Only the
// connected app mounts it; the design-reference app has no service and never asks for one.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/base/buttons/button";
import { useRegisterQuickItems } from "../../../clean-sheet/CleanShell";
import type { PaletteDestination } from "../../../clean-sheet/CommandPalette";
import { useHashRoute } from "../../../route";
import { PageHeader } from "../../../shell/PageHeader";
import { SourceContext } from "../../source";
import { SignalActionsContext, SignalAsOfContext } from "../actions";
import { FeedSkeleton } from "../FeedStates";
import { SignalLogosContext } from "../logos";
import { TARGET } from "../parts/classes";
import { sceneHref } from "../SignalFrame";
import { readSlice } from "../slice";
import { LIVE_SCENE } from "./hold";
import { SignalLibraryProvider } from "./libraryBridge";
import { LiveLogos } from "./logos";
import { HOME_HREF, placeOf } from "./place";
import type { Failure } from "./service";
import { useLiveSignal } from "./useLiveSignal";

/** A full-bleed page restores the shell's padding around what is not the Signal frame. */
const PADDED = "p-4 sm:p-8";

function NotFound() {
  return (
    <div className={PADDED}>
      <PageHeader
        title="Page not found"
        actions={
          <Button href={HOME_HREF} className={TARGET}>
            Back to For you
          </Button>
        }
      />
      <p className="mt-6 text-body text-text-secondary">No Signal page has this address.</p>
    </div>
  );
}

/** Before the first snapshot: who is reading and what they follow is not known yet, so no frame is drawn. */
function Loading() {
  return (
    <div className={PADDED}>
      <PageHeader title="Signal" />
      <FeedSkeleton />
    </div>
  );
}

/** No snapshot could be read: the sentence, the reader's reason for a slice it refused, and Retry. */
function Unread({ failure, onRetry }: { failure: Failure; onRetry: () => void }) {
  return (
    <div className={PADDED}>
      <PageHeader
        title="Signal"
        actions={
          <Button color="secondary" className={TARGET} onPress={onRetry}>
            Retry
          </Button>
        }
      />
      <p role="alert" className="mt-6 text-body text-text-secondary">
        {failure.text}
      </p>
      {failure.reason === null ? null : (
        <p className="mt-2 text-body wrap-anywhere text-text-secondary">{failure.reason}</p>
      )}
    </div>
  );
}

/**
 * A page load would start at the top. A hash route keeps the frame, whose content region is the one
 * scroller, so another screen would open at the offset the last one was left at.
 */
function useTopOnRoute(route: string) {
  useLayoutEffect(() => {
    const content = document.getElementById("signal-content");
    if (content !== null) content.scrollTop = 0;
  }, [route]);
}

/** The page's logos, asked of the service while the page is drawn and given up when it goes. */
function useLogos(): LiveLogos {
  const [logos] = useState(() => new LiveLogos());
  useEffect(() => {
    logos.open();
    return () => {
      logos.close();
    };
  }, [logos]);
  return logos;
}

export function SignalLive({ profileRevision = 0 }: { profileRevision?: number }) {
  const route = useHashRoute();
  useTopOnRoute(route);
  const logos = useLogos();
  const place = useMemo(() => placeOf(route), [route]);
  const { source, failure, actions: rawActions, asOf } = useLiveSignal(place.at, route);
  const actions = useMemo(
    () => ({
      ...rawActions,
      refresh: () => {
        logos.retryFailed();
        rawActions.refresh();
      },
    }),
    [rawActions, logos],
  );
  const lastProfileRevision = useRef(profileRevision);
  useEffect(() => {
    if (lastProfileRevision.current === profileRevision) return;
    lastProfileRevision.current = profileRevision;
    logos.reset();
    actions.refresh();
  }, [actions, logos, profileRevision]);
  const quickItems = useMemo<PaletteDestination[]>(() => {
    if (source === null) return [];
    const slice = readSlice(source.signal);
    const scene =
      slice.kind === "ok" ? slice.data.scenes.find((item) => item.id === LIVE_SCENE) : undefined;
    if (scene === undefined) return [];
    const { topics, groups, digests, issuers } = scene.snapshot.channels;
    return [
      ...topics.map((topic) => ({
        id: `sig-topic-${topic.id}`,
        label: `#${topic.name}`,
        href: sceneHref(scene, `topic/${encodeURIComponent(topic.id)}`),
        group: "Channels" as const,
        detail: "Signal topic",
        keywords: topic.keywords.join(" "),
      })),
      ...groups.map((group) => ({
        id: `sig-group-${group.id}`,
        label: group.name,
        href: sceneHref(scene, `group/${encodeURIComponent(group.id)}`),
        group: "Channels" as const,
        detail: "Research group",
      })),
      ...digests.map((digest) => ({
        id: `sig-digest-${digest.id}`,
        label: digest.name,
        href: sceneHref(scene, `digest/${encodeURIComponent(digest.id)}`),
        group: "Channels" as const,
        detail: "Digest",
      })),
      ...(issuers ?? []).map((issuer) => ({
        id: `sig-issuer-${issuer.id}`,
        label: issuer.name,
        href: sceneHref(scene, `issuer/${encodeURIComponent(issuer.id)}`),
        group: "Issuers" as const,
        detail: "Issuer room",
      })),
    ];
  }, [source]);
  useRegisterQuickItems(quickItems);
  if (place.matched === null) return <NotFound />;
  if (source === null) {
    return failure === null ? <Loading /> : <Unread failure={failure} onRetry={actions.refresh} />;
  }
  return (
    <SignalActionsContext value={actions}>
      <SignalAsOfContext value={asOf}>
        <SignalLogosContext value={logos}>
          <SignalLibraryProvider route={route}>
            <SourceContext value={source}>
              {place.matched.route.render(place.matched.params)}
            </SourceContext>
          </SignalLibraryProvider>
        </SignalLogosContext>
      </SignalAsOfContext>
    </SignalActionsContext>
  );
}
