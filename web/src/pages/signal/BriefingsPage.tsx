// Signal multi-horizon Briefings workspace: Pulse Discovery & Focused Research.
// Live-wired to /signal/api/briefings; displays an offline notice in sample scenes.
// Never renders a second MarketTable or ICE/FRED spread table (links to Feed instead).
import { useCallback, useEffect, useRef, useState } from "react";
import { Play, RefreshCw01, Share07 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { RequestError } from "../connected/api";
import { useSignalActions } from "./actions";
import { BriefingComposer, PRIVATE_SCOPES, PUBLIC_SCOPES, scopeLabel } from "./BriefingComposer";
import { RunDetailBody, RunStatusPill } from "./BriefingRunView";
import {
  getBriefing,
  listBriefings,
  runBriefing,
  shareBriefing,
  useBriefingErrorText,
  type BriefingDetail,
  type BriefingRecord,
} from "./briefingsApi";
import { FOCUS, LINK } from "./parts/classes";
import { PageTitle } from "./parts/PageTitle";
import { sceneHref } from "./SignalFrame";
import type { SignalScene } from "./slice";

export function BriefingsPage({ scene }: { scene: SignalScene }) {
  const actions = useSignalActions();
  const briefingErrorText = useBriefingErrorText();
  const live = actions !== null;
  const isAdmin = scene.snapshot.viewer.profileType === "admin";

  const [briefings, setBriefings] = useState<BriefingRecord[]>([]);
  const [loadingList, setLoadingList] = useState(live);
  const [listError, setListError] = useState<string | null>(null);
  const [listReload, setListReload] = useState(0);
  const listAbort = useRef<AbortController | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  const detailSeqRef = useRef(0);
  const [detail, setDetail] = useState<BriefingDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailReload, setDetailReload] = useState(0);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  const selectBriefing = useCallback((id: string | null) => {
    selectedIdRef.current = id;
    detailSeqRef.current++;
    setSelectedId(id);
    setDetail(null);
    setActionError(null);
    setLoadingDetail(id !== null);
  }, []);

  const refreshList = () => {
    listAbort.current?.abort();
    setLoadingList(true);
    setListError(null);
    setListReload((n) => n + 1);
  };

  const refreshPendingList = () => {
    if (listAbort.current !== null) refreshList();
  };

  const refreshDetail = () => {
    detailSeqRef.current++;
    setActionError(null);
    setLoadingDetail(true);
    setDetailReload((n) => n + 1);
  };

  useEffect(() => {
    if (!live) return;
    const controller = new AbortController();
    listAbort.current = controller;
    void listBriefings(controller.signal)
      .then((rows) => {
        if (controller.signal.aborted) return;
        setBriefings(rows);
        const current = selectedIdRef.current;
        const next = rows.some((row) => row.id === current) ? current : (rows[0]?.id ?? null);
        if (next !== current) selectBriefing(next);
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setListError(briefingErrorText(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          listAbort.current = null;
          setLoadingList(false);
        }
      });
    return () => {
      controller.abort();
    };
  }, [live, listReload, selectBriefing, briefingErrorText]);

  useEffect(() => {
    if (!live || selectedId === null) return;
    const controller = new AbortController();
    const seq = ++detailSeqRef.current;
    const isCurrent = () =>
      !controller.signal.aborted &&
      seq === detailSeqRef.current &&
      selectedIdRef.current === selectedId;
    void getBriefing(selectedId, controller.signal)
      .then((got) => {
        if (isCurrent()) {
          setDetail(got);
          setActionError(null);
        }
      })
      .catch((failure: unknown) => {
        if (isCurrent()) {
          setDetail(null);
          setActionError(briefingErrorText(failure));
        }
      })
      .finally(() => {
        if (isCurrent()) setLoadingDetail(false);
      });
    return () => {
      controller.abort();
    };
  }, [live, selectedId, detailReload, briefingErrorText]);

  const activeDetail = detail !== null && detail.id === selectedId ? detail : null;

  const handleActionFailure = (targetId: string, failure: unknown) => {
    const text = briefingErrorText(failure);
    if (selectedIdRef.current !== targetId) return;
    if (failure instanceof RequestError && failure.status === 404) {
      detailSeqRef.current++;
      setDetail(null);
      setLoadingDetail(false);
      refreshList();
    }
    setActionError(text);
  };

  const handleRun = () => {
    if (!activeDetail || busyAction) return;
    const targetId = activeDetail.id;
    setBusyAction(true);
    setActionError(null);
    void runBriefing(targetId)
      .then((run) => {
        if (selectedIdRef.current !== targetId) return;
        detailSeqRef.current++;
        setLoadingDetail(false);
        setDetail((prev) =>
          prev && prev.id === targetId ? { ...prev, runs: [run, ...prev.runs] } : prev,
        );
      })
      .catch((failure: unknown) => {
        handleActionFailure(targetId, failure);
      })
      .finally(() => {
        setBusyAction(false);
      });
  };

  const handleShareToggle = () => {
    if (!activeDetail || busyAction) return;
    const targetId = activeDetail.id;
    setBusyAction(true);
    setActionError(null);
    const nextShared = activeDetail.visibility !== "shared";
    void shareBriefing(targetId, nextShared)
      .then((updated) => {
        if (updated.visibility === "private" && activeDetail.owned_by_viewer !== true) {
          setBriefings((prev) => prev.filter((item) => item.id !== targetId));
          if (selectedIdRef.current === targetId) selectBriefing(null);
          refreshList();
          return;
        }
        refreshPendingList();
        setBriefings((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
        if (selectedIdRef.current !== targetId) return;
        detailSeqRef.current++;
        setLoadingDetail(false);
        setDetail((prev) => (prev && prev.id === targetId ? { ...prev, ...updated } : prev));
      })
      .catch((failure: unknown) => {
        handleActionFailure(targetId, failure);
      })
      .finally(() => {
        setBusyAction(false);
      });
  };

  const latestRun = activeDetail?.runs[0] ?? null;
  const isOwner = activeDetail?.owned_by_viewer === true;
  const canToggleShare =
    activeDetail !== null &&
    !PRIVATE_SCOPES.has(activeDetail.scope_kind) &&
    (isOwner ||
      (isAdmin &&
        activeDetail.visibility === "shared" &&
        PUBLIC_SCOPES.has(activeDetail.scope_kind)));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <PageTitle>Briefings</PageTitle>
        <a href={sceneHref(scene, "feed/for-you")} className={LINK}>
          View daily Market Backdrop in Feed
        </a>
      </div>

      {!live ? (
        <EmptyState className="rounded-ds-lg border border-border-subtle bg-surface-card py-12">
          <EmptyState.Header>
            <EmptyState.FeaturedIcon />
          </EmptyState.Header>
          <EmptyState.Content>
            <EmptyState.Title>Briefings require a live Signal service</EmptyState.Title>
            <EmptyState.Description>
              Connect to the Signal service to run Pulse Discovery and Focused Research briefings.
            </EmptyState.Description>
          </EmptyState.Content>
          <EmptyState.Footer>
            <a href={sceneHref(scene, "feed/for-you")} className={`text-small ${LINK}`}>
              Back to For you
            </a>
          </EmptyState.Footer>
        </EmptyState>
      ) : (
        <>
          <BriefingComposer
            onCreated={(created) => {
              refreshPendingList();
              selectBriefing(created.id);
              setLoadingDetail(false);
              setBriefings((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
              setDetail({ ...created, runs: [] });
            }}
          />

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section
              aria-label="Saved briefings"
              className="rounded-ds-lg border border-border-subtle bg-surface-card p-5 lg:col-span-4"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-h3 text-text-primary">Saved briefings</h2>
                <Button size="sm" color="tertiary" iconLeading={RefreshCw01} onPress={refreshList}>
                  Refresh
                </Button>
              </div>
              {listError ? (
                <div className="mt-3">
                  <Alert tone="error" title={listError} />
                </div>
              ) : null}
              {loadingList ? (
                <p className="mt-3 text-small text-text-tertiary">Loading briefings...</p>
              ) : briefings.length === 0 ? (
                <p className="mt-3 text-small text-text-secondary">
                  No briefings yet. Create one above to run Pulse Discovery or Focused Research.
                </p>
              ) : (
                <ul className="mt-3 flex flex-col gap-2">
                  {briefings.map((item) => {
                    const active = item.id === selectedId;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => {
                            if (!active) selectBriefing(item.id);
                            else if (!activeDetail && !loadingDetail) refreshDetail();
                          }}
                          aria-pressed={active}
                          className={cx(
                            "flex w-full cursor-pointer flex-col items-start gap-1 rounded-ds-md border px-3 py-2.5 text-left transition duration-100",
                            FOCUS,
                            active
                              ? "border-action bg-surface-selected"
                              : "border-border-hairline bg-surface-card hover:bg-surface-subtle",
                          )}
                        >
                          <span className="font-medium text-text-primary">{item.name}</span>
                          <span className="flex flex-wrap items-center gap-1.5 text-caption text-text-tertiary">
                            <Badge size="sm" color={item.mode === "pulse" ? "brand" : "gray"}>
                              {item.mode === "pulse" ? "Pulse" : "Focused Research"}
                            </Badge>
                            <Badge size="sm" color={item.visibility === "shared" ? "sky" : "gray"}>
                              {item.visibility === "shared" ? "Shared" : "Private"}
                            </Badge>
                            <span className="font-mono tabular-nums">{item.window_preset}</span>
                            <span>· {scopeLabel(item.scope_kind)}</span>
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section
              aria-label="Briefing run details"
              className="rounded-ds-lg border border-border-subtle bg-surface-card p-5 sm:p-6 lg:col-span-8"
            >
              {!activeDetail ? (
                <div className="flex flex-col gap-3">
                  {actionError ? <Alert tone="error" title={actionError} /> : null}
                  {selectedId !== null && !loadingDetail && actionError !== null ? (
                    <Button size="sm" color="secondary" onPress={refreshDetail}>
                      Retry
                    </Button>
                  ) : null}
                  <p className="text-small text-text-secondary">
                    {loadingList || loadingDetail
                      ? "Loading briefing details..."
                      : "Select a briefing to inspect runs or trigger a new run."}
                  </p>
                </div>
              ) : (
                <div className="flex flex-col gap-4">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border-hairline pb-4">
                    <div className="min-w-0 flex-1 basis-64 wrap-anywhere">
                      <h2 className="font-display text-h3 text-text-primary">
                        {activeDetail.name}
                      </h2>
                      <p className="mt-1 text-small text-text-secondary">
                        {activeDetail.mode === "pulse" ? "Pulse" : "Focused Research"} ·{" "}
                        {scopeLabel(activeDetail.scope_kind)}
                        {activeDetail.scope_ref ? ` (${activeDetail.scope_ref})` : ""} ·{" "}
                        <span className="font-mono tabular-nums">
                          {activeDetail.window_preset === "custom" &&
                          activeDetail.date_from &&
                          activeDetail.date_to ? (
                            <>
                              <time dateTime={activeDetail.date_from}>
                                {activeDetail.date_from}
                              </time>
                              {" – "}
                              <time dateTime={activeDetail.date_to}>{activeDetail.date_to}</time>
                            </>
                          ) : (
                            activeDetail.window_preset
                          )}
                        </span>
                      </p>
                      <dl className="mt-3 flex flex-col gap-1 text-small">
                        {activeDetail.topic_query ? (
                          <div className="flex flex-wrap gap-x-2">
                            <dt className="text-text-secondary">Question</dt>
                            <dd className="text-text-primary">{activeDetail.topic_query}</dd>
                          </div>
                        ) : null}
                        {activeDetail.markets.length > 0 ? (
                          <div className="flex flex-wrap gap-x-2">
                            <dt className="text-text-secondary">Markets</dt>
                            <dd className="text-text-primary">{activeDetail.markets.join(", ")}</dd>
                          </div>
                        ) : null}
                        <div className="flex flex-wrap gap-x-2">
                          <dt className="text-text-secondary">Public web search</dt>
                          <dd className="text-text-primary">
                            {activeDetail.allow_web_search ? "On" : "Off"}
                          </dd>
                        </div>
                      </dl>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        color="primary"
                        iconLeading={Play}
                        isDisabled={busyAction}
                        onPress={handleRun}
                      >
                        Run briefing
                      </Button>
                      {canToggleShare ? (
                        <Button
                          size="sm"
                          color="secondary"
                          iconLeading={Share07}
                          isDisabled={busyAction}
                          onPress={handleShareToggle}
                        >
                          {activeDetail.visibility === "shared" ? "Make private" : "Share"}
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        color="tertiary"
                        iconLeading={RefreshCw01}
                        isDisabled={loadingDetail}
                        onPress={refreshDetail}
                      >
                        Refresh
                      </Button>
                    </div>
                  </div>

                  {actionError ? <Alert tone="error" title={actionError} /> : null}

                  {latestRun ? (
                    <div className="flex flex-col gap-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <RunStatusPill status={latestRun.status} withheld={latestRun.withheld} />
                          <span className="font-mono text-caption text-text-tertiary tabular-nums">
                            {latestRun.created_at}
                          </span>
                        </div>
                        <span className="text-caption text-text-tertiary">
                          Triggered by {latestRun.triggered_by}
                        </span>
                      </div>
                      <RunDetailBody
                        run={latestRun}
                        aiOn={scene.snapshot.settings.ai.state === "on"}
                      />
                    </div>
                  ) : (
                    <p className="text-small text-text-secondary">
                      No runs recorded yet. Press Run briefing to start one.
                    </p>
                  )}
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
