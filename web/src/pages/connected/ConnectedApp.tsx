import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useState,
  useSyncExternalStore,
  type ComponentType,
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
import { LIBRARY_ADDRESS, snapshotAddress, trackAhead } from "./ahead";
import { COVERAGE_META_ADDRESS } from "./workbench/workbenchApi";
import { sessionEndedStore, watchSessionEnd, type Mode } from "./api";
import { RunReadOnly } from "./RunReadOnly";
import { canStartRun, PreviewReport } from "./startAction";
import { readAccount } from "./account";
import { CostRolePending, CostVisibility } from "./costVisibility";
import { useGlobalPaletteItems } from "./paletteBridge";

type PageFile<P> = { default: ComponentType<P> };

/**
 * A page kept in its own file, asked for once. Asked for ahead and already answered when first
 * drawn, it is drawn in that drawing, or fails in it, with no loading state between; React keeps a
 * loading state it has shown on screen for 300 ms however soon the file arrives. Drawn before the
 * answer, it waits on that same request as any lazy page does.
 */
function page<P extends object>(load: () => Promise<ComponentType<P>>) {
  type Answer = (file: (file: PageFile<P>) => void, failed: (failure: unknown) => void) => void;
  let asked: Promise<PageFile<P>> | undefined;
  let answered: Promise<PageFile<P>> | undefined;
  // React draws an answer already given only when `then` answers as it is called.
  const answer = (then: Answer) => {
    answered = { then } as unknown as Promise<PageFile<P>>;
  };
  const ask = () => {
    if (asked) return asked;
    asked = load().then((component) => ({ default: component }));
    asked.then(
      (file) => {
        answer((loaded) => {
          loaded(file);
        });
      },
      (failure: unknown) => {
        answer((_, failed) => {
          failed(failure);
        });
      },
    );
    return asked;
  };
  return Object.assign(
    lazy(() => answered ?? ask()),
    { ask },
  );
}

const ReportLibrary = page(() => import("./LibraryIndex").then((file) => file.ReportLibrary));
const AccountSettings = page(() =>
  import("./AccountSettings").then((file) => file.AccountSettings),
);
const HelpPage = page(() => import("./HelpPage").then((file) => file.HelpPage));
const Coverage = page(() => import("./Coverage").then((file) => file.Coverage));
const ReportReader = page(() => import("./ReportLibrary").then((file) => file.ReportReader));
const RunActivity = page(() => import("./RunActivity").then((file) => file.RunActivity));
const RunProgress = page(() => import("./RunProgress").then((file) => file.RunProgress));
const StartRun = page(() => import("./StartRun").then((file) => file.StartRun));
const SignalLive = page(() => import("../signal/live/SignalLive").then((file) => file.SignalLive));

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
const ADMIN: Section = { area: "admin", href: "/admin" };

/** Help and account information are available in every connected mode. */
function sectionsFor(signal: boolean, admin: boolean): Section[] {
  const sections = [COVERAGE, LIBRARY, RUNS];
  if (signal) sections.push(SIGNAL);
  return [...sections, ...UTILITY_AREAS, ...(admin ? [ADMIN] : [])];
}

const START_ACTION = { href: "/start", label: "Start run" };

function assign(path: string) {
  window.location.assign(path);
}

function reportFolder(path: string) {
  const segment = /^\/report\/([^/]+)\/?$/.exec(path)?.[1];
  if (!segment) return null;
  try {
    const folder = decodeURIComponent(segment);
    return !/[^\p{Letter}\p{Number}_. -]/u.test(folder) && folder !== "." && folder !== ".."
      ? folder
      : null;
  } catch {
    return null;
  }
}

const RUN = /^\/run\/([a-zA-Z0-9][a-zA-Z0-9_.-]{0,79})\/?$/;

type Route =
  | { kind: "workspace" | "settings" | "help"; signal: boolean }
  | { kind: "landing" }
  | { kind: "admin" }
  | { kind: "library" }
  | { kind: "coverage" }
  | { kind: "run-list" }
  | { kind: "run"; id: string }
  | { kind: "report"; id: string }
  | { kind: "start" }
  | { kind: "signal" }
  | { kind: "missing" };

/** `signal`: the server hosts Signal and this is not a read-only preview; without it /signal is no page. */
function routeOf(path: string, signal: boolean, signedIn = false): Route {
  if (signedIn && (path === "/workspace" || path === "/workspace/"))
    return { kind: "workspace", signal };
  if (path === "/landing" || path === "/landing/") return { kind: "landing" };
  if (path === "/admin" || path === "/admin/") return { kind: "admin" };
  if (path === "/settings" || path === "/settings/") return { kind: "settings", signal };
  if (path === "/help" || path === "/help/") return { kind: "help", signal };
  if (path === "/" || path === "/index.html") return { kind: "library" };
  if (path === "/coverage" || path === "/coverage/") return { kind: "coverage" };
  if (path === "/runs" || path === "/runs/") return { kind: "run-list" };
  if (path === "/start" || path === "/start/") return { kind: "start" };
  if (signal && (path === "/signal" || path === "/signal/")) return { kind: "signal" };
  const run = RUN.exec(path)?.[1];
  if (run) return { kind: "run", id: run };
  const report = reportFolder(path);
  return report ? { kind: "report", id: report } : { kind: "missing" };
}

function preloadWithData(chunk: { ask: () => Promise<unknown> }, address: string) {
  const drop = trackAhead(address);
  return chunk.ask().then(
    () => undefined,
    () => {
      drop();
    },
  );
}

/**
 * Ask for the file that draws this route. For the library, reports, and coverage, start their
 * first data request in parallel with loading the page file, evicting it if the chunk fails.
 */
export function preloadPage(path: string, readOnly: boolean, signal = false): Promise<unknown> {
  watchSessionEnd(); // before the first page read below, so a 401 on it is noticed
  const route = routeOf(path, signal && !readOnly);
  const unloaded = () => undefined;
  if (route.kind === "library") return preloadWithData(ReportLibrary, LIBRARY_ADDRESS);
  if (route.kind === "report") return preloadWithData(ReportReader, snapshotAddress(route.id));
  if (route.kind === "coverage") return preloadWithData(Coverage, COVERAGE_META_ADDRESS);
  if (route.kind === "settings") return AccountSettings.ask().catch(unloaded);
  if (route.kind === "help") return HelpPage.ask().catch(unloaded);
  if (readOnly) return Promise.resolve();
  if (route.kind === "start") return StartRun.ask().catch(unloaded);
  if (route.kind === "run-list") return RunActivity.ask().catch(unloaded);
  if (route.kind === "run") return RunProgress.ask().catch(unloaded);
  if (route.kind === "signal") return SignalLive.ask().catch(unloaded);
  return Promise.resolve();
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
  if (route.kind === "coverage") return "Coverage";
  if (route.kind === "missing") return "Page not found";
  return "Library";
}

function CurrentPage({
  route,
  prior,
  draftIssuer,
  mode,
  readOnly,
  navigate,
  signalProfileRevision,
  signIn,
  signedIn,
  signal,
  admin,
  adminPending,
}: {
  route: Route;
  prior: string | null;
  draftIssuer: string | null;
  mode: Mode;
  readOnly: boolean;
  navigate: (path: string) => void;
  signalProfileRevision: number;
  signIn: boolean;
  signedIn: boolean;
  signal: boolean;
  admin: boolean;
  adminPending: boolean;
}) {
  if (route.kind === "admin" && adminPending) return <LoadingPage />;
  if (route.kind === "settings")
    return (
      <AccountSettings
        signIn={signIn && mode === "live" && !readOnly}
        readOnly={readOnly}
        signal={route.signal}
        profileRevision={signalProfileRevision}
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
        key={`${prior ?? ""}:${draftIssuer ?? ""}`}
        mode={mode}
        navigate={navigate}
        from={prior ?? undefined}
        initialIssuer={draftIssuer ?? undefined}
        signIn={signIn}
        profileRevision={signalProfileRevision}
      />
    );
  if (route.kind === "run-list") return <RunActivity mode={mode} />;
  // Only an Admin (or sign-in off) is shown a run's cap and spend (spec 6.3, C1).
  const showCosts = !signedIn || admin;
  if (route.kind === "run")
    return (
      <CostVisibility.Provider value={showCosts}>
        <CostRolePending.Provider value={adminPending}>
          <RunProgress key={route.id} id={route.id} mode={mode} />
        </CostRolePending.Provider>
      </CostVisibility.Provider>
    );
  if (route.kind === "report")
    return (
      <CostVisibility.Provider value={showCosts}>
        <ReportReader key={route.id} id={route.id} mode={mode} />
      </CostVisibility.Provider>
    );
  if (route.kind === "signal") return <SignalLive profileRevision={signalProfileRevision} />;
  return <PageNotFound readOnly={readOnly} />;
}

/**
 * The one Admin rule: the rail's Admin link, the Workspace Admin card and the /admin page all
 * read it. `loading` and a failed or refused profile read never reach `admin` (fail closed);
 * `off` is sign-in off, where the rail shows no Admin link and /admin opens as before.
 */
type AdminAccess = "off" | "loading" | "admin" | "other";

function useAdminAccess(signedIn: boolean, revision: string): AdminAccess {
  const [verdict, setVerdict] = useState<{ revision: string; admin: boolean } | null>(null);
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
  const [signalProfileRevision, setSignalProfileRevision] = useState(0);
  const [accountRestores, setAccountRestores] = useState(0);
  const adminAccess = useAdminAccess(
    signedIn,
    `${String(signalProfileRevision)}:${String(accountRestores)}`,
  );
  const admin = adminAccess === "admin";
  const routed = routeOf(path, hasSignal, signedIn);
  // With sign-in on, /admin is the app's page-not-found state for any profile that is not Admin.
  const route: Route =
    routed.kind === "admin" && adminAccess === "other" ? { kind: "missing" } : routed;
  const params = new URLSearchParams(search);
  const prior = params.get("from");
  const draftIssuer = params.get("issuer");
  // While the profile read is pending /admin shows the loading page, so it takes no console title.
  const title = route.kind === "admin" && adminAccess === "loading" ? "Loading" : routeTitle(route);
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
  const bleed = route.kind === "signal";
  const { items: globalItems, notice: paletteNotice } = useGlobalPaletteItems({
    open: paletteOpen && !(signedIn && sessionEnded),
    routeKind: route.kind,
    readOnly,
    preview: preview || mode === "synthetic",
    hasSignal,
  });
  const quickItems: PaletteDestination[] = [
    {
      id: "nav-landing",
      label: "Platform overview",
      href: "/landing",
      group: "Destinations",
      detail: "Workspace readiness & modules",
    },
    ...(signedIn
      ? [
          {
            id: "nav-workspace",
            label: "Workspace",
            href: "/workspace",
            group: "Destinations" as const,
            detail: "Executive desk home",
          },
        ]
      : []),
    ...globalItems,
  ];
  return (
    <CleanShell
      current={areaOf(route)}
      bleed={bleed}
      sections={sectionsFor(hasSignal, admin)}
      symbol="/symbol.svg"
      quickItems={quickItems}
      paletteNotice={paletteNotice}
      onPaletteOpenChange={setPaletteOpen}
      headerExtra={
        !readOnly ? (
          <NotificationsBell readOnly={readOnly} signal={hasSignal} watch={signedIn} />
        ) : undefined
      }
      account={
        signedIn ? (
          <AccountControl
            key={accountRestores}
            onProfileUpdated={() => {
              setSignalProfileRevision((value) => value + 1);
            }}
          />
        ) : undefined
      }
      // Screen map, "On every screen": Start run is the bar's primary action, except on itself.
      action={
        route.kind === "start" || route.kind === "workspace" || !canStartRun(readOnly, preview)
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
              mode={mode}
              readOnly={readOnly}
              navigate={navigate}
              signalProfileRevision={signalProfileRevision}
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
