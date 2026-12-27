import { createElement, useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { DraftLink, useHasIq, useLiveIq } from "../../clean-sheet/CleanShell";
import { notesApi } from "./api/notesApi";
import { Button } from "@/components/base/buttons/button";
import { getWorkspaceFlags } from "../iq/api";
import { chooseSelection, createSelection } from "../iq/apiV2";
import { isFailure } from "../iq/refusals";
import {
  createFromSavedView,
  LIBRARY_UNAVAILABLE,
  returnToSelection,
} from "../iq/selectionAdapter";
import type { ReturnContextInput, SelectionCreateRequest } from "../iq/selectionTypes";
import { useResource } from "./useResource";

type Surface = "coverage" | "signal" | "report";
type Source =
  | { kind: "coverage"; request: SelectionCreateRequest }
  | { kind: "chooser"; issuerId: string; returnContext: ReturnContextInput };
type Flags = { workspacePreview?: unknown; selectionWritesEnabled?: unknown };
type ReturnView = Awaited<ReturnType<typeof returnToSelection>>;
export type SurfaceReturn = ReturnView & { selectionRef: string };
const REF = /^[A-Za-z0-9_-]{43}$/u;
const SIGNAL =
  /^\/signal\/?(?:#\/signal\/[A-Za-z0-9._-]+\/(?:for-you|latest|saved|issuer\/[A-Za-z0-9._%-]+|topic\/[A-Za-z0-9._%-]+|group\/[A-Za-z0-9._%-]+(?:\/thread\/[A-Za-z0-9._%-]+)?|digest\/[A-Za-z0-9._%-]+))?$/u;
const REPORT =
  /^\/report\/([A-Za-z0-9_.%+-]+)\/?(?:#(?:overview|changes|forecast|evidence|deliverables|modules(?:\/[A-Za-z0-9._%-]+)?))?$/u;

function routeSurface(route: string): Surface | undefined {
  if (route === "/coverage" || route === "/coverage/") return "coverage";
  if (SIGNAL.test(route)) return "signal";
  const segment = REPORT.exec(route)?.[1];
  if (!segment) return;
  // A malformed escape or decoded path separator cannot name a connected report.
  try {
    const folder = decodeURIComponent(segment);
    if (folder !== "." && folder !== ".." && /^[\p{Letter}\p{Number}_. -]+$/u.test(folder))
      return "report";
  } catch (error) {
    if (!(error instanceof URIError)) throw error;
  }
}

function writesEnabled(flags?: Flags) {
  return flags?.workspacePreview === true && flags.selectionWritesEnabled === true;
}

export async function createSurfaceSelection(
  flags: Flags | undefined,
  getSource: () => Source | undefined | Promise<Source | undefined>,
  navigate = (path: string) => {
    window.location.assign(path);
  },
  isCurrent = () => true,
) {
  if (!writesEnabled(flags)) return false;
  try {
    const source = await getSource();
    if (!source || !isCurrent()) return false;
    let reply;
    if (source.kind === "coverage") {
      const { request } = source;
      if (routeSurface(request.returnContext?.originatingRoute ?? "") !== "coverage") return false;
      reply = await createFromSavedView(request, request.expectedSourceRevision);
    } else {
      const { returnContext, issuerId } = source;
      const surface = routeSurface(returnContext.originatingRoute);
      if (surface !== "signal" && surface !== "report") return false;
      const id = issuerId.replace(/^id:/u, "");
      const chooser = await chooseSelection({ query: id });
      if (!isCurrent() || !chooser.entries.some((entry) => entry.issuerId === id)) return false;
      reply = await createSelection({
        operationId: chooser.operationId,
        sourceRef: chooser.chooserRef,
        memberChoices: [{ issuerId: id, instrumentIds: [] }],
        subjectIssuerId: id,
        returnContext,
      });
    }
    if (!isCurrent() || typeof reply.selectionRef !== "string" || !REF.test(reply.selectionRef))
      return false;
    navigate("/iq?selectionRef=" + reply.selectionRef);
    return true;
  } catch (error) {
    // The surface displays a generic failure. Raw service errors can contain issuer context.
    if (!isFailure(error)) console.warn("IQ selection handoff failed.");
    return false;
  }
}

const skipFlags = () => Promise.resolve(undefined);

function liveSelectionMode(flags: Flags | undefined, error: string) {
  if (error) return "unavailable";
  if (flags === undefined) return "loading";
  if (writesEnabled(flags)) return "enabled";
  return flags.workspacePreview !== true || flags.selectionWritesEnabled === false
    ? "rollback"
    : "unavailable";
}

export function useSurfaceSelection(available: boolean) {
  const liveIq = useLiveIq();
  const {
    value: flags,
    error,
    retry,
  } = useResource<Flags | undefined>(available && liveIq ? getWorkspaceFlags : skipFlags);
  const mode = !available ? "hidden" : !liveIq ? "rollback" : liveSelectionMode(flags, error);
  const [status, setStatus] = useState<"busy" | "failed">();
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const ask = async (getSource: Parameters<typeof createSurfaceSelection>[1]) => {
    if (request.current || mode !== "enabled") return;
    const controller = new AbortController();
    const address = window.location.href;
    const current = () => !controller.signal.aborted && window.location.href === address;
    request.current = controller;
    setStatus("busy");
    const sent = await createSurfaceSelection(flags, getSource, undefined, current);
    request.current = null;
    if (!controller.signal.aborted) setStatus(sent || !current() ? undefined : "failed");
  };
  return {
    mode,
    retry,
    busy: status === "busy",
    error: status === "failed" ? LIBRARY_UNAVAILABLE : undefined,
    ask,
  };
}

function returnRef() {
  return new URLSearchParams(window.location.search).get("returnSelectionRef");
}

function routeWithRef(route: string, selectionRef: string) {
  return route.replace(/#|$/u, (suffix) => "?returnSelectionRef=" + selectionRef + suffix);
}

/** Used by the IQ Return action when the shared shell is composed. */
export async function selectionReturnDestination(selectionRef: string) {
  const { originatingRoute } = await returnToSelection(selectionRef);
  if (!routeSurface(originatingRoute) || !REF.test(selectionRef))
    throw new Error(LIBRARY_UNAVAILABLE);
  return routeWithRef(originatingRoute, selectionRef);
}

export async function resolveReturnTarget(selectionRef: string): Promise<ReturnView | null> {
  if (!REF.test(selectionRef)) return null;
  try {
    const view = await returnToSelection(selectionRef);
    return routeSurface(view.originatingRoute) ? view : null;
  } catch (error) {
    // Refused or unavailable returns must leave the current surface alone.
    if (!isFailure(error)) console.warn("IQ selection return failed.");
    return null;
  }
}

function samePage(path: string) {
  return window.location.pathname.replace(/\/$/u, "") === path.replace(/\/$/u, "");
}

export function useSurfaceReturn(surface: Surface, available = true) {
  const [ref] = useState(returnRef);
  const load = useCallback(
    async (signal: AbortSignal) => {
      if (!ref || !available || returnRef() !== ref) return undefined;
      const location = window.location;
      const address = location.href;
      const view = await resolveReturnTarget(ref);
      if (
        signal.aborted ||
        location.href !== address ||
        !view ||
        routeSurface(view.originatingRoute) !== surface
      )
        return null;
      const target = new URL(view.originatingRoute, location.origin);
      // The IQ route opens the requested page. A mounted surface may only restore its own page.
      if (!samePage(target.pathname)) return null;
      if (location.hash !== target.hash) {
        const destination = routeWithRef(view.originatingRoute, ref);
        window.history.replaceState(window.history.state, "", destination);
        window.dispatchEvent(
          new HashChangeEvent("hashchange", { oldURL: address, newURL: location.href }),
        );
      }
      return { ...view, selectionRef: ref };
    },
    [surface, ref, available],
  );
  const { value, error } = useResource(load);
  return { view: value, pending: available && ref !== null && value === undefined && !error };
}

function applyReturnFocus(container: ParentNode, focusTarget: ReturnView["focusTarget"]) {
  if (!focusTarget) return false;
  const row = Array.from(container.querySelectorAll<HTMLElement>("[data-return-row]")).find(
    (candidate) => candidate.dataset.returnRow === focusTarget.rowId,
  );
  if (!row) return false;
  const target =
    focusTarget.role === "action"
      ? row.querySelector<HTMLElement>("button:not(:disabled), a[href]")
      : row;
  (target ?? row).focus({ preventScroll: true });
  return true;
}

export function finishSurfaceReturn(container: ParentNode, view: SurfaceReturn, ready = false) {
  const target = new URL(view.originatingRoute, window.location.origin);
  if (
    !samePage(target.pathname) ||
    window.location.hash !== target.hash ||
    returnRef() !== view.selectionRef
  )
    return false;
  if (view.focusTarget && !applyReturnFocus(container, view.focusTarget) && !ready) return false;
  window.history.replaceState(window.history.state, "", view.originatingRoute);
  return true;
}

export function SurfaceAsk({
  view,
  rowId,
  issuerId,
  available = true,
  defaultHash = "",
  preparing = false,
  className,
  children,
}: {
  view?: SurfaceReturn | null;
  rowId: string;
  issuerId?: string | (() => Promise<string | undefined>);
  available?: boolean;
  defaultHash?: string;
  preparing?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const handoff = useSurfaceSelection(available);
  const { mode } = handoff;
  const ref = useCallback(
    (node: HTMLDivElement | null) => {
      if (
        node &&
        view &&
        mode !== "loading" &&
        !preparing &&
        (!view.focusTarget || view.focusTarget.rowId === rowId)
      )
        finishSurfaceReturn(node, view);
    },
    [view, rowId, mode, preparing],
  );
  const ask = () => {
    const originatingRoute = window.location.pathname + (window.location.hash || defaultHash);
    void handoff.ask(async () => {
      const id = typeof issuerId === "function" ? await issuerId() : issuerId;
      if (id)
        return {
          kind: "chooser",
          issuerId: id,
          returnContext: { originatingRoute, focusTarget: { role: "action", rowId } },
        };
    });
  };
  const control =
    mode === "enabled"
      ? createElement(
          Button,
          {
            size: "sm",
            color: "secondary",
            isDisabled: preparing || handoff.busy || !issuerId,
            onPress: ask,
          },
          "Ask in IQ",
        )
      : mode === "rollback" || mode === "loading"
        ? children
        : mode === "unavailable"
          ? createElement(HandoffUnavailable, { retry: handoff.retry })
          : null;
  return createElement(
    "div",
    { ref, className },
    handoff.error && createElement("span", { role: "alert" }, handoff.error),
    // Reserve the fallback link's space until the workspace flags settle.
    createElement(
      "div",
      {
        "data-return-row": rowId,
        tabIndex: -1,
        className: mode === "loading" ? "invisible" : undefined,
      },
      control,
    ),
  );
}

export function HandoffUnavailable({ retry }: { retry: () => void }) {
  return createElement(
    Button,
    { size: "sm", color: "secondary", onPress: retry },
    "IQ unavailable · Retry",
  );
}

export function IssuerDraftLinks({ issuerId }: { issuerId?: string | null }) {
  const hasIq = useHasIq();
  const liveIq = useLiveIq();
  const id = issuerId?.replace(/^id:/u, "");
  const { value } = useResource(
    useCallback(
      async (signal: AbortSignal) => {
        if (!hasIq || !liveIq || !id) return undefined;
        const { notes } = await notesApi.list(id, signal);
        return notes.filter(
          (note) =>
            note.status === "draft" &&
            (note.issuer_id === null || note.issuer_id?.replace(/^id:/u, "") === id),
        );
      },
      [hasIq, liveIq, id],
    ),
  );
  if (!value?.length) return null;
  return createElement(
    "ul",
    { "aria-label": "Research note drafts", className: "grid gap-1" },
    value.map((note) =>
      createElement(
        "li",
        { key: note.id, className: "flex flex-wrap items-center gap-x-2 gap-y-1" },
        createElement(
          "span",
          {
            className:
              "rounded-full border border-border-hairline bg-surface-subtle px-2 text-caption text-text-secondary",
          },
          "Draft",
        ),
        createElement(DraftLink, { id: note.id, children: note.title }),
      ),
    ),
  );
}
