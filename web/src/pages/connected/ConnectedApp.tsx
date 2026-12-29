import {
  Suspense,
  useContext,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { UTILITY_AREAS } from "../../shell/utilityAreas";
import { setKeepQueueActor } from "../iq/modes/keepQueue";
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
import { hasIqAccess, readAccountState } from "./account";
import type { Account, AdminAccess } from "./account";
import { useGlobalPaletteItems } from "./paletteBridge";
import {
  AccountSettings,
  Coverage,
  DomainApis,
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
  canOpenIqMemory,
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

function isAdminOnlyRoute(route: Route): boolean {
  return route.kind === "admin" || route.kind === "iq-admin";
}

function isIqUserRoute(route: Route): boolean {
  return route.kind === "iq" || route.kind === "iq-session";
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
  if (isIqUserRoute(route) || route.kind === "iq-admin" || route.kind === "iq-memory") return "iq";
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
  if (route.kind === "iq" || route.kind === "iq-session") return "Research Notes";
  if (route.kind === "iq-memory") return "IQ Memory";
  if (route.kind === "iq-admin") return "IQ administration";
  if (route.kind === "coverage") return "Coverage";
  if (route.kind === "missing") return "Page not found";
  return "Library";
}

function CurrentPage({
  route,
  selectionRef,
  search,
  navigationNonce,
  prior,
  draftIssuer,
  startKey,
  mode,
  readOnly,
  bleed,
  navigate,
  signIn,
  signedIn,
  viewerAccount,
  signal,
  admin,
  accessPending,
}: {
  route: Route;
  selectionRef?: string;
  search: string;
  navigationNonce: number;
  prior: string | null;
  draftIssuer: string | null;
  startKey: string;
  mode: Mode;
  readOnly: boolean;
  bleed: boolean;
  navigate: (path: string) => void;
  signIn: boolean;
  signedIn: boolean;
  viewerAccount: Account | null;
  signal: boolean;
  admin: boolean;
  accessPending: boolean;
}) {
  if (accessPending) return <LoadingPage bleed={bleed} />;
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
    return (
      <AdminConsole
        mode={mode}
        readOnly={readOnly}
        signIn={signedIn}
        signal={signal}
        tab={route.tab}
        onTabChange={(tab) => {
          navigate(tab === "overview" ? "/admin" : `/admin/${tab}`);
        }}
      />
    );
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
  if (route.kind === "iq-memory") return <IqMemory readOnly={readOnly} />;
  if (route.kind === "iq" || route.kind === "iq-session")
    return (
      <IqChat
        sessionId={route.kind === "iq-session" ? route.id : undefined}
        selectionRef={selectionRef}
        search={search}
        navigationNonce={navigationNonce}
        readOnly={readOnly}
        viewerId={viewerAccount?.id}
        viewerAccount={viewerAccount ?? undefined}
        navigate={navigate}
      />
    );
  if (route.kind === "iq-admin") return <IqAdmin readOnly={readOnly} />;
  if (route.kind === "signal") return <SignalLive />;
  return <PageNotFound readOnly={readOnly} />;
}

function useRouteAccount(
  signedIn: boolean,
  revision: number,
  local: boolean,
  acceptActor: (id: number | null) => void,
) {
  const [verdict, setVerdict] = useState<{ revision: number; account: Account | null } | null>(
    null,
  );
  const [profileCheck, setProfileCheck] = useState<"pending" | "verified" | "unavailable">(
    "pending",
  );
  const verdictRef = useRef<typeof verdict>(null);
  const pending = useRef<AbortController | null>(null);
  if (!signedIn && !local && verdict !== null) {
    setVerdict(null);
    setProfileCheck("pending");
  }
  const updateVerdict = useCallback((next: typeof verdict) => {
    verdictRef.current = next;
    setVerdict(next);
  }, []);
  const refreshAccount = useCallback(
    (fresh = false) => {
      if ((!signedIn && !local) || (pending.current && !fresh)) return Promise.resolve(undefined);
      pending.current?.abort();
      const controller = new AbortController();
      pending.current = controller;
      if (verdictRef.current === null) setProfileCheck("pending");
      const wasEnded = sessionEndedStore.snapshot();
      return readAccountState(controller.signal)
        .catch((error: unknown) => {
          if (!controller.signal.aborted)
            console.warn("Could not verify the profile for protected navigation", error);
          return { kind: "unavailable" } as const;
        })
        .then((result) => {
          if (controller.signal.aborted || (!wasEnded && sessionEndedStore.snapshot())) return;
          if (result.kind === "unavailable") {
            // A failed refresh can retain only the verdict for this revision.
            if (verdictRef.current?.revision !== revision) {
              setProfileCheck("unavailable");
              if (signedIn) acceptActor(null);
              updateVerdict({ revision, account: null });
            }
            return { kind: result.kind, account: null };
          }
          setProfileCheck("verified");
          const found = result.kind === "authenticated" ? result.account : null;
          const account = signedIn || found?.local ? found : null;
          acceptActor(account?.id ?? null);
          updateVerdict({ revision, account });
          if (account) sessionEndedStore.reset();
          return { kind: result.kind, account };
        })
        .finally(() => {
          if (pending.current === controller) pending.current = null;
        });
    },
    [acceptActor, signedIn, local, revision, updateVerdict],
  );
  useLayoutEffect(() => {
    if (!signedIn && !local) verdictRef.current = null;
    return () => {
      pending.current?.abort();
      pending.current = null;
    };
  }, [signedIn, local, refreshAccount]);
  useEffect(() => {
    void refreshAccount();
  }, [refreshAccount]);
  const account = verdict?.account ?? null;
  const access: AdminAccess = !signedIn
    ? "off"
    : !verdict
      ? "loading"
      : account?.profile_type === "admin"
        ? "admin"
        : "other";
  const iqAccess = hasIqAccess(account, access);
  const restoring = signedIn && verdict?.revision !== revision;
  return {
    account,
    // A back/forward cache restore rechecks protected access before showing the page.
    adminAccess: access === "admin" && restoring ? "loading" : access,
    iqAccess: iqAccess && !restoring,
    iqPending: access === "loading" || (iqAccess && restoring),
    profileCheck: restoring ? "pending" : profileCheck,
    refreshAccount,
  };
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
  const domainApis = useContext(DomainApis);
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
  const [navigationNonce, setNavigationNonce] = useState(0);
  const [shellAccount, setShellAccount] = useState<{ id: number | null; epoch: number }>({
    id: null,
    epoch: 0,
  });
  const knownActorId = useRef<number | null>(null);
  if (prevPath !== path) {
    setPrevPath(path);
    setSpaPath(null);
  }
  const acceptActor = useCallback((id: number | null) => {
    const previous = knownActorId.current;
    if (previous === id) return;
    knownActorId.current = id;
    setKeepQueueActor(id);
    if (previous !== null) setPaletteOpen(false);
    setShellAccount(({ epoch }) => ({ id, epoch: previous === null ? epoch : epoch + 1 }));
  }, []);
  useLayoutEffect(() => {
    return () => {
      if (knownActorId.current !== null) setKeepQueueActor(null);
      knownActorId.current = null;
    };
  }, []);
  useLayoutEffect(() => {
    if (sessionEnded) acceptActor(null);
  }, [sessionEnded, acceptActor]);
  const spaUrl = spaPath === null ? null : new URL(spaPath, window.location.origin);
  const routed = routeOf(spaUrl?.pathname ?? path, hasSignal, signedIn);
  const adminOnly = isAdminOnlyRoute(routed);
  const iqUser = isIqUserRoute(routed);
  const iqMemory = routed.kind === "iq-memory";
  const local = !signIn && mode === "live" && !readOnly && (iqUser || iqMemory);
  const { account, adminAccess, iqAccess, iqPending, profileCheck, refreshAccount } =
    useRouteAccount(signedIn, accountRestores, local, acceptActor);
  const admin = adminAccess === "admin";
  const iq = !readOnly && iqAccess;
  const accessPending =
    (adminOnly && adminAccess === "loading") ||
    (iqUser && (iqPending || (local && !account && shellAccount.id !== null))) ||
    (iqMemory && (signedIn || local) && profileCheck === "pending");
  const canOpenAdmin = admin || (!readOnly && adminAccess === "off");
  const canOpenMemory = !readOnly && profileCheck === "verified" && canOpenIqMemory(account);
  const accessDenied =
    (adminOnly && !canOpenAdmin) || (iqUser && !iq) || (iqMemory && !canOpenMemory);
  const route: Route = !accessPending && accessDenied ? { kind: "missing" } : routed;
  const navigateInApp = useCallback((nextPath: string) => {
    window.history.pushState(null, "", nextPath);
    setSpaPath(nextPath);
    setNavigationNonce((nonce) => nonce + 1);
  }, []);
  const goToDraft = navigate === assign ? navigateInApp : navigate;
  const navigateVerifiedDraft = useCallback(
    (nextPath: string) => {
      void refreshAccount(true).then((result) => {
        if (result?.kind === "authenticated" && result.account) goToDraft(nextPath);
      });
    },
    [goToDraft, refreshAccount],
  );
  const onPaletteOpenChange = useCallback(
    (open: boolean) => {
      setPaletteOpen(open);
      if (open) void refreshAccount();
    },
    [refreshAccount],
  );
  const pageNavigate =
    navigate === assign && (route.kind === "admin" || isIqUserRoute(route))
      ? navigateInApp
      : navigate;
  const routeSearch = spaUrl?.search ?? search;
  const params = new URLSearchParams(routeSearch);
  const prior = params.get("from");
  const draftIssuer = params.get("issuer");
  const startKey = JSON.stringify([prior, draftIssuer, params.get("draft"), params.get("purpose")]);
  const title = accessPending ? "Loading" : routeTitle(route);
  const tracksHistory = (!accessPending && route.kind === "admin") || spaPath !== null;
  useEffect(() => {
    if (!tracksHistory) return;
    const onPopState = () => {
      setSpaPath(window.location.pathname + window.location.search + window.location.hash);
      setNavigationNonce((nonce) => nonce + 1);
    };
    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener("popstate", onPopState);
    };
  }, [tracksHistory]);
  useLayoutEffect(watchSessionEnd, []);
  useEffect(() => {
    if (!signedIn && !local) return;
    const onFocus = () => {
      void refreshAccount();
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") onFocus();
    };
    const onPageShow = (event: PageTransitionEvent) => {
      if (signedIn && event.persisted) setAccountRestores((value) => value + 1);
      else onFocus();
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [signedIn, local, refreshAccount]);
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
  const adminRail = !readOnly && admin;
  const sections = useMemo(() => sectionsFor(hasSignal, adminRail, iq), [hasSignal, adminRail, iq]);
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
      key={shellAccount.epoch}
      current={areaOf(route)}
      liveIq={mode === "live"}
      navigateDraft={signedIn || local ? navigateVerifiedDraft : goToDraft}
      bleed={bleed}
      sections={sections}
      symbol="/symbol.svg"
      quickItems={quickItems}
      paletteNotice={paletteNotice}
      onPaletteOpenChange={onPaletteOpenChange}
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
          <DomainApis value={domainApis}>
            <Suspense fallback={<LoadingPage bleed={bleed} />}>
              <CurrentPage
                route={route}
                selectionRef={params.get("selectionRef") ?? undefined}
                search={routeSearch}
                navigationNonce={navigationNonce}
                prior={prior}
                draftIssuer={draftIssuer}
                startKey={startKey}
                mode={mode}
                readOnly={readOnly}
                bleed={bleed}
                navigate={pageNavigate}
                signIn={signIn}
                signedIn={signedIn}
                viewerAccount={account}
                signal={hasSignal}
                admin={admin}
                accessPending={accessPending}
              />
            </Suspense>
          </DomainApis>
        )}
      </PreviewReport>
    </CleanShell>
  );
}
