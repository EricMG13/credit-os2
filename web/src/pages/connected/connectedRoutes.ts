import { getWorkspaceFlags } from "../iq/api";
import { LIBRARY_UNAVAILABLE } from "../iq/selectionAdapter";
import { useResource } from "./useResource";
import { createContext, createElement, lazy, type ComponentProps, type ComponentType } from "react";
import { LIBRARY_ADDRESS, snapshotAddress, trackAhead } from "./ahead";
import type { Account } from "./account";
import { watchSessionEnd } from "./api";
import { adminApi } from "./api/adminApi";
import { deliverablesApi } from "./api/deliverablesApi";
import { iqEvidenceApi } from "./api/iqEvidenceApi";
import { notesApi } from "./api/notesApi";
import { COVERAGE_META_ADDRESS, prepareCoverageMonitor } from "./workbench/workbenchApi";

const connectedDomainApi = { adminApi, deliverablesApi, notesApi, iqEvidenceApi } as const;
export const DomainApis = createContext(connectedDomainApi);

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

export const ReportLibrary = page(() =>
  import("./LibraryIndex").then((file) => file.ReportLibrary),
);
export const AccountSettings = page(() =>
  import("./AccountSettings").then((file) => file.AccountSettings),
);
export const HelpPage = page(() => import("./HelpPage").then((file) => file.HelpPage));
export const Coverage = page(() => import("./Coverage").then((file) => file.Coverage));
export const ReportReader = page(() => import("./ReportLibrary").then((file) => file.ReportReader));
export const RunActivity = page(() => import("./RunActivity").then((file) => file.RunActivity));
export const RunProgress = page(() => import("./RunProgress").then((file) => file.RunProgress));
export const StartRun = page(() => import("./StartRun").then((file) => file.StartRun));
const IqChatPage = page(() => import("../iq/IqChat").then((file) => file.IqChat));
type ResearchRouteProps = Omit<ComponentProps<typeof IqChatPage>, "flags" | "verifyAccount">;
function LiveResearchRoute(p: Omit<ResearchRouteProps, "iqNoteWritesEnabled">) {
  const flags = useResource(getWorkspaceFlags);
  if (flags.error)
    return createElement(
      "p",
      { role: "alert" },
      LIBRARY_UNAVAILABLE,
      " ",
      createElement(
        "button",
        { type: "button", className: "cs-util-btn", onClick: flags.retry },
        "Retry",
      ),
    );
  if (flags.value === undefined)
    return createElement("p", { role: "status" }, "Loading research workspace…");
  const wire = flags.value as { iqNoteWritesEnabled?: unknown } | null;
  return createElement(IqChatPage, {
    ...p,
    flags: flags.value,
    iqNoteWritesEnabled: wire?.iqNoteWritesEnabled === true,
    verifyAccount: true,
  });
}
function ResearchRoute(p: ResearchRouteProps) {
  return p.readOnly ? createElement(IqChatPage, p) : createElement(LiveResearchRoute, p);
}
export const IqChat = Object.assign(ResearchRoute, { ask: IqChatPage.ask });
export const IqMemory = page(() => import("../iq/Memory").then((file) => file.Memory));
export function canOpenIqMemory(account: Account | null): boolean {
  return account?.profile_type === "admin" || account?.local === true;
}
export const IqAdmin = page(() => import("../iq/IqAdmin").then((file) => file.IqAdmin));
export const SignalLive = page(() =>
  import("../signal/live/SignalLive").then((file) => file.SignalLive),
);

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
const IQ_HOME = /^\/(?:iq|research-notes)\/?$/;
const IQ_SESSION = /^\/(?:iq|research-notes)\/s\/([0-9a-f]{32})\/?$/;
const ADMIN = /^\/admin(?:\/([^/]+))?\/?$/;
const ADMIN_TABS = ["overview", "spend", "analytics", "users", "data", "maintenance"] as const;
export type AdminTab = (typeof ADMIN_TABS)[number];

export type Route =
  | { kind: "workspace" | "settings" | "help"; signal: boolean }
  | { kind: "landing" }
  | { kind: "admin"; tab: AdminTab }
  | { kind: "library" }
  | { kind: "coverage" }
  | { kind: "run-list" }
  | { kind: "run"; id: string }
  | { kind: "report"; id: string }
  | { kind: "start" }
  | { kind: "iq" }
  | { kind: "iq-session"; id: string }
  | { kind: "iq-memory" }
  | { kind: "iq-admin" }
  | { kind: "signal" }
  | { kind: "missing" };

/** `signal`: the server hosts Signal and this is not a read-only preview; without it /signal is no page. */
export function routeOf(path: string, signal: boolean, signedIn = false): Route {
  if (signedIn && (path === "/workspace" || path === "/workspace/"))
    return { kind: "workspace", signal };
  if (path === "/landing" || path === "/landing/") return { kind: "landing" };
  const admin = ADMIN.exec(path);
  if (admin) {
    const tab = ADMIN_TABS.find((candidate) => candidate === (admin[1] ?? "overview"));
    if (tab) return { kind: "admin", tab };
  }
  if (path === "/settings" || path === "/settings/") return { kind: "settings", signal };
  if (path === "/help" || path === "/help/") return { kind: "help", signal };
  if (path === "/" || path === "/index.html") return { kind: "library" };
  if (path === "/coverage" || path === "/coverage/") return { kind: "coverage" };
  if (path === "/runs" || path === "/runs/") return { kind: "run-list" };
  if (path === "/start" || path === "/start/") return { kind: "start" };
  if (IQ_HOME.test(path)) return { kind: "iq" };
  if (path === "/iq/memory" || path === "/iq/memory/") return { kind: "iq-memory" };
  if (path === "/iq/admin" || path === "/iq/admin/") return { kind: "iq-admin" };
  const iqSession = IQ_SESSION.exec(path)?.[1];
  if (iqSession) return { kind: "iq-session", id: iqSession };
  if (signal && (path === "/signal" || path === "/signal/")) return { kind: "signal" };
  const run = RUN.exec(path)?.[1];
  if (run) return { kind: "run", id: run };
  const report = reportFolder(path);
  return report ? { kind: "report", id: report } : { kind: "missing" };
}

function preloadWithData(chunk: { ask: () => Promise<unknown> }, drop: () => void) {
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
export function preloadPage(
  path: string,
  readOnly: boolean,
  signal = false,
  search = window.location.search,
): Promise<unknown> {
  watchSessionEnd(); // before the first page read below, so a 401 on it is noticed
  const route = routeOf(path, signal && !readOnly);
  const unloaded = () => undefined;
  if (route.kind === "library") return preloadWithData(ReportLibrary, trackAhead(LIBRARY_ADDRESS));
  if (route.kind === "report")
    return preloadWithData(ReportReader, trackAhead(snapshotAddress(route.id)));
  if (route.kind === "coverage")
    return preloadWithData(
      Coverage,
      search === "" ? prepareCoverageMonitor() : trackAhead(COVERAGE_META_ADDRESS),
    );
  if (route.kind === "settings") return AccountSettings.ask().catch(unloaded);
  if (route.kind === "help") return HelpPage.ask().catch(unloaded);
  if (readOnly) return Promise.resolve();
  if (route.kind === "start") return StartRun.ask().catch(unloaded);
  if (route.kind === "run-list") return RunActivity.ask().catch(unloaded);
  if (route.kind === "run") return RunProgress.ask().catch(unloaded);
  if (route.kind === "iq" || route.kind === "iq-session") return IqChat.ask().catch(unloaded);
  if (route.kind === "iq-memory") return IqMemory.ask().catch(unloaded);
  if (route.kind === "iq-admin") return IqAdmin.ask().catch(unloaded);
  if (route.kind === "signal") return SignalLive.ask().catch(unloaded);
  return Promise.resolve();
}
