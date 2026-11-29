// The live page's logos: each source's logo is asked of the service at most once while the page
// is open, however often the snapshot is read again. A logo the service does not hold (404) or an
// answer that is no logo is remembered as "none", while transient failures (401/408/429/5xx,
// timeouts, network errors) and `<img>` decode failures are tracked as retryable for `retryFailed()`
// on routine refreshes or `reset()` on profile changes. A request given up because the page went is
// not remembered, and is asked again when the page comes back. At most four requests are out at a
// time; the rest wait their turn. Nothing here is awaited by the feed: a tile draws its letters
// until its own logo arrives.
import type { LogoStore } from "../logos";
import { readLogo, type LogoRead } from "./service";

/** Requests out at once. */
export const LOGOS_AT_ONCE = 4;

export class LiveLogos implements LogoStore {
  /** What is known: a same-origin logo URL, or null for none. An id not here is not known yet. */
  private readonly known = new Map<string, string | null>();
  private readonly asked = new Set<string>();
  private readonly retryable = new Set<string>();
  private readonly waiting: string[] = [];
  private readonly listeners = new Map<string, Set<() => void>>();
  private flying = 0;
  private generation = 0;
  private revision = 0;
  private opened = false;
  private stop = new AbortController();

  /** The page is drawn: requests may go out, and what was given up when it last went is asked again. */
  open() {
    this.opened = true;
    this.stop = new AbortController();
    this.next();
  }

  /** The page has gone: what is out is given up, and nothing more goes out. */
  close() {
    this.opened = false;
    this.stop.abort();
  }

  read = (id: string): string | null => this.known.get(id) ?? null;

  want = (id: string) => {
    if (this.asked.has(id)) return;
    this.asked.add(id);
    this.waiting.push(id);
    this.next();
  };

  subscribe = (id: string, listener: () => void) => {
    const held = this.listeners.get(id) ?? new Set();
    this.listeners.set(id, held.add(listener));
    return () => {
      held.delete(listener);
    };
  };

  broken = (id: string) => {
    if (this.known.get(id) == null) return;
    this.retryable.add(id);
    this.known.set(id, null);
    this.tell(id);
  };

  /** Retries only transient or broken logos while retaining already-loaded icons. */
  retryFailed() {
    if (this.retryable.size === 0) return;
    this.revision += 1;
    const ids = Array.from(this.retryable);
    this.retryable.clear();
    for (const id of ids) {
      this.asked.delete(id);
      this.known.delete(id);
    }
    for (const id of ids) {
      if ((this.listeners.get(id)?.size ?? 0) > 0) this.want(id);
    }
  }

  /** Drops all cached logo state and re-queues active listeners for a new profile/session. */
  reset() {
    this.generation += 1;
    this.revision += 1;
    this.stop.abort();
    if (this.opened) this.stop = new AbortController();
    const hadUrl: string[] = [];
    for (const [id, url] of this.known) {
      if (url !== null) hadUrl.push(id);
    }
    this.known.clear();
    this.asked.clear();
    this.retryable.clear();
    this.waiting.length = 0;
    for (const id of hadUrl) this.tell(id);
    for (const [id, held] of this.listeners) {
      if (held.size > 0) this.want(id);
    }
  }

  private tell(id: string) {
    for (const listener of this.listeners.get(id) ?? []) listener();
  }

  private next() {
    while (this.opened && !this.stop.signal.aborted && this.flying < LOGOS_AT_ONCE) {
      const id = this.waiting.shift();
      if (id === undefined) return;
      this.flying += 1;
      void this.ask(id, this.stop.signal, this.generation, this.revision);
    }
  }

  private async ask(id: string, stop: AbortSignal, gen: number, rev: number) {
    let reply: LogoRead;
    try {
      reply = await readLogo(id, stop, rev);
    } finally {
      this.flying -= 1;
    }
    if (gen !== this.generation) {
      this.next();
      return;
    }
    if (stop.aborted || reply.kind === "aborted") {
      // Given up, not answered: it waits to be asked again.
      if (!this.waiting.includes(id)) this.waiting.push(id);
      this.next();
      return;
    }
    if (reply.kind === "ok") {
      this.retryable.delete(id);
      this.known.set(id, reply.url);
      this.tell(id);
    } else if (reply.kind === "transient") {
      this.retryable.add(id);
      this.known.set(id, null);
    } else {
      this.retryable.delete(id);
      this.known.set(id, null);
    }
    this.next();
  }
}
