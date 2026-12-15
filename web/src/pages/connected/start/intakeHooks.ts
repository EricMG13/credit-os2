import {
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { getLatestIssuerRun, type BicsList } from "../api";
import { loanRows, pairInList } from "./sector";
import { type Place, type IntakeView, type RvMatchView, accessibleText, placeOf } from "./intake";
import { focusField } from "./fields";

/**
 * Each step and the review sheet is a history entry, so the browser's Back and Forward move
 * between them with everything typed kept. `show` moves the form to a place and says whether it
 * could; an entry the form cannot show, such as a review it no longer holds, is passed over.
 * "stay" means the form must not leave where it is (a request is outstanding): the entry the
 * browser moved to is replaced by a fresh one for the place still shown, so the URL, the
 * history and the shown step agree.
 */
export function useStepHistory(place: Place, show: (target: Place) => boolean | "stay") {
  const entry = useRef(place);
  const arrive = useEffectEvent((target: Place) => {
    if (target !== place) {
      const shown = show(target);
      if (shown === "stay") {
        window.history.pushState({ startRun: place }, "");
        return;
      }
      if (!shown) {
        window.history.back();
        return;
      }
    }
    entry.current = target;
  });
  useEffect(() => {
    window.history.replaceState({ startRun: entry.current }, "");
    const listen = (event: PopStateEvent) => {
      const target = placeOf(event.state);
      if (target) arrive(target);
    };
    window.addEventListener("popstate", listen);
    return () => {
      window.removeEventListener("popstate", listen);
    };
  }, []);
  useEffect(() => {
    if (entry.current === place) return;
    entry.current = place;
    window.history.pushState({ startRun: place }, "");
  }, [place]);
}

/**
 * While the form holds work, leaving the page (a link, Reload, closing the tab) asks the browser
 * to confirm. Once Submit has started the run the page moves on without asking.
 */
export function useLeaveWarning(holdsWork: boolean, submitted: RefObject<boolean>) {
  useEffect(() => {
    if (!holdsWork) return;
    const warn = (event: BeforeUnloadEvent) => {
      if (!submitted.current) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
    };
  }, [holdsWork, submitted]);
}

/** A notice is for the ID still in the field; a late reply for a previous ID is ignored. */
export function useIssuerNotice(issuerId: string, typedName: string, asOf: string) {
  const [notice, setNotice] = useState<{
    issuerId: string;
    text: string;
    completedDates: string[];
  }>();
  useEffect(() => {
    if (!issuerId) return;
    let current = true;
    const timer = window.setTimeout(() => {
      void getLatestIssuerRun(issuerId).then(
        (latest) => {
          const filed =
            latest.issuer_name && latest.issuer_name !== typedName.trim()
              ? ` Filed name: ${latest.issuer_name}.`
              : "";
          if (current)
            setNotice(
              latest.runs > 0
                ? {
                    issuerId,
                    text: `This issuer has ${String(latest.runs)} ${latest.runs === 1 ? "run" : "runs"}; the latest is as of ${latest.latest_as_of}.${filed}`,
                    completedDates: latest.completed_as_of_dates ?? [latest.latest_as_of],
                  }
                : undefined,
            );
        },
        () => {
          if (current) setNotice(undefined);
        },
      );
    }, 250);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [issuerId, typedName]);
  if (notice?.issuerId !== issuerId) return { text: "", priorAsOf: null };
  const priorAsOf = notice.completedDates.filter((date) => date && date <= asOf).at(-1) ?? null;
  return { text: notice.text, priorAsOf };
}

export function useIntakeFocus(
  fieldError: IntakeView["problem"],
  busy: IntakeView["busy"],
  focusedBeforeRef: RefObject<{ node: HTMLElement; text: string } | null>,
) {
  // A layout effect, so the field's section opens in the commit that shows its message, before
  // paint and before anything waiting on that message can see the section still closed.
  useLayoutEffect(() => {
    if (fieldError?.focus && busy === undefined) focusField(fieldError.field);
  }, [fieldError, busy]);

  useEffect(() => {
    if (busy !== undefined) return;
    const remembered = focusedBeforeRef.current;
    focusedBeforeRef.current = null;
    if (
      remembered?.node.isConnected &&
      document.activeElement === document.body &&
      !remembered.node.matches(":disabled") &&
      accessibleText(remembered.node) === remembered.text
    )
      remembered.node.focus();
  }, [busy, focusedBeforeRef]);
}

function parseRvMatch(raw: unknown, bics: BicsList): RvMatchView | undefined {
  if (typeof raw !== "object" || raw === null) return undefined;
  const d = raw as {
    matchState?: unknown;
    classification?: Record<string, unknown> | null;
    loans?: unknown;
  };
  if (!["unique", "stale", "ambiguous", "unmatched", "unavailable"].includes(String(d.matchState)))
    return undefined;
  const text = (v: unknown) => (typeof v === "string" ? v : "");
  // The BICS columns first, else the RV Book's own level 1 and 2 (D354).
  const c = d.classification;
  const pair = c
    ? text(c.bicsL1) && text(c.bicsL2)
      ? { l1: text(c.bicsL1), l2: text(c.bicsL2) }
      : text(c.l1)
        ? { l1: text(c.l1), l2: text(c.l2) }
        : undefined
    : undefined;
  return {
    matchState: d.matchState as RvMatchView["matchState"],
    rvPair: pair,
    suggested: pair && pairInList(bics, pair.l1, pair.l2),
    overridden: false,
    loans: loanRows(d.loans),
  };
}

export function useRvMatchPrefill(
  enabled: boolean,
  issuerName: string,
  manualSectorRef: RefObject<boolean>,
  bics: BicsList,
  onPrefill: (match: RvMatchView) => void,
) {
  const [rvMatch, setRvMatch] = useState<RvMatchView>();
  const inFlight = useRef<AbortController>(null);
  const lastQueriedRef = useRef<string>(null);
  const applyMatch = useEffectEvent(onPrefill);
  useEffect(() => {
    const trimmed = issuerName.trim();
    if (!enabled || !trimmed || lastQueriedRef.current === trimmed) return;
    const controller = new AbortController();
    inFlight.current = controller;
    const { signal } = controller;
    const lookup = async () => {
      try {
        const url = `/connected/market/match?name=${encodeURIComponent(trimmed)}`;
        const res = await fetch(url, { signal });
        if (!res.ok && !signal.aborted) {
          lastQueriedRef.current = trimmed;
          console.warn("RV Book sector lookup failed", res.status);
          return;
        }
        const parsed = res.ok && !signal.aborted ? parseRvMatch(await res.json(), bics) : undefined;
        if (!parsed || signal.aborted) return;
        lastQueriedRef.current = trimmed;
        const overridden = manualSectorRef.current;
        const match = { ...parsed, overridden };
        setRvMatch(match);
        applyMatch(match);
      } catch (failure: unknown) {
        // Lookup failure is logged and leaves the form usable.
        if (!signal.aborted) console.warn("RV Book sector lookup failed", failure);
      }
    };
    const timer = window.setTimeout(() => void lookup(), 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [enabled, issuerName, manualSectorRef, bics]);
  return {
    rvMatch,
    clearRvMatch: () => {
      inFlight.current?.abort();
      lastQueriedRef.current = null;
      setRvMatch(undefined);
    },
    markSectorOverridden: () => {
      setRvMatch((prev) => (prev ? { ...prev, overridden: true } : prev));
    },
  };
}
