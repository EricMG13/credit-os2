import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { cx } from "@/utils/cx";
import { serviceText } from "../api";
import type { QueryPayload } from "./workbenchTypes";

const labels = {
  ok: "",
  empty: "No Signal stories in scope",
  stale: "Signal stories may be out of date",
  locked: "Signal locked",
  disconnected: "Signal disconnected",
  disabled: "Signal disabled",
};
const linkCls = "inline-flex min-h-8 items-center text-text-link hover:underline";

export function ScopedSignalStrip({
  signalState,
  signalStories = {},
  className,
}: Pick<QueryPayload, "signalState" | "signalStories"> & { className?: string }) {
  const [show, setShow] = useState(false);
  if (signalState == null) return null;
  const entries = Object.entries(signalStories);
  const count = entries.reduce((sum, [, item]) => sum + item.count7d, 0);
  const available = ["ok", "empty", "stale"].includes(signalState);
  const badge = labels[signalState === "ok" && count === 0 ? "empty" : signalState];
  const previews = entries
    .flatMap(([key, { stories, name }]) => stories.map((s, idx) => ({ ...s, key, name, idx })))
    // Same-date ties break by issuer key, then story order, so the six do not depend on the
    // order the service lists issuers in.
    .sort(
      (a, b) =>
        (b.date ?? "").localeCompare(a.date ?? "") || a.key.localeCompare(b.key) || a.idx - b.idx,
    )
    .slice(0, 6);
  const toggle = setShow.bind(null, !show);
  return (
    <section className={cx("cs-cov-card min-w-0", className)} aria-label="Scoped Signal">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h3 className="font-semibold">Signal</h3>
        <span className="text-small text-text-small-strong tabular-nums">
          {available ? count : "–"} {available && count === 1 ? "story" : "stories"} in 7 days
        </span>
        {badge && <Badge>{badge}</Badge>}
        <a className={`ml-auto text-small ${linkCls}`} href="/signal">
          Open Signal →
        </a>
        {previews.length > 0 && (
          <Button size="sm" color="tertiary" aria-expanded={show} onPress={toggle}>
            {show ? "Hide previews" : "Show previews"}
          </Button>
        )}
      </div>
      {show && (
        <ul className="mt-3 divide-y divide-border-hairline text-small">
          {previews.map(({ key, name, id, headline, title, date, idx }) => (
            <li
              key={`${key}:${String(id ?? idx)}`}
              className="flex flex-wrap items-baseline gap-x-3 py-2"
            >
              <a className={linkCls} href={`/coverage?issuer=${encodeURIComponent(key)}`}>
                {serviceText(name || "–")}
              </a>
              <span>{serviceText(headline || title || "–")}</span>
              <time className="ml-auto tabular-nums">{serviceText(date?.slice(0, 10) || "–")}</time>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
