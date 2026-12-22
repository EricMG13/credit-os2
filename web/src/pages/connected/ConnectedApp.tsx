import {
  Suspense,
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { UTILITY_AREAS } from "../../shell/utilityAreas";
import { Workspace } from "./Workspace";
import { AccountControl } from "./AccountControl";
import { Skeleton } from "@/components/gap/Skeleton";
import type { Area } from "../../shell/Shell";
import { CleanShell } from "../../clean-sheet/CleanShell";
import type { PaletteDestination } from "../../clean-sheet/CommandPalette";
import { LandingPage } from "../../clean-sheet/LandingPage";
import { NotificationsBell } from "../../clean-sheet/NotificationsDrawer";
import { AdminConsole } from "../../clean-sheet/AdminConsole";
import { PageNotFound, SessionExpiredRecovery } from "../../clean-sheet/RecoveryStates";
import { sessionEndedStore, watchSessionEnd, type Mode } from "./api";
import { RunReadOnly } from "./RunReadOnly";
import { canStartRun, PreviewReport } from "./startAction";
import { readAccount } from "./account";
import { useGlobalPaletteItems } from "./paletteBridge";
import {
  AccountSettings,
  Coverage,
  HelpPage,
  IqAdmin,
  IqChat,
  IqMemory,
  ReportLibrary,
  ReportReader,
  RunActivity,
  RunProgress,
  SignalLive,
  StartRun,
  routeOf,
  type Route,
} from "./connectedRoutes";

export { preloadPage } from "./connectedRoutes";

/** `bleed`: the page is drawn edge to edge, so the loading state takes the padding the shell left out. */
function LoadingPage({ bleed = false }: { bleed?: boolean }) {
  return (
    <div
      role="status"
      aria-label="Loading this page"
      className={`mx-auto mt-6 grid w-full max-w-[96rem] gap-6${bleed ? " px-4 sm:px-8" : ""}`}
    >
      <Skeleton lines={2} />
      <div className="grid gap-4 lg:grid-cols-2">
        {[0, 1].map((key) => (
          <div key={key} className="rounded-ds-lg border border-border-subtle p-8">
            <Skeleton lines={5} />
          </div>
        ))}
      </div>
    </div>
  );
}

type Section = { area: Area; href: string; label?: string };

const LIBRARY: Section = { area: "library", href: "/" };
const COVERAGE: Section = { area: "coverage", href: "/coverage" };
const RUNS: Section = { area: "run", href: "/runs" };
const SIGNAL: Section = { area: "signal", href: "/signal" };
const IQ: Section = { area: "iq", href: "/iq" };
const ADMIN: Section = { area: "admin", href: "/admin" };

/** Help and account information are available in every connected mode. */
function sectionsFor(signal: boolean, admin: boolean, iq: boolean): Section[] {
  const sections = [COVERAGE, LIBRARY, RUNS];
  if (signal) sections.push(SIGNAL);
  if (iq) sections.push(IQ);
  return [...sections, ...UTILITY_AREAS, ...(admin ? [ADMIN] : [])];
}

const START_ACTION = { href: "/start", label: "Start run" };

function assign(path: string) {
  window.location.assign(path);
}

/**
 * The page region once a data request has answered 401 under sign-in. Local work-PC mode has no
 * sign-in page, so the service's 401 says so (`mode: "local"`) and the card offers Reload.
 */
function SessionEnded() {
  // Subscribed, so learning `mode: "local"` from the 401 body redraws a card already drawn.
  const local = useSyncExternalStore(
    sessionEndedStore.subscribe,
    sessionEndedStore.local,
    sessionEndedStore.local,
  );
  return <SessionExpiredRecovery local={local} />;
}

const isIqRoute = (kind: Route["kind"]) =>
  kind === "iq" || kind === "iq-session" || kind === "iq-memory" || kind === "iq-admin";

function areaOf(route: Route): Area | null {
  if (route.kind === "workspace" || route.kind === "landing" || route.kind === "missing")
    return null;
  if (
    route.kind === "signal" ||
    route.kind === "coverage" ||
    route.kind === "settings" ||
    route.kind === "help" ||
    route.kind === "admin"
  )
    return route.kind;
  if (isIqRoute(route.kind)) return "iq";
  return route.kind === "start" || route.kind === "run-list" || route.kind === "run"
    ? "run"
    : "library";
}

function routeTitle(route: Route) {
  if (route.kind === "help") return "Help";
  if (route.kind === "settings") return "Account & settings";
  if (route.kind === "workspace") return "Workspace";
  if (route.kind === "landing") return "Platform overview";
  if (route.kind === "admin") return "Admin console";
  if (route.kind === "start") return "Start a run";
  if (route.kind === "run-list") return "Run activity";
  if (route.kind === "run") return "Run progress";
  if (route.kind === "report") return "Credit report";
  if (route.kind === "signal") return "Signal";
  if (route.kind === "iq" || route.kind === "iq-session") return "IQ";
  if (route.kind === "iq-memory") return "IQ Memory";
  if (route.kind === "iq-admin") return "IQ administration";
  if (route.kind === "coverage") return "Coverage";
  if (route.kind === "missing") return "Page not found";
  return "Library";
}

function isAdminRoute(route: Route): boolean {
  return route.kind === "admin" || isIqRoute(route.kind);
}

function CurrentPage({
  route,
  prior,
  draftIssuer,
  startKey,
  mode,
  readOnly,
  bleed,
  navigate,
  signIn,
  signedIn,
  signal,
  admin,
  adminPending,
}: {
  route: Route;
  prior: string | null;
  draftIssuer: string | null;
  startKey: string;
  mode: Mode;
  readOnly: boolean;
  bleed: boolean;
  navigate: (path: string) => void;
  signIn: boolean;
  signedIn: boolean;
  signal: boolean;
  admin: boolean;
  adminPending: boolean;
}) {
  if (isAdminRoute(route) && adminPending) return <LoadingPage bleed={bleed} />;
  if (route.kind === "settings")
    return (
      <AccountSettings
        signIn={signIn && mode === "live" && !readOnly}
        readOnly={readOnly}
        signal={route.signal}
      />
    );
  if (route.kind === "help") return <HelpPage signal={route.signal} readOnly={readOnly} />;
  if (route.kind === "workspace") return <Workspace signal={route.signal} admin={admin} />;
  if (route.kind === "landing") return <LandingPage readOnly={readOnly} signal={signal} />;
  if (route.kind === "admin")
    return <AdminConsole mode={mode} readOnly={readOnly} signIn={signedIn} signal={signal} />;
  if (route.kind === "library") return <ReportLibrary readOnly={readOnly} />;
  if (route.kind === "coverage") return <Coverage readOnly={readOnly} />;
  if (readOnly && route.kind === "run-list") return <RunReadOnly title="Run activity" />;
  if (readOnly && route.kind === "run") return <RunReadOnly title="Run progress" />;
  if (readOnly && route.kind === "start") return <RunReadOnly title="Start run" />;
  if (route.kind === "start")
    return (
      <StartRun
        key={startKey}
        mode={mode}
        navigate={navigate}
        from={prior ?? undefined}
        initialIssuer={draftIssuer ?? undefined}
        signIn={signIn}
      />
    );
  if (route.kind === "run-list") return <RunActivity mode={mode} />;
  if (route.kind === "run") return <RunProgress key={route.id} id={route.id} mode={mode} />;
  if (route.kind === "report") return <ReportReader key={route.id} id={route.id} mode={mode} />;
  if (readOnly && isIqRoute(route.kind)) {
    const missing = <PageNotFound readOnly={readOnly} />;
    return bleed ? <div className="p-6">{missing}</div> : missing;
  }
  if (route.kind === "iq-memory") return <IqMemory readOnly={readOnly} />;
  if (route.kind === "iq" || route.kind === "iq-session")
    return (
      <IqChat
        sessionId={route.kind === "iq-session" ? route.id : undefined}
        readOnly={readOnly}
        navigate={navigate}
      />
    );
  if (route.kind === "iq-admin") {
    if (readOnly || (signedIn && !admin)) return <PageNotFound readOnly={readOnly} />;
    return <IqAdmin readOnly={readOnly} />;
  }
  if (route.kind === "signal") return <SignalLive />;
  return <PageNotFound readOnly={readOnly} />;
}

/**
 * The one Admin rule: the rail's Admin link, the Workspace Admin card and the /admin page all
 * read it. `loading` and a failed or refused profile read never reach `admin` (fail closed);
 * `off` is sign-in off, where the rail shows no Admin link and /admin opens as before.
 */
type AdminAccess = "off" | "loading" | "admin" | "other";

function useAdminAccess(signedIn: boolean, revision: number): AdminAccess {
  const [verdict, setVerdict] = useState<{ revision: number; admin: boolean } | null>(null);
  useEffect(() => {
    if (!signedIn) return;
    const controller = new AbortController();
    void readAccount(controller.signal).then(
      (account) => {
        if (controller.signal.aborted) return;
        if (account) sessionEndedStore.reset(); // a valid session again: drop the ended notice
        setVerdict({ revision, admin: account?.profile_type === "admin" });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        console.warn("Could not verify the profile for Admin navigation", error);
        setVerdict({ revision, admin: false });
      },
    );
    return () => {
      controller.abort();
    };
  }, [signedIn, revision]);
  if (!signedIn) return "off";
  // A non-admin verdict stands while a new revision's read settles (no flash, no remount: showing
  // less is safe). An admin verdict does not: the profile may have been downgraded, so it is
  // "loading" until the re-read settles. A failed read is "other" (fail closed).
  if (!verdict || (verdict.admin && verdict.revision !== revision)) return "loading";
  return verdict.admin ? "admin" : "other";
}

export function ConnectedApp({
  path,
  search = window.location.search,
  mode,
  readOnly = false,
  signal = false,
  signIn = false,
  navigate = assign,
}: {
  path: string;
  search?: string;
  mode: Mode;
  readOnly?: boolean;
  /** The server hosts Signal for this app: the page carries the hosted-Signal meta. */
  signal?: boolean;
  /** The server sets this only for a connected app backed by the configured sign-in runtime. */
  signIn?: boolean;
  navigate?: (path: string) => void;
}) {
  const signedIn = signIn && mode === "live" && !readOnly;
  const hasSignal = signal && mode === "live" && !readOnly;
  const sessionEnded = useSyncExternalStore(
    sessionEndedStore.subscribe,
    sessionEndedStore.snapshot,
  );
  // A page showing a retained test preview says so; the bar's action follows the pages' condition.
  const [preview, setPreview] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [accountRestores, setAccountRestores] = useState(0);
  const [prevPath, setPrevPath] = useState(path);
  const [spaPath, setSpaPath] = useState<string | null>(null);
  if (prevPath !== path) {
    setPrevPath(path);
    setSpaPath(null);
  }
  const adminAccess = useAdminAccess(signedIn, accountRestores);
  const admin = adminAccess === "admin";
  const spaUrl = spaPath === null ? null : new URL(spaPath, window.location.origin);
  const routed = routeOf(spaUrl?.pathname ?? path, hasSignal, signedIn);
  // With sign-in on, /admin and IQ routes are page-not-found for any non-Admin profile.
  const isAdminOnly = isAdminRoute(routed);
  const route: Route = isAdminOnly && adminAccess === "other" ? { kind: "missing" } : routed;
  const navigateIq =
    navigate === assign
      ? (nextPath: string) => {
          window.history.pushState(null, "", nextPath);
          setSpaPath(nextPath);
        }
      : navigate;
  const params = new URLSearchParams(spaUrl?.search ?? search);
  const prior = params.get("from");
  const draftIssuer = params.get("issuer");
  const startKey = JSON.stringify([prior, draftIssuer, params.get("draft"), params.get("purpose")]);
  // While the profile read is pending /admin shows the loading page, so it takes no console title.
  const title = isAdminOnly && adminAccess === "loading" ? "Loading" : routeTitle(route);
  useEffect(() => {
    if (spaPath === null) return;
    const onPopState = () => {
      setSpaPath(window.location.pathname + window.location.search);
    };
    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
    };
  }, [spaPath]);
  useLayoutEffect(watchSessionEnd, []);
  useEffect(() => {
    const onPageShow = (event: PageTransitionEvent) => {
      if (!signedIn || !event.persisted) return;
      setAccountRestores((value) => value + 1);
    };
    window.addEventListener("pageshow", onPageShow);
    return () => {
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [signedIn]);
  // A layout effect runs before the report page's own title effect in the same commit, so the
  // generic title shows while the page loads and never overwrites the page's title.
  useLayoutEffect(() => {
    document.title = `${title} — Credit OS`;
  }, [title]);
  // The Signal screens fill the page region edge to edge, as they do in the design reference.
  const bleed = route.kind === "signal" || route.kind === "iq" || route.kind === "iq-session";
  const { items: globalItems, notice: paletteNotice } = useGlobalPaletteItems({
    open: paletteOpen && !(signedIn && sessionEnded),
    routeKind: route.kind,
    readOnly,
    preview: preview || mode === "synthetic",
    hasSignal,
  });
  const iq = !readOnly && (admin || adminAccess === "off");
  const sections = useMemo(() => sectionsFor(hasSignal, admin, iq), [hasSignal, admin, iq]);
  const quickItems = useMemo<PaletteDestination[]>(
    () => [
      {
        id: "nav-landing",
        label: "Platform overview",
        href: "/landing",
        group: "Destinations",
        detail: readOnly ? "Published reports and Coverage" : "Published reports and run counts",
      },
      ...(signedIn
        ? [
            {
              id: "nav-workspace",
              label: "Workspace",
              href: "/workspace",
              group: "Destinations" as const,
              detail: "Desk status and destinations",
            },
          ]
        : []),
      ...globalItems,
    ],
    [readOnly, signedIn, globalItems],
  );
  return (
    <CleanShell
      current={areaOf(route)}
      bleed={bleed}
      sections={sections}
      symbol="/symbol.svg"
      quickItems={quickItems}
      paletteNotice={paletteNotice}
      onPaletteOpenChange={setPaletteOpen}
      headerExtra={
        !readOnly ? (
          <NotificationsBell readOnly={readOnly} signal={hasSignal} watch={signedIn} />
        ) : undefined
      }
      account={signedIn ? <AccountControl key={accountRestores} /> : undefined}
      // Screen map, "On every screen": Start run is the bar's primary action, except on itself.
      action={
        route.kind === "start" ||
        route.kind === "workspace" ||
        (signedIn && sessionEnded) ||
        !canStartRun(readOnly, preview)
          ? undefined
          : START_ACTION
      }
    >
      <PreviewReport value={setPreview}>
        {signedIn && sessionEnded ? (
          <SessionEnded />
        ) : (
          <Suspense fallback={<LoadingPage bleed={bleed} />}>
            <CurrentPage
              route={route}
              prior={prior}
              draftIssuer={draftIssuer}
              startKey={startKey}
              mode={mode}
              readOnly={readOnly}
              bleed={bleed}
              navigate={isIqRoute(route.kind) ? navigateIq : navigate}
              signIn={signIn}
              signedIn={signedIn}
              signal={hasSignal}
              admin={admin}
              adminPending={adminAccess === "loading"}
            />
          </Suspense>
        )}
      </PreviewReport>
    </CleanShell>
  );
}
