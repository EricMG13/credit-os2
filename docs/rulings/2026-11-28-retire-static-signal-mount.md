# Retire Static `#/signal` Mount (`D-02`, Narrow Amendment to `R10`)

by: user
date: 2026-11-28

This is a routing and packaging decision record. It carries no `lifts:` or `configs:` line; the
standing paid-run pause is untouched.

## Decision (`D-02`)

Amends `R10` (`OQ-01`) solely with respect to the static `#/signal` mount in `web/index.html`:

1. **Signal is connected-only (`/signal`).** Signal runs solely as the live connected application
   route (`/signal`, rendered by `SignalLive` inside `ConnectedApp`, backed by the embedded
   `react_frontend` server including loopback `--local-user` offline work-PC mode per `D-01`).
2. **Retire the static `#/signal` mount.** Remove Signal from the static `web/index.html` app
   routing (`BARE_GROUP` in `web/src/App.tsx`, `signalRoutes` / `readSignal` in
   `web/src/pages/route-table.ts`), static `Shell` rail (`ITEMS` in `web/src/shell/Shell.tsx`),
   static `data.js` generation and reader (`SLICE_KEYS` in `web/src/data.ts`, `GROUPS` in
   `web/scripts/fixture-data.mjs`), and static `open-from-disk.mjs` route visits. Static
   `#/signal` and `#/signal/*` addresses resolve to `"Page not found"`.
3. **Preserve everything else.** Static Library, Model, and Run design-reference pages in
   `web/index.html` remain intact under `R10`, and all shared Signal components under
   `web/src/pages/signal/` required by `SignalLive.tsx` remain in place.
