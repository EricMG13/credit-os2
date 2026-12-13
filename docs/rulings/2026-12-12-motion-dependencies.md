# Motion dependencies decision record (`motion`, `@animate-ui/react`)

date: 2026-12-12
by: user (owner rulings D598 "motion permitted", D639, D642, D643, D646, D647, D648)
branch: `claude/motion-s0` (S0a, PR #635); S0b follows

## Decision

1. **Add `motion` to `web/package.json` dependencies, exact pin.**
   - Version: **14.14.0, exact pin** (owner, D648), the last 14.x release. 15.0.2 was published
     2026-12-08; the move to 15 is considered on or after 2027-01-07 (30 days), as its own change
     that re-runs the S0 browser check and the bundle table. `@animate-ui/react` 2.5.1 accepts
     `motion ^14 || ^15`.
   - Licence: MIT. One runtime dependency, `framer-motion` at the same version, which brings
     `motion-dom` and `motion-utils`; all MIT. Peers `react` and `react-dom` 18 or 19 (repo: 19.3.0).
     The `remix` peer is optional, not installed and not used. Confirmed in S0a (2026-12-12): `npm ls` shows only `motion` 14.14.0 (deduped
     under `@animate-ui/react`); the lock adds `@animate-ui/react`, `framer-motion`, `motion`,
     `motion-dom` and `motion-utils`; `npm audit --omit=dev` exits 0.
2. **Add `@animate-ui/react` 2.5.1, exact pin.**
   - Licence: MIT + Commons Clause (`LICENSE.md` in the package, read 2026-12-12): use, modify and
     distribute "as part of an application, website, or product" is allowed, including commercially;
     selling or redistributing the components themselves in their original form is not. Credit OS2
     ships them compiled inside its own application bundle and does not sell or publish components.
     The licence text ships in `dist/THIRD-PARTY-NOTICES.md`, copied from `web/public/THIRD-PARTY-NOTICES.md`.
   - First published 2026-10-18. Peers used: `motion`, `react`, `react-dom`,
     `react-aria-components ^1.21` (repo: 1.22.1). Every other peer (`radix-ui`, `@base-ui/react`,
     `shiki`, `input-otp`, `@shadcn/react`, `embla-carousel`, `embla-carousel-react`,
     `@floating-ui/react`) is marked optional and is not installed. Confirmed in S0a (2026-12-12): none of them
     appears in `package-lock.json`.
3. **Import rules** (enforced by `web/scripts/motion-policy.test.mjs`, added in S0):
   - Allowed: `motion/react`; `@animate-ui/react/provider`;
     `@animate-ui/react/primitives/react-aria/<part>`; `@animate-ui/react/primitives/effects/<part>`;
     `@animate-ui/react/primitives/scroll-progress`.
   - Refused: `@animate-ui/react/primitives/radix-ui`, `/base-ui` (the app's one primitive library
     is React Aria); the `/primitives/react-aria` barrel (it re-exports all of
     `react-aria-components`); `AnimatePresence mode="popLayout"`, the view-transition API
     (`AnimateView`) and `/primitives/cursor`, because each adds a `<style>` element, which the
     content security policy forbids; `AnimatePresence mode="wait"`, because an exit followed by
     an enter runs past the 200 ms limit; any assignment to `MotionGlobalConfig.skipAnimations`
     other than `true` outside test files; a `motion.` element without a `data-motion` attribute;
     any import of the check page (`web/src/motion/probe/`) from application code.
4. **PR #625 (CSS tab underline), PR A (CSS `details` and shell rail) and PR B (trace tint) merge
   first, as they are** (D642). The strong-fits slices start from `main` after them and replace the
   tab underline and the `details` rule with Motion versions; PR B's trace tint stays CSS.
5. **Every native `<details>` (46) becomes the Animate UI React Aria Disclosure** (D646). The
   `details::details-content` rule and the `motion-none` class leave `web/src/index.css` in the last
   of those slices (S8). The closed panel stays mounted with `hidden="until-found"` so the browser's
   find-in-page still opens it (React Aria's `useDisclosure` does this; confirmed in S0a in Chromium: the closed
   panel stays mounted with `hidden="until-found"`; S3a records `beforematch`, Safari and Firefox).
6. **Chart draw-in duration** (D647): chosen from captures at 200 ms and 320 ms on a real chart,
   compared by `impeccable-motion-reviewer`. Chosen value: TO RECORD (slice S14). Clip reveal only,
   no scaling. If 320 ms is chosen it is the one timing above the 200 ms envelope, by D647.
7. **Adoption is conditional on the S0 check.** Before any other slice starts, S0 reads the
   14.14.0 packages and runs the browser checks listed under "Content security policy" and
   "Reduced motion" below. If any of them fails, neither package is merged and the plan is revised.
   Result: **GO** (owner, D729, 2026-12-12; candidate `d29a83219`, PR #635).

## Ladder: standard library, existing dependency, then new

| Need | Platform CSS / existing dependency | Why it is not enough |
| :--- | :--- | :--- |
| Shared-element slide | CSS anchor positioning (PR #625) | Works for one nav in browsers with anchor support; needs a hand-written rule per control and has no spring |
| Exit animation | React Aria `isExiting` with `tailwindcss-animate` (already used by the slide-out panel) | Covers React Aria overlays only; toasts, chips and plain elements unmount at once |
| Height open and close | `details::details-content` with `interpolate-size` (PR A) | Native `<details>` only; content React unmounts snaps shut; support varies by browser. Replaced everywhere by D646 |
| Scroll-in reveal | `IntersectionObserver` plus a CSS keyframe (`RevealFigure`) | Enough for a draw-in; kept as the fallback shape if the dependency is ever removed |
| Reorder (pinned issuers, screener and summary rows, D644 and D645) and scroll-linked progress | None in the repository; CSS scroll-driven animation is not available in every target browser | No reorder animation without measuring layout in script |

Conclusion: the platform covers parts of fits 1, 2, 4 and 7 and is already used for them. The owner
ruled (D639) to adopt the two packages and import Animate UI components directly rather than
re-building them. This record does not claim the platform could not do the work; it records that
the owner chose one library and one set of components over per-control CSS.

## Prior-art search record

- **This repository:** no animation library; `tailwindcss-animate` 1.0.7 (enter and exit utility
  classes); `web/src/components/chart/RevealFigure.tsx`; the CSS motion rules in `web/src/index.css`,
  `web/src/styles/clean-sheet*.css`.
- **Public GitHub** (coordinator, 2026-12-12, `gh search`, no issuer or business detail in any
  query). `gh search repos`, nine queries, no result for any: "AnimatePresence virtualized list
  exit", "motion react crossfade component", "highlight changed value flash react", "react pinned
  items watchlist strip", "reading progress bar react motion useScroll", "crossfade react motion",
  "flash on change react", "animate presence virtual list", "reading progress react".
  `gh search code` for `MotionGlobalConfig.skipAnimations` found four public setups that set the
  flag once in test or bootstrap code: twentyhq/twenty (`.storybook/vitest.setup.ts`),
  element-hq/element-web (`modules/banner/src/setupTests.ts`), getsentry/sentry
  (`static/app/bootstrap/commonInitialization.tsx`), kortix-ai/CompanyOS
  (`packages/ui/src/lib/reduced-motion.ts`). `gh search code` for "AnimatePresence
  useVirtualizer": no result.
- **Decision.** Adapt the pattern for the test-setup flag (set `true` once in test setup and before
  each test; the application sets it only when the reader prefers reduced motion). Build new, in
  this repository, the small parts over the two packages: the change mark, the cross-fade, the
  pinned-issuer strip, the reading-progress bar, the div grid and the policy script; no candidate
  was found for them. No line is copied from a found repository, so no licence was read; one is
  read before any line is copied.
- An empty search does not prove nothing exists.

## Bundle impact (TO MEASURE in S0b, when `MotionRoot` first imports the packages; S0a ships nothing to the product)

| File | Before raw / gzip-9 | After raw / gzip-9 |
| :--- | :--- | :--- |
| `dist/assets/index-*.js` (offline `file://` IIFE) | 1,486,464 B / 437,001 B | 1,491,222 B / 438,569 B |
| `dist/connected-assets/` entry chunk | 227,797 B / 71,040 B | 232,536 B / 72,772 B |
| `dist/connected-assets/ReportLibrary-*.js` (budget in `web/scripts/bundle-split.test.mjs`: at most 1,413,228 B raw, 428,890 B gzip-9) | 245,814 B / 82,128 B | 245,814 B / 82,138 B |

Animate UI imports the full `motion` component, so `LazyMotion` does not reduce the cost. No budget
is loosened to admit the packages; a breach goes to the owner.

## Content security policy and the offline build

- `web/index.html` and `web/connected.html` set
  `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'`
  (pinned by `web/scripts/policy.test.mjs`). The policy is not changed.
- `style-src 'self'` without `'unsafe-inline'` blocks `<style>` elements and `style` attributes in
  markup. Styles written through the CSSOM (`element.style`, `style.cssText`, React's `style` prop)
  and Web Animations are not blocked. Motion and the Animate UI parts in the allowed list write
  styles only that way (tarballs of `framer-motion` 15.0.2, `motion-dom` 15.0.2 and
  `@animate-ui/react` 2.5.1 read 2026-12-12). **The pinned version 14.14.0 was read in S0a:** `<style>` creation only in `PopChild` (`popLayout`),
  `motion-dom` view transitions, the separate `AnimateView` entry and the Animate UI cursor; no `eval`
  and no `new Function` (Confirmed in S0a (2026-12-12)). The three paths that create a `<style>` element are refused above.
- Browser check (S0), on a check page built with the same policy in both forms the application
  ships (served module, and the classic script opened from disk), into a temporary directory; the
  page is never part of `dist/` and is imported by neither entry. Zero
  `securitypolicyviolation` events and no `<style>` element added, for each of:

  | Case | Result |
  | :--- | :--- |
  | `layout` | Confirmed S0a: zero violations, no `<style>` added, served and `file://` |
  | `layoutId` | Confirmed S0a: zero violations, no `<style>` added, served and `file://` |
  | exit (`AnimatePresence`, default mode) | Confirmed S0a: zero violations, no `<style>` added, served and `file://` |
  | custom property read through `calc()` in `color-mix` | Confirmed S0a: zero violations, no `<style>` added, served and `file://` |
  | Animate UI React Aria Disclosure | Confirmed S0a: zero violations, no `<style>` added, served and `file://` |
- No `eval` and no `new Function` in the read packages (15.0.2 and 14.14.0; see above), so `script-src 'self'` holds.
- No network use at run time: both packages are compiled into the bundle by
  `web/scripts/build.mjs`; `connect-src 'none'` is unaffected. The offline build stays one classic
  IIFE script (`bundle-split.test.mjs`).
- Nothing renders on a server: purpose reports and exports print the live page, so no `style`
  attribute reaches markup.

## Reduced motion

`MotionConfig reducedMotion="user"` stops transform and layout animation and still animates opacity,
and the stylesheet's `prefers-reduced-motion` rule does not reach script animation. The provider in
`web/src/motion/` therefore also skips every animation when the user prefers reduced motion.

- The provider reads the preference before the first render and sets
  `MotionGlobalConfig.skipAnimations = true` then, so the first paint starts nothing. It sets `true`
  again if the preference turns on later. **It never sets `false`:** a reader who turns the
  preference off sees animation after a reload. The test setup sets `true` at load and before each
  test.
- `document.getAnimations()` is not the check: it lists CSS and Web Animations only, and Motion
  drives layout, shared-element, `left`/`width` and custom-property animation from
  script. The check is a frame-sampling probe (`web/scripts/motion-probe.mjs`, S0) that compares
  computed transform, opacity, clip, geometry and style changes across about 30 frames. It has to
  report movement on four known script-driven cases and a staggered group before a "nothing moves" result is accepted.
  Result under reduced motion, first paint included: still on the matrix page in both forms (Confirmed in S0a (2026-12-12);
  a mount uses `mountInitial` so its `initial` is not painted, D723; one first-frame sampling race in
  the probe itself is fixed in S0b, D729).

## Print

Nothing may print mid-animation. `web/src/pages/connected/export/reportExport.css` held the only
`@media print` block and resets no script animation. S0 adds one rule (`web/src/motion/motion.css`):
every element the application animates carries `data-motion`, and in print its opacity, transform
and clip are forced to rest with `!important`, which outranks inline styles and running
animations; change marks and leaving elements are not drawn. Result of the mid-animation print
check: opacity 1, no transform, no clip, mark and leaving element not drawn, both forms (Confirmed in S0a (2026-12-12)). Values written as `left`, `width` or a custom property
cannot be reset by a stylesheet; what prints in the 200 ms after such a change is TO RECORD from
the slices that use them.

## Conditions and removal

- Exact pins (`motion` 14.14.0, `@animate-ui/react` 2.5.1); an upgrade of either package, including
  the move to `motion` 15 after 2027-01-07, re-runs the S0 browser check and the bundle table.
- The work PC installs npm packages only from its approved route; TO CONFIRM by the owner that both
  packages can be installed there before go-live.
- Removal path: every use goes through `web/src/motion/` tokens and the listed import paths; the CSS
  versions replaced by this work (PR #625, PR A's `details` rule, `RevealFigure`) remain in git
  history as the fallback. Native `<details>` is the fallback for the disclosure.

Not verified: every TO MEASURE, TO FILL, TO CONFIRM and TO RECORD field above; the packages' behaviour
under the policy in a browser; `motion` 14.14.0 itself (tarball and API; the reading was of 15.0.2);
Animate UI's disclosure and find-in-page behaviour; that the print rule outranks a running animation in
each target browser; that the probe's sampled properties cover every way `motion` writes to the page;
transitive licences beyond the `license` fields read from the registry; the licences of the four
repositories the search found (nothing is copied from them); no install or build was run for this draft.
