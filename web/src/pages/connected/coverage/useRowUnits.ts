import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type RefCallback,
} from "react";
import { gridReserve, layoutRows, type CardId } from "../coverageBento/layoutRows";
import type { PanelId } from "../coverageBento/layoutModel";

type Heights = Partial<Record<CardId, number>>;

const sameHeights = (a: Heights, b: Heights): boolean => {
  const keys = Object.keys(b) as CardId[];
  return Object.keys(a).length === keys.length && keys.every((key) => a[key] === b[key]);
};

const pixels = (value: string): number => Number.parseFloat(value) || 0;

/**
 * The height a card needs for the content wrapper `el`: the wrapper's own height (it is never stretched, so
 * it is the content's natural height) plus what the card adds around it. When the wrapper sits straight in the
 * card, that is the card's computed padding and border; when it sits in a scroll box inside the card (a side
 * card's body), it is the card's height less that box's, which holds the heading, chips, gaps, padding, border.
 */
function naturalHeight(el: HTMLElement): number {
  const card = el.closest("section");
  const box = el.parentElement;
  if (!card || !box) return el.offsetHeight;
  const view = el.ownerDocument.defaultView;
  if (!view) return el.offsetHeight;
  if (box === card) {
    const style = view.getComputedStyle(card);
    return (
      el.offsetHeight +
      pixels(style.paddingTop) +
      pixels(style.paddingBottom) +
      pixels(style.borderTopWidth) +
      pixels(style.borderBottomWidth)
    );
  }
  return el.offsetHeight + card.offsetHeight - box.clientHeight;
}

/** The measured heights as an external store: set only when a value changed, so reading again is cheap. */
function heightStore() {
  let heights: Heights = {};
  const listeners = new Set<() => void>();
  return {
    get: () => heights,
    subscribe: (listener: () => void) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    set: (next: Heights) => {
      if (sameHeights(heights, next)) return;
      heights = next;
      for (const listener of listeners) listener();
    },
  };
}

/**
 * Row units for the Coverage bento cards (plan 3.1, 3.8). `measure(id)` is the ref of a card's content wrapper;
 * every card with a wrapper is drawn and gets its units from `layoutRows`. Heights are read before paint
 * after each render, when a wrapper resizes, and when the window does. Where the browser has no
 * ResizeObserver (jsdom) only the render and window reads happen.
 */
export function useRowUnits(expanded: PanelId | null): {
  rows: Partial<Record<CardId, number>>;
  /** Rows to keep empty under the grid card (see `gridReserve`). */
  reserve: number;
  measure: (id: CardId) => RefCallback<HTMLElement>;
} {
  const wrappers = useRef(new Map<CardId, HTMLElement>());
  const callbacks = useRef(new Map<CardId, RefCallback<HTMLElement>>());
  const observer = useRef<ResizeObserver | null>(null);
  const [store] = useState(heightStore);
  const heights = useSyncExternalStore(store.subscribe, store.get);

  const read = useCallback(() => {
    const next: Heights = {};
    for (const [id, el] of wrappers.current) next[id] = naturalHeight(el);
    store.set(next);
  }, [store]);

  const measure = useCallback((id: CardId): RefCallback<HTMLElement> => {
    const known = callbacks.current.get(id);
    if (known) return known;
    const made: RefCallback<HTMLElement> = (el) => {
      const old = wrappers.current.get(id);
      if (old && old !== el) observer.current?.unobserve(old);
      if (el) {
        wrappers.current.set(id, el);
        observer.current?.observe(el);
      } else {
        wrappers.current.delete(id);
      }
    };
    callbacks.current.set(id, made);
    return made;
  }, []);

  useLayoutEffect(() => {
    if (typeof ResizeObserver !== "undefined") {
      const watcher = new ResizeObserver(read);
      observer.current = watcher;
      for (const el of wrappers.current.values()) watcher.observe(el);
    }
    window.addEventListener("resize", read);
    return () => {
      window.removeEventListener("resize", read);
      observer.current?.disconnect();
      observer.current = null;
    };
  }, [read]);

  // Cards come and go with the page's state: read again after every render (a no-op when nothing moved).
  useLayoutEffect(read);

  const rows = layoutRows(heights);
  return { rows, reserve: gridReserve(rows, expanded), measure };
}
