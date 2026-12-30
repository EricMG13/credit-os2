import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Header, ListBox, ListBoxItem, ListBoxSection } from "react-aria-components";
import { listSkills, listTopics } from "./apiV2";
import type { SkillItem, TopicsReply } from "./apiV2";
import { isFailure } from "./refusals";
import type { CommandMenusProps, PickedTopic } from "./workbenchTypes";

export type { PickedTopic } from "./workbenchTypes";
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
const SKILL_RE = /(?:^|\s)(\/(?:([0-6])[ \t]*)?(\S*))$/;
const TOKEN_TAIL = /^\S*/;
const STAGES = ["Setup", "Triage", "Frame", "Analysis", "Challenge", "Output", "Monitor"];
const OFF_MKT = "Market topics are switched off.";
const PILL =
  "inline-flex items-center gap-1.5 rounded-full border border-[var(--cs-border-control)] " +
  "bg-[var(--cs-surface)] px-2 py-0.5";
const OPT = "cs-palette-option cursor-pointer";
const ACTIVE = `${OPT} is-active bg-surface-selected ring-1 ring-inset ring-success-edge`;
const DISABLED = "cs-palette-option cursor-not-allowed text-text-disabled! **:text-inherit!";
const META = "flex shrink-0 items-center gap-2 text-caption text-text-small-strong";
const LIBRARY_ERROR = "The library cannot be read right now.";
const POPOVER =
  "absolute z-20 mb-2 rounded-xl border border-border-control " +
  "bg-surface-raised shadow-lg [position-anchor:--iq-composer] [bottom:anchor(top,100%)] " +
  "[left:anchor(left,0px)] [width:anchor-size(width,100%)] [position-try-fallbacks:flip-block]";

export function activeTrigger(value: string, cursorPos?: number): Trigger | null {
  const text = value.slice(0, cursorPos ?? value.length);
  const tm = TOPIC_RE.exec(text);
  const sm = SKILL_RE.exec(text);
  const ts = tm?.[1] && tm[2] !== undefined ? text.length - tm[1].length : -1;
  const ss = sm?.[1] ? text.length - sm[1].length : -1;
  if (ts < 0 && ss < 0) return null;
  const end = text.length + (value.slice(text.length).match(TOKEN_TAIL)?.[0].length ?? 0);
  if (ts > ss) return { kind: "topic", q: tm?.[2] ?? "", start: ts, end };
  const q = sm?.[3] ?? "";
  const stage = sm?.[2] ? Number(sm[2]) : undefined;
  return { kind: "skill", stage, q, start: ss, end };
}

const sec = (heading: string, items: Entry[]): Sec[] => (items.length ? [{ heading, items }] : []);

function buildSecs(tr: Trigger | null, cur: Lookup | null): { secs: Sec[]; empty: boolean } {
  if (!tr || !cur || cur.err) return { secs: [], empty: false };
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
  const noMkt = !(mq === "" || "markets".startsWith(mq));
  if (tr.q && !t.issuers.length && gs.every((g) => !g[2].length) && noMkt)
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
        pick: {
          key: i.key,
          name: i.name,
          asOf: i.asOf,
          ...(i.publicKey !== undefined ? { publicKey: i.publicKey } : {}),
        },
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

export function CommandMenus(p: CommandMenusProps) {
  const tr = p.disabled ? null : activeTrigger(p.text, p.cursorPos);
  const [kind, stage, q] = [tr?.kind ?? null, tr?.stage, tr?.q ?? ""];
  const triggerKey = tr ? `${String(p.cursorPos ?? p.text.length)}:${p.text}` : null;
  const debounceMs = p.debounceMs ?? 150;
  const [dismissed, setDismissed] = useState<string | null>(null);
  const reqKey = tr && dismissed !== triggerKey ? `${tr.kind}:${String(stage ?? "")}:${q}` : null;
  const [attempt, retry] = useState(0);
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const errRef = useRef(p.onSessionError);
  const optRefs = useRef(new Map<string, HTMLElement>());
  const lastRep = useRef("false:");

  if (dismissed !== null && dismissed !== triggerKey) setDismissed(null);
  if (lookup !== null && lookup.key !== reqKey) setLookup(null);
  useEffect(() => {
    if (!reqKey || !kind) return;
    const ctrl = new AbortController();
    const sig = ctrl.signal;
    const load = async () => {
      try {
        const next: Lookup =
          kind === "skill"
            ? { key: reqKey, skills: (await listSkills({ stage, query: q, signal: sig })).skills }
            : { key: reqKey, topics: await listTopics(q, sig) };
        if (!sig.aborted) setLookup(next);
      } catch (err: unknown) {
        if (sig.aborted) return;
        if (isFailure(err) && err.error === "iq_unavailable" && errRef.current) {
          errRef.current(err);
          return;
        }
        if (!isFailure(err)) console.warn("IQ command menu lookup failed", err);
        setLookup({
          key: reqKey,
          err: isFailure(err) ? err.message : "Could not load options.",
        });
      }
    };
    const timer = setTimeout(() => void load(), debounceMs);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [reqKey, debounceMs, kind, stage, q, attempt]);

  const cur = lookup?.key === reqKey ? lookup : null;
  const { secs, empty } = buildSecs(tr, cur);
  const feedback = cur?.err ?? (empty ? "No matching options" : null);
  const tone = cur?.err ? "text-[var(--color-error-text)]" : "text-text-small-strong";
  const enabled = secs.flatMap((s) => s.items).filter((i) => !i.dis);
  const open = secs.length > 0;
  const activeId = enabled.some((i) => i.id === activeKey) ? activeKey : (enabled[0]?.id ?? null);
  const pickEntry = (e: Entry | undefined) => {
    if (e?.pick && !e.dis && tr) p.onPick(e.pick, tr.start, tr.end);
  };
  useLayoutEffect(() => {
    errRef.current = p.onSessionError;
    const ref = p.actionRef;
    if (ref) {
      ref.current = (a) => {
        if (a === "close" && reqKey !== null) {
          setDismissed(triggerKey);
          setLookup(null);
          return true;
        }
        if (a === "pick" && reqKey !== null && cur === null) return true;
        if (!enabled.length) return false;
        const idx = enabled.findIndex((x) => x.id === activeId);
        const i = idx < 0 ? 0 : idx;
        if (a === "pick") pickEntry(enabled[i]);
        else {
          const d = a === "next" ? 1 : enabled.length - 1;
          setActiveKey(enabled[(i + d) % enabled.length]?.id ?? null);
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
    <div className={chips.length ? "flex flex-col gap-2" : "contents"}>
      {chips.length > 0 && (
        <ul aria-label="Selected topics" className="flex flex-wrap items-center gap-2">
          {chips.map((c) => (
            <li
              key={c.id}
              className="inline-flex min-w-0 items-center gap-1 rounded-[var(--cs-radius-control)]
                border border-[var(--cs-border)] bg-[var(--cs-surface)] pl-3 pr-1
                text-small text-[var(--cs-ink)]"
            >
              <span className="font-medium">{c.name}</span>
              <button
                type="button"
                disabled={p.disabled}
                aria-label={`Remove ${c.name}`}
                className="inline-flex size-8 shrink-0 items-center justify-center
                  rounded-[var(--cs-radius-chip)] text-small text-text-small-strong
                  hover:bg-[var(--cs-surface-muted)] disabled:text-text-disabled"
                onClick={() => {
                  p.onRemove(c.skill ? "skill" : "topic", c.key);
                }}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      {feedback && (
        <p role={cur?.err ? "alert" : "status"} className={`${POPOVER} p-3 text-small ${tone}`}>
          {feedback}
          {cur?.err === LIBRARY_ERROR && (
            <button
              type="button"
              className="cs-util-btn min-h-9"
              onClick={() => {
                retry((n) => n + 1);
              }}
            >
              Retry
            </button>
          )}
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
          className={`cs-palette-list ${POPOVER} mb-2! max-h-72 gap-1 p-2`}
        >
          {secs.map((secItem) => (
            <ListBoxSection key={secItem.heading} aria-label={secItem.heading}>
              <Header className="cs-palette-heading">{secItem.heading}</Header>
              {secItem.items.map((e) => {
                const act = activeId === e.id ? ACTIVE : OPT;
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
                    className={e.dis ? DISABLED : act}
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
