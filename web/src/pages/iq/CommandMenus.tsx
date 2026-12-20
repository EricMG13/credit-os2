import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Header, ListBox, ListBoxItem, ListBoxSection } from "react-aria-components";
import type { Failure } from "./api";
import { listSkills, listTopics, type SkillItem, type TopicsReply } from "./apiV2";
import type { MenuAction } from "./Composer";
import { isFailure, isPageMissingFailure } from "./refusals";

export type PickedTopic = { key: string; name: string; asOf?: string | null };
export type PickedSkill = SkillItem;
type Trigger = { kind: "skill" | "topic"; stage?: number; q: string; start: number; end: number };
type Lookup = { key: string; skills?: readonly SkillItem[]; topics?: TopicsReply; err?: string };
type Entry = {
  id: string;
  tv?: string;
  title: string;
  detail?: string;
  meta?: string;
  badge?: string;
  dis?: boolean;
  pick?: PickedSkill | PickedTopic;
};
type Sec = { heading: string; items: readonly Entry[] };

const TOPIC_RE = /(?:^|\s)(@([^\s]*))$/;
const SKILL_RE = /(?:^|\s)(\/(?:([0-6])(?:\s+([^\s]*)|([^\s]*))?|([^\s]+)))$/;
const STAGES = ["Setup", "Triage", "Frame", "Analysis", "Challenge", "Output", "Monitor"];
const OFF_MKT = "Market topics are switched off.";
const PILL =
  "inline-flex items-center gap-1.5 rounded-full border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-2 py-0.5";
const OPT = "cs-palette-option cursor-pointer";
const META = "flex shrink-0 items-center gap-2 text-xs text-[var(--cs-ink-secondary)]";
const ERR = "cs-ops-card text-small text-[var(--color-error-text)] shadow-none";

function activeTrigger(text: string): Trigger | null {
  const tm = TOPIC_RE.exec(text);
  const sm = SKILL_RE.exec(text);
  const ts = tm?.[1] && tm[2] !== undefined ? text.length - tm[1].length : -1;
  const ss = sm?.[1] ? text.length - sm[1].length : -1;
  if (ts < 0 && ss < 0) return null;
  if (ts > ss) return { kind: "topic", q: tm?.[2] ?? "", start: ts, end: text.length };
  const q = sm?.[3] ?? sm?.[4] ?? sm?.[5] ?? "";
  const stage = sm?.[2] ? Number(sm[2]) : undefined;
  return { kind: "skill", stage, q, start: ss, end: text.length };
}

const sec = (heading: string, items: Entry[]): Sec[] => (items.length ? [{ heading, items }] : []);

function buildSecs(tr: Trigger, cur: Lookup): { secs: Sec[]; empty: boolean } {
  if (cur.skills) {
    const secs = STAGES.flatMap((lbl, st) =>
      sec(
        `/${String(st)} ${lbl}`,
        (cur.skills ?? [])
          .filter((s) => s.stage === st)
          .map((s): Entry => {
            const rs = s.unavailableReason ?? "";
            const sl = !s.available && s.slice > 2 && !rs.includes("Slice");
            return {
              id: `s:${s.id}`,
              title: s.name,
              detail: s.blurb,
              dis: !s.available,
              meta: !s.available && rs ? rs : undefined,
              badge: sl ? `Slice ${String(s.slice)}` : undefined,
              pick: s.available ? s : undefined,
            };
          }),
      ),
    );
    return { secs, empty: !secs.length };
  }
  const t = cur.topics;
  if (!t) return { secs: [], empty: false };
  const gs = [
    ["w", "Watchlists", t.watchlists, "ready"],
    ["sc", "Sectors", t.sectors.items, t.sectors.status],
    ["in", "Industries", t.industries.items, t.industries.status],
    ["m", "Markets", t.markets.items, t.markets.available ? "ready" : "off"],
  ] as const;
  const mq = tr.q.toLowerCase();
  if (tr.q && !t.issuers.length && gs.every((g) => !g[2].length) && !"markets".includes(mq))
    return { secs: [], empty: true };
  const secs: Sec[] = [
    ...sec(
      "Issuers",
      t.issuers.map((i) => ({
        id: `i:${i.key}`,
        tv: `${i.name} ${i.ticker ?? ""} ${(i.aliases ?? []).join(" ")}`,
        title: i.name,
        meta: [i.ticker, i.hasRun ? i.asOf : null].filter(Boolean).join(" · ") || undefined,
        badge: i.hasRun && i.asOf ? undefined : (i.badge ?? "No run"),
        pick: { key: i.key, name: i.name, asOf: i.asOf },
      })),
    ),
    ...gs.flatMap(([p, h, l, s]) => {
      if (s !== "ready") {
        const title = s === "off" ? OFF_MKT : `Bloomberg ${h.toLowerCase()} unavailable`;
        return [{ heading: h, items: [{ id: `${p}:off`, title, dis: true }] }];
      }
      return sec(
        h,
        l.map((i) => ({
          id: `${p}:${i.key}`,
          title: i.name,
          meta: i.count !== undefined ? `${String(i.count)} names` : undefined,
          pick: { key: i.key, name: i.name },
        })),
      );
    }),
  ];
  return { secs, empty: false };
}

export function CommandMenus(p: {
  listId: string;
  text: string;
  pickedTopics: readonly PickedTopic[];
  pickedSkills: readonly PickedSkill[];
  disabled?: boolean;
  actionRef?: RefObject<((a: MenuAction) => boolean) | null>;
  onMenuStateChange?: (s: { open: boolean; activeOptionId?: string }) => void;
  onPickTopic: (t: PickedTopic, a: number, b: number) => void;
  onRemoveTopic: (k: string) => void;
  onPickSkill: (s: PickedSkill, a: number, b: number) => void;
  onRemoveSkill: (id: string) => void;
  onSessionError?: (f: Failure) => void;
}) {
  const tr = p.disabled ? null : activeTrigger(p.text);
  const reqKey = tr ? `${tr.kind}:${String(tr.stage ?? "")}:${tr.q}` : null;
  const [kind, stage, q] = [tr?.kind ?? null, tr?.stage, tr?.q ?? ""];
  const [dismissed, setDismissed] = useState<string | null>(null);
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const errRef = useRef(p.onSessionError);
  const nonceRef = useRef(0);
  const optRefs = useRef(new Map<string, HTMLElement>());
  const lastRep = useRef("false:");

  if (dismissed !== null && dismissed !== p.text) setDismissed(null);
  useEffect(() => {
    if (!reqKey || !kind) return;
    const ctrl = new AbortController();
    const nonce = (nonceRef.current += 1);
    void (
      kind === "skill"
        ? listSkills({ stage, query: q, signal: ctrl.signal }).then((r): Lookup => ({
            key: reqKey,
            skills: r.skills,
          }))
        : listTopics(q, ctrl.signal).then((r): Lookup => ({ key: reqKey, topics: r }))
    ).then(
      (next) => {
        if (!ctrl.signal.aborted && nonce === nonceRef.current) setLookup(next);
      },
      (err: unknown) => {
        if (ctrl.signal.aborted || nonce !== nonceRef.current) return;
        if (isFailure(err) && (err.error === "iq_unavailable" || isPageMissingFailure(err))) {
          errRef.current?.(err);
          return;
        }
        if (!isFailure(err)) console.warn("IQ command menu lookup failed", err);
        setLookup({ key: reqKey, err: isFailure(err) ? err.message : "Could not load options." });
      },
    );
    return () => {
      ctrl.abort();
    };
  }, [reqKey, kind, stage, q]);

  const cur = lookup?.key === reqKey ? lookup : null;
  const hide = dismissed === p.text;
  const { secs, empty } =
    tr && !hide && cur && !cur.err ? buildSecs(tr, cur) : { secs: [] as Sec[], empty: false };
  const enabled = secs.flatMap((s) => s.items).filter((i) => !i.dis);
  const open = secs.length > 0;
  const activeId = enabled.some((i) => i.id === activeKey) ? activeKey : (enabled[0]?.id ?? null);
  const pickEntry = (e: Entry | undefined) => {
    if (!e?.pick || e.dis || !tr) return;
    if ("stage" in e.pick) p.onPickSkill(e.pick, tr.start, tr.end);
    else p.onPickTopic(e.pick, tr.start, tr.end);
  };
  useLayoutEffect(() => {
    errRef.current = p.onSessionError;
    const ref = p.actionRef;
    if (ref) {
      ref.current = (a) => {
        if (!open || (!enabled.length && a !== "close")) return false;
        if (a === "close") setDismissed(p.text);
        else {
          const idx = enabled.findIndex((x) => x.id === activeId);
          const i = idx < 0 ? 0 : idx;
          if (a === "pick") pickEntry(enabled[i]);
          else {
            const d = a === "next" ? 1 : enabled.length - 1;
            setActiveKey(enabled[(i + d) % enabled.length]?.id ?? null);
          }
        }
        return true;
      };
    }
    const domId = open && activeId ? optRefs.current.get(activeId)?.id : undefined;
    const rep = `${String(open)}:${domId ?? ""}`;
    if (lastRep.current !== rep) {
      lastRep.current = rep;
      p.onMenuStateChange?.({ open, activeOptionId: domId });
    }
    return () => {
      if (ref) ref.current = null;
    };
  });

  const chips = [
    ...p.pickedSkills.map((s) => ({ id: `s:${s.id}`, key: s.id, name: s.name, skill: true })),
    ...p.pickedTopics.map((x) => ({ id: `t:${x.key}`, key: x.key, name: x.name, skill: false })),
  ];
  if (!chips.length && cur === null) return null;

  return (
    <div className="flex flex-col gap-2">
      {chips.length > 0 && (
        <ul aria-label="Selected topics" className="flex flex-wrap items-center gap-2">
          {chips.map((c) => (
            <li key={c.id} className={`${PILL} text-small text-[var(--cs-ink)]`}>
              <span className="font-medium">{c.name}</span>
              <button
                type="button"
                disabled={p.disabled}
                aria-label={`Remove ${c.name}`}
                className="text-xs text-[var(--cs-ink-secondary)] hover:text-[var(--cs-ink)]"
                onClick={() => {
                  (c.skill ? p.onRemoveSkill : p.onRemoveTopic)(c.key);
                }}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      {!hide && cur?.err && (
        <p role="alert" className={ERR}>
          {cur.err}
        </p>
      )}
      {!hide && empty && (
        <p role="status" className="text-small text-[var(--cs-ink-secondary)]">
          No matching options
        </p>
      )}
      {open && (
        <ListBox
          id={p.listId}
          aria-label={kind === "skill" ? "Stage skills" : "Matching topics"}
          selectionMode="none"
          onAction={(key) => {
            pickEntry(enabled.find((e) => e.id === String(key)));
          }}
          className="cs-palette-list cs-ops-card max-h-72 gap-1 p-2 shadow-none"
        >
          {secs.map((secItem) => (
            <ListBoxSection key={secItem.heading} aria-label={secItem.heading}>
              <Header className="cs-palette-heading">{secItem.heading}</Header>
              {secItem.items.map((e) => {
                const act = activeId === e.id ? `${OPT} is-active bg-[var(--cs-accent-soft)]` : OPT;
                const ttl = e.dis ? "cs-palette-detail" : "font-medium text-[var(--cs-ink)]";
                return (
                  <ListBoxItem
                    key={e.id}
                    id={e.id}
                    isDisabled={e.dis}
                    textValue={e.tv ?? e.title}
                    ref={(n: HTMLElement | null) => {
                      if (n) optRefs.current.set(e.id, n);
                      else optRefs.current.delete(e.id);
                    }}
                    className={e.dis ? `${OPT} cursor-not-allowed opacity-50` : act}
                  >
                    <span className="flex min-w-0 flex-col">
                      <span className={ttl}>{e.title}</span>
                      {e.detail && <span className="cs-palette-detail">{e.detail}</span>}
                    </span>
                    {(e.meta ?? e.badge) && (
                      <span className={META}>
                        {e.meta && <span>{e.meta}</span>}
                        {e.badge && <span className={`${PILL} text-xs`}>{e.badge}</span>}
                      </span>
                    )}
                  </ListBoxItem>
                );
              })}
            </ListBoxSection>
          ))}
        </ListBox>
      )}
    </div>
  );
}
