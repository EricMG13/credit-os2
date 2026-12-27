import { FileSearch02 } from "@untitledui/icons";
import { Fragment, useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  SlideoutMenu,
  useDrawerSnapshot,
} from "@/components/application/slideout-menus/slideout-menu";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { CleanErrorState } from "@/clean-sheet/Limitations";
import { Skeleton } from "@/components/gap/Skeleton";
import { displayNumber } from "@/utils/displayNumber";
import { moduleCodeName, serviceText } from "../api";
import { AgencyMark } from "../coverage/AgencyMark";
import { withoutInstrumentCode } from "../drawnNames";
import { GapNote } from "../report/overview/Tile";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { useResource } from "../useResource";
import { fetchCoverageTracePage } from "./workbenchApi";
import type {
  CoverageEnvelope,
  IssuerDetail,
  QueryRow,
  TraceAction,
  TraceOperand,
  TracePage,
  LocalTrace,
} from "./workbenchTypes";

const hCls = "text-small font-semibold text-text-primary";
const link = { color: "link-gray", className: "min-h-8 min-w-8" } as const;
const s = (v?: string | number | null) => String(v ?? "");
const w = (v?: string | number | null) => serviceText(s(v) || "–");
const rtg = (v?: string | null) => w(v === "NR" ? null : v);
const clean = (v: string) =>
  serviceText(v.replace(/(?<![\w-])CP-[A-Z0-9]+(?=-)/g, (c) => moduleCodeName(c) ?? c));
const TICKER =
  /\s+\((?=[A-Z0-9./-]*[A-Z]|(?:[./-]*[0-9]){3})[A-Z0-9][A-Z0-9./-]* (?!LP|AG|SA|BV|NV|GP|KG|SE|AB|AS|OY|CO|PC|PA|LL)[A-Z]{2}\)$/;
const who = (v: string) =>
  withoutInstrumentCode(v.replace(/^(?:name|id):/, "").trim())
    .replace(TICKER, "")
    .trim();
const RATIOS: [string, string, string?][] = [
  ["net_debt_to_ebitda", "Net leverage", "net_leverage"],
  ["total_debt_to_ebitda", "Total debt / EBITDA"],
  ["ebitda_to_cash_interest", "Cash interest coverage"],
  ["ebitda_margin", "EBITDA margin"],
  ["fcf_conversion", "FCF conversion"],
  ["revenue_growth", "Revenue growth"],
];
type Tranche = NonNullable<IssuerDetail["tranches"]>[number];
const tName = (r: Tranche) => {
  const rv: Record<string, string | number | null> | undefined = r.rv;
  return w(
    [rv?.["Loan Name"], rv?.["Loan Type"], r.assetClass, rv?.["Asset Class"]]
      .map(s)
      .find((v) => v.trim()),
  );
};
/** A figure rounded as the Screener rounds it, its unit left to the header; the written value is the title. */
const figure = (v: string | number | null | undefined, unit: string) => {
  const written = s(v).trim();
  if (!written) return "–";
  const raw = displayNumber(written, unit, "grid");
  const suffix = unit === "bps" ? /bps(?=\)?$)/ : unit === "%" ? /%(?=\)?$)/ : null;
  const shown = suffix ? raw.replace(suffix, "") : raw;
  return <span title={written}>{shown}</span>;
};
const cols: DataTableColumn<Tranche>[] = [
  { key: "assetClass", header: "Tranche", cell: tName },
  {
    key: "maturity",
    header: "Maturity",
    cell: (r) => <span className="whitespace-nowrap">{w(r.maturity?.text)}</span>,
  },
  { key: "rating", header: "Rating", cell: (r) => rtg(r.composite) },
  { key: "dm", header: "3Y DM (bps)", numeric: true, cell: (r) => figure(r.rv?.mid_3y_dm, "bps") },
  { key: "ytm", header: "YTM (%)", numeric: true, cell: (r) => figure(r.rv?.mid_ytm, "%") },
];
const fOpt = { preventScroll: true };
type DP = {
  label: string;
  isOpen: boolean;
  onClose: () => void;
  onDismissed?: () => void;
  retry?: () => void;
} & Partial<
  Record<"title" | "subtitle" | "error", string | null> &
    Record<"children" | "footer" | "overlay", ReactNode>
>;
function Drawer(p: DP) {
  const {
    label,
    title,
    subtitle,
    isOpen,
    onClose,
    onDismissed,
    children,
    footer,
    overlay,
    error,
    retry,
  } = p;
  const dialog = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const dismissRaf = useRef(0);
  useLayoutEffect(() => {
    if (isOpen) cancelAnimationFrame(dismissRaf.current);
    const active = document.activeElement;
    if (isOpen && active instanceof HTMLElement && !dialog.current?.contains(active)) {
      opener.current = active;
    }
  }, [isOpen]);
  const dismissed = () => {
    const target = opener.current;
    onDismissed?.();
    cancelAnimationFrame(dismissRaf.current);
    dismissRaf.current = requestAnimationFrame(() => {
      if (
        !dialog.current &&
        target?.isConnected &&
        !target.closest('[inert], [aria-hidden="true"]')
      ) {
        const openDialog = document.querySelector('[role="dialog"]');
        if (!openDialog || openDialog.contains(target)) target.focus(fOpt);
      }
    });
  };
  useLayoutEffect(() => {
    if (!isOpen || overlay) return;
    const el = document.activeElement;
    if (el === document.body || el?.matches(":disabled")) dialog.current?.focus(fOpt);
    const dismiss = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.isComposing || e.defaultPrevented) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      onClose();
    };
    const keys = new AbortController();
    document.addEventListener("keydown", dismiss, { capture: true, signal: keys.signal });
    return keys.abort.bind(keys);
  });
  const { Header, Content, Footer } = SlideoutMenu;
  const msg = error && serviceText(error);
  const fallback = msg ? <CleanErrorState title={msg} onRetry={retry} /> : <Skeleton lines={6} />;
  return (
    <SlideoutMenu
      isOpen={isOpen}
      aria-label={label}
      isDismissable={!overlay}
      isKeyboardDismissDisabled={Boolean(overlay)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      onDismissed={dismissed}
      dialogRef={dialog}
      className="max-w-[580px] motion-reduce:animate-none"
      overlayClassName="max-w-none"
      dialogClassName="gap-0 overflow-hidden bg-surface-card tabular-nums [&:focus-visible]:outline-2 [&:focus-visible]:outline-solid [&:focus-visible]:outline-focus-ring [&:focus-visible]:-outline-offset-2"
    >
      <Header className="shrink-0 border-b border-border-hairline pb-4">
        <h2 className="mr-8 text-h4 font-semibold wrap-anywhere text-text-primary">
          {serviceText(title || label)}
        </h2>
        {subtitle && <p className="text-small text-text-small-strong">{serviceText(subtitle)}</p>}
      </Header>
      <Content className="min-h-0 flex-1 overscroll-contain py-4">{children ?? fallback}</Content>
      <Footer className={footer ? "flex shrink-0 items-center gap-3" : "hidden"}>{footer}</Footer>
      {overlay}
    </SlideoutMenu>
  );
}
export function MonitorTrace({
  id,
  label,
  onTrace,
}: {
  id?: string | null;
  label: string;
  onTrace?: TraceAction;
}) {
  return (
    <Button
      size="sm"
      color="link-gray"
      className="inline-flex min-h-8 min-w-8 items-center justify-center align-middle"
      aria-label={`Trace for ${label}`}
      isDisabled={!id || !onTrace}
      onPress={id && onTrace ? onTrace.bind(null, id) : undefined}
    >
      <FileSearch02 aria-hidden="true" className="size-4" />
    </Button>
  );
}

type Op = Exclude<TraceOperand, { sha256: string }>;
function Operand({
  op,
  peers,
  issuerInHeading,
}: {
  op: Op;
  peers: readonly QueryRow[];
  issuerInHeading: boolean;
}) {
  const { exactNumerator: n, exactDenominator: d, issuerKey: k, unit_kind: uk } = op;
  const frac = n != null && d != null;
  const origin = op.origin ?? (frac ? "computed" : op.statement_kind ? "stated" : undefined);
  const line = op.physical_line != null && `Line ${s(op.physical_line)}`;
  const cite = op.source || [op.statement_kind, line].filter(Boolean).join(" · ");
  const issuer =
    who(s(op.issuerName)) || (k ? who(s(peers.find((r) => r.key === k)?.name)) || who(k) : "");
  const unit = op.unit ?? (uk === "multiple" ? "x" : uk === "percent" ? "%" : op.unit_raw);
  const val = s(op.raw_text || (op.value ?? op.value_decimal ?? "–"));
  const show = unit && /^[+-]?\(?\.?\d/.test(val) && !val.replace(/×$/, "x").endsWith(unit);
  const disp = show ? `${val}${unit === "x" || unit === "%" ? "" : " "}${unit}` : val;
  const namedMetric = issuerInHeading && issuer && op.metric;
  const q = [
    !namedMetric && op.metric && issuer,
    op.period ?? op.period_label,
    disp,
    op.currency,
    op.quoteDate ? `Quote date ${op.quoteDate}` : null,
    op.weight == null ? null : `${op.weight} ${op.weightLabel ?? ""}`,
    op.status,
    op.note ?? op.notes,
  ];
  const meta = [...new Set([...q, op.qualification, op.basis, op.gap_reason].filter(Boolean))];
  const head = namedMetric
    ? issuer + " · " + namedMetric
    : op.metric || op.written_heading || issuer || "–";
  const tag = /^(stated|computed)$/.test(origin ?? "") && <Badge size="sm">{origin}</Badge>;
  return (
    <li className="grid gap-1 py-2 text-small wrap-anywhere">
      <p className="flex flex-wrap items-center gap-2 font-medium">
        {clean(head)} {tag}
      </p>
      <p>{clean(meta.join(" · "))}</p>
      {frac && <p>Exact fraction {clean(`${n} / ${d}`)}</p>}
      {cite && <p className="text-caption text-text-small-strong">{clean(cite)}</p>}
    </li>
  );
}
type TP = Record<"traceId" | "snapshotRevision", string> & {
  peers: readonly QueryRow[];
  isOpen?: boolean;
  onClose: () => void;
  onDismissed?: () => void;
  localTrace?: LocalTrace;
  issuerInHeading?: boolean;
};
export function TraceDrawer({
  traceId,
  snapshotRevision,
  peers,
  isOpen = true,
  onClose,
  onDismissed,
  localTrace,
  issuerInHeading = false,
}: TP) {
  const traceKey = `${snapshotRevision}:${traceId}`;
  const [prevKey, setPrevKey] = useState(traceKey);
  // Once a paging control is used, retain the footer even on a deferred return to offset zero.
  const [rawOffset, setOffset] = useState<number | null>(null);
  if (prevKey !== traceKey) {
    setPrevKey(traceKey);
    setOffset(null);
  }
  const requestedOffset = prevKey === traceKey ? rawOffset : null;
  const offset = requestedOffset ?? 0;
  const load = useCallback(
    (sig: AbortSignal) => {
      if (!localTrace) return fetchCoverageTracePage(traceId, snapshotRevision, offset, sig);
      const { formula, operands } = localTrace;
      const data: TracePage = {
        formula,
        operands: operands.slice(offset, offset + 50),
        totalOperands: operands.length,
      };
      return Promise.resolve({ data });
    },
    [traceId, snapshotRevision, offset, localTrace],
  );
  const { value, error, retry } = useResource(load);
  const page = value?.data;
  const ops = page?.operands ?? [];
  const hashes = ops.filter((e) => "sha256" in e);
  const n = ops.length;
  const span = page && n > 0 && `${s(offset + 1)}–${s(offset + n)} of ${s(page.totalOperands)}`;
  const pg = (l: string, x: number, disabled: boolean) => (
    <Button
      size="sm"
      aria-disabled={disabled || undefined}
      className="aria-disabled:cursor-default aria-disabled:opacity-50"
      onPress={disabled ? undefined : setOffset.bind(null, x)}
    >
      {l}
    </Button>
  );
  const showFooter = page ? page.totalOperands > 50 : requestedOffset !== null;
  const footer = showFooter && (
    <>
      <span aria-live="polite" className="mr-auto text-small text-text-small-strong">
        {span}
      </span>
      {pg("Previous", offset - 50, !page || !offset)}
      {pg("Next", offset + 50, !page || offset + n >= page.totalOperands)}
    </>
  );
  const groups = new Map<string | null, Op[]>();
  for (const op of ops) {
    if ("sha256" in op) continue;
    const group = op.group ?? null;
    const members = groups.get(group);
    if (members) members.push(op);
    else groups.set(group, [op]);
  }
  const resultGroup = page?.result?.operandGroup;
  const result = (
    <>
      {page?.rounding && <p className="text-small">{clean(page.rounding)}</p>}
      {page?.result?.exactNumerator != null && page.result.exactDenominator != null && (
        <p className="text-small">
          Exact fraction {clean(`${page.result.exactNumerator} / ${page.result.exactDenominator}`)}
        </p>
      )}
    </>
  );
  return (
    <Drawer
      label="Trace"
      isOpen={isOpen}
      subtitle={page && clean(page.formula)}
      footer={footer}
      error={value === null ? "Coverage snapshot expired. Reload to continue." : error}
      retry={value === null ? undefined : retry}
      onClose={onClose}
      onDismissed={onDismissed}
    >
      {page && (
        <>
          {!resultGroup && result}
          {n === 0 && <p>No operands on this page.</p>}
          {[...groups].map(([group, members]) => (
            <section key={group ?? ""} aria-label={group ? clean(group) : undefined}>
              {group && <h3 className={hCls}>{clean(group)}</h3>}
              {group === resultGroup && result}
              <ol className="divide-y divide-border-hairline">
                {members.map((op, i) => (
                  <Operand key={i} op={op} peers={peers} issuerInHeading={issuerInHeading} />
                ))}
              </ol>
            </section>
          ))}
          {hashes.length > 0 && (
            <section className="grid gap-2 text-small wrap-anywhere">
              <h3 className="font-semibold">Recorded file hashes</h3>
              {hashes.map((h) => (
                <div key={h.output} className="border-t border-border-hairline pt-2">
                  {h.module} · {h.output}
                  <code className="block">{h.sha256}</code>
                </div>
              ))}
            </section>
          )}
        </>
      )}
    </Drawer>
  );
}
type Props = Pick<DP, "isOpen" | "onClose" | "overlay"> &
  Record<"onPeer" | "onTrace", (v: string) => void> & {
    load: (sig: AbortSignal) => Promise<CoverageEnvelope<IssuerDetail> | undefined>;
    periodKey: string | null;
    showRec: boolean;
    peers: QueryRow[];
    queryError: string;
    onRetry: () => boolean;
  };
const noIssuer = () => Promise.resolve(undefined);

export function IssuerInspector(p: Props) {
  const { load, periodKey, showRec, peers, onPeer, onTrace, queryError, onRetry, ...drawer } = p;
  const { snapshot, clear } = useDrawerSnapshot(drawer.isOpen ? load : null);
  const { value, error, retry } = useResource(snapshot ?? noIssuer);
  const d = value?.data;
  const tx = d?.taxonomy;
  const parts = [tx?.l1, tx?.l2, tx?.l3, tx?.desk_group, d?.runSector].filter(Boolean);
  const sub = d && (parts.join(" · ") || "–");
  const ratios = periodKey
    ? (d?.ratios?.[periodKey] ?? d?.cp1?.ratios?.[periodKey])
    : d?.cp1?.ratio;
  const others = peers.filter(({ key }) => key !== d?.key);
  const proposed = showRec && d?.status === "proposed";
  const dir = d?.runFolder;
  const href = dir && ![".", ".."].includes(dir) ? `/report/${encodeURIComponent(dir)}` : null;
  const opt = (v?: string | null) => (v ? serviceText(v) : null);
  const mark = (r: NonNullable<IssuerDetail["ratings"]>[number]) => (
    <AgencyMark item={{ ...r, symbol: w(r.symbol), date: opt(r.date), watch: opt(r.watch) }} />
  );
  return (
    <Drawer
      label="Issuer inspector"
      title={d?.name}
      subtitle={sub}
      error={queryError || error}
      retry={() => {
        if (!onRetry()) retry();
      }}
      onDismissed={clear}
      footer={
        href && (
          <Button {...link} href={href}>
            Open full report →
          </Button>
        )
      }
      {...drawer}
    >
      {d && (
        <>
          <dl className="grid grid-cols-2 gap-2 text-small">
            <dt className={hCls}>Composite rating</dt>
            <dd>{rtg(d.composite)}</dd>
            {d.ratings?.map((r, i) => (
              <Fragment key={i}>
                <dt>{w(r.agency)}</dt>
                <dd>{mark(r)}</dd>
              </Fragment>
            ))}
            <dt className={hCls}>Recommendation</dt>
            <dd className="flex flex-wrap gap-2">
              {proposed && !d.dealHold && <Badge size="sm">Proposed</Badge>}
              {d.dealHold ? (
                <GapNote>{serviceText(d.dealHold)}</GapNote>
              ) : (
                w(proposed ? d.finalRecommendation : null)
              )}
            </dd>
          </dl>
          <section>
            <div className="flex items-center justify-between border-b border-border-hairline pb-2">
              <h3 className={hCls}>Key credit ratios</h3>
              {d.traceId && (
                <MonitorTrace id={d.traceId} label="Key credit ratios" onTrace={onTrace} />
              )}
            </div>
            <dl className="divide-y divide-border-hairline text-small">
              {RATIOS.map(([m, label, alt]) => {
                const c = ratios?.[m] ?? (alt ? ratios?.[alt] : undefined);
                const val = serviceText(displayNumber(c?.value, c?.unit, "grid"));
                return (
                  <div key={m} className="flex justify-between gap-3 py-2">
                    <dt>{label}</dt>
                    <dd className="font-medium">{val}</dd>
                  </div>
                );
              })}
            </dl>
          </section>
          {!!d.tranches?.length && (
            <div
              className="cs-cov-table-wrap [&_td]:!px-2.5 [&_th]:!px-2.5"
              {...scrollRegion(true, "Tranches")}
            >
              <DataTable
                label="Tranche and RV summary"
                columns={cols}
                rows={d.tranches}
                rowId={(r) => r.key}
                stickyHeader
              />
            </div>
          )}
          {others.length > 0 && (
            <section className="grid gap-2">
              <h3 className={hCls}>Peers</h3>
              <div className="flex flex-wrap gap-3">
                {others.map(({ key, name }) => (
                  <Button key={key} {...link} onPress={onPeer.bind(null, key)}>
                    {w(name)}
                  </Button>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </Drawer>
  );
}
