# Design system

> **Token register only.** The owner replaced this design on 2026-11-24 and the rebuilt screens
> merged on 2026-11-25; `DESIGN.md` at the repo root is the authority. The token tables below carry
> the current values because tests parse them. Where any remaining prose disagrees with
> `DESIGN.md`, `DESIGN.md` wins.

Version 0.8, 2026-11-13, with the owner's rulings at reviews 1 and 2, the source-look
instruction and the rules from the owner's own prompts applied (step D0 of the
[design track plan](../superpowers/plans/2026-11-13-design-track.md);
[decision 0003](../decisions/0003-design-track.md) governs).

This page owns the tokens, the status shapes, how a gap, a withheld value and a blocked module
look, and motion. Which component presents which kind of information is owned by the
[component map](component-map.md).

**Rendered system:** [Claude Design project](https://claude.ai/design/p/9cd0f670-7c22-43e5-b09b-ace684186879?file=Design+System.dc.html).
Standalone Claude Design has announced that its tools stop working by 2026-12-14, so this page
holds every value the build needs.

## Colour roles

### Surface

| Token | Hex | Brand step | Use |
| :--- | :--- | :--- | :--- |
| `surface-canvas` | `#FAFAFA` | Violet L9 | Page background |
| `surface-card` | `#FFFFFF` | White | Cards, tiles, inputs, drawers |
| `surface-subtle` | `#F4F4F5` | Neutral L9 | Row and item hover, disabled field, switch track |
| `surface-selected` | `#EFF6FF` | Blue 50 | Selected navigation item, subtle action fill |
| `surface-inverse` | `#0A0A0A` | Navy | Tooltip; the bottom line band, with white text (review 2, ruling 6) |

### Text

| Token | Hex | Brand step | Use |
| :--- | :--- | :--- | :--- |
| `text-primary` | `#0A0A0A` | Navy | Headings, body, figures |
| `text-secondary` | `#52525B` | Neutral D5 | Supporting prose, neutral badge text |
| `text-tertiary` | `#27272A` | Proposed | Captions, column headers, hints, "n.a." (near-black, G-18; proposed, S1) |
| `text-disabled` | `#686872` | Proposed | Disabled controls only (4.5:1 on every ground; proposed, S1) |
| `text-on-action` | `#FFFFFF` | White | Label on a filled button |
| `text-link` | `#1D4ED8` | Blue 700 | Links, tertiary buttons, selected tab |

### Action, hover and focus

| Token | Hex | Brand step | Use |
| :--- | :--- | :--- | :--- |
| `action` | `#1D4ED8` | Blue 700 | Primary button, selected state, progress fill |
| `action-hover` | `#1E40AF` | Blue 800 | Primary button hover |
| `action-pressed` | `#1E3A8A` | Blue 900 | Primary button pressed |
| `action-subtle` | `#EFF6FF` | Blue 50 | Tertiary button hover, running badge fill |
| `action-subtle-hover` | `#DBEAFE` | Blue 100 | Running badge edge |
| `action-disabled` | `#E4E4E7` | Neutral L8 | Disabled button fill |
| `focus` | `#1D4ED8` | Blue 700 | Focus ring colour on light surfaces. Pieces written here draw it 2px wide with a 2px offset; a source component keeps its own ring width |
| `focus-inverse` | `#93C5FD` | Blue 300 | Focus ring colour on Navy |

Hover on a neutral surface (table row, navigation item, secondary button) is `surface-subtle`.

### Border

| Token | Hex | Brand step | Use |
| :--- | :--- | :--- | :--- |
| `border-subtle` | `#E4E4E7` | Violet L7 | Card and tile edge (decorative) |
| `border-hairline` | `#E4E4E7` | Neutral L8 | Row dividers (decorative) |
| `border-control` | `#71717A` | Neutral D1 | Edge colour of inputs and the secondary button; chart baseline |
| `border-container` | `#D4D4D8` | Neutral L6 | A source's stronger container border: alert, featured icon, file icon (decorative) |
| `connector` | `#A1A1AA` | Neutral L4 | Connector dots and lines between entries of an activity feed or timeline (decorative) |
| `border-gap` | `#8E8E96` | Violet D2 | Dashed edge of a gap state (3.71:1 on white) |
| `border-strong` | `#0A0A0A` | Navy | Rare emphasis |

### Status

Each status is a text colour on its own tinted fill, with a fixed shape.

| Status | Shape | Text | Fill | Edge | Mark |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Success | Filled circle | `#1E40AF` Blue 800 | `#EFF6FF` Blue 50 | `#BFDBFE` Blue 200 | `#1D4ED8` Blue 700 |
| Warning | Triangle | `#9A3412` Orange D6 | `#FFF7ED` Orange L9 | `#FED7AA` Orange L6 | `#EA580C` Orange D4 |
| Error | Diamond | `#991B1B` Melon D4 | `#FEF2F2` Melon L9 | `#FECACA` Melon L6 | `#DC2626` Melon D3 |
| Info | Ring | `#334155` Slate 700 | `#E9EEF4` Slate tint | `#CBD5E1` Slate 300 | `#475569` Slate 600 |

The destructive button is white on Error text colour `#8E413E`.

### Gap states

A gap is not an error and never wears a status colour. The one place a status colour sits
beside a gap is the severity rating in the Evidence gap register (see the Gap severity set):
it rates how much the gap matters, and the gap itself keeps its own form.

| State | Wording | Drawn as |
| :--- | :--- | :--- |
| Gap | "Not established for this run" | A hatched dashed panel: diagonal white and `#F6F5FF` hatch, 1px dashed `#827BCC` edge, violet text `#52525B` (Violet D5), dashed ring. The inline badge form (same text, edge and ring) appears only in a table cell or on a chart |
| Blocked module | "Not assessable" | Neutral badge (`#474A4F` on `#F4F4F5`) with a slashed circle, always with one sentence saying why |
| Missing figure | "n.a." | The text itself in `text-tertiary`, right-aligned like a number. Never 0, never a badge |
| Missing value in a chart | "n.a." | No mark is drawn. A bar slot stays empty with "n.a." in `text-tertiary` on the baseline; a line breaks and is not joined across the gap. Never drawn at zero |
| Withheld value | "Withheld" | A short neutral striped bar where the figure would be, with a neutral badge |
| No runs yet, no earlier run | A sentence and, where one exists, the next action | The source's empty state with its featured icon |

### Run states

| State | Colour family | Shape |
| :--- | :--- | :--- |
| Queued | Neutral | Ring |
| Running | Action (`#001AFF` on `#E5E8FF`) | Half-filled circle, with a pulsing halo while live |
| Finished | Success | Filled circle |
| Failed | Error | Diamond |
| Capped | Warning | Triangle |
| Rejected | Neutral | Cross |
| Interrupted | Warning | Pause bars |

Seven states, seven shapes. Running and Finished differ by shape, so they still differ when the
pulse is off under reduced motion. A queued module also shows the CSS shimmer where its result
will appear (see Motion). The slashed circle belongs to "Not assessable" alone and the dashed
ring to a gap alone.

## Contrast

WCAG 2.1 relative-luminance ratios, computed by script on 2026-11-13. Text needs 4.5:1; large
text, interface marks and focus indicators need 3:1.

| Pair | Foreground | Background | Ratio | Needs | Result |
| :--- | :--- | :--- | ---: | ---: | :--- |
| Primary text on card | `#000533` | `#FFFFFF` | 19.64 | 4.5 | AAA |
| Primary text on canvas | `#000533` | `#F6F5FF` | 18.16 | 4.5 | AAA |
| Primary text on subtle | `#000533` | `#F4F4F5` | 17.86 | 4.5 | AAA |
| Primary text on selected | `#000533` | `#E5E8FF` | 16.19 | 4.5 | AAA |
| Secondary text on card | `#474A4F` | `#FFFFFF` | 8.90 | 4.5 | AAA |
| Secondary text on subtle | `#474A4F` | `#F4F4F5` | 8.09 | 4.5 | AAA |
| Tertiary text on card | `#63676E` | `#FFFFFF` | 5.68 | 4.5 | AA |
| Tertiary text on canvas | `#63676E` | `#F6F5FF` | 5.26 | 4.5 | AA |
| Tertiary text on subtle | `#63676E` | `#F4F4F5` | 5.17 | 4.5 | AA |
| Button label on action | `#FFFFFF` | `#001AFF` | 8.10 | 4.5 | AAA |
| Button label on hover | `#FFFFFF` | `#0015CC` | 10.61 | 4.5 | AAA |
| Button label on pressed | `#FFFFFF` | `#001099` | 13.69 | 4.5 | AAA |
| Destructive button label | `#FFFFFF` | `#8E413E` | 7.06 | 4.5 | AAA |
| Link on card | `#001AFF` | `#FFFFFF` | 8.10 | 4.5 | AAA |
| Link on canvas | `#001AFF` | `#F6F5FF` | 7.49 | 4.5 | AAA |
| Link on subtle | `#001AFF` | `#F4F4F5` | 7.37 | 4.5 | AAA |
| Selected text on selected | `#001AFF` | `#E5E8FF` | 6.68 | 4.5 | AA |
| Text on inverse | `#FFFFFF` | `#000533` | 19.64 | 4.5 | AAA |
| Success text on fill | `#0C6639` | `#E8FFF4` | 6.74 | 4.5 | AA |
| Success text on card | `#0C6639` | `#FFFFFF` | 7.06 | 4.5 | AAA |
| Warning text on fill | `#664F00` | `#FFF9E5` | 7.43 | 4.5 | AAA |
| Error text on fill | `#8E413E` | `#FDF0F0` | 6.35 | 4.5 | AA |
| Error text on card | `#8E413E` | `#FFFFFF` | 7.06 | 4.5 | AAA |
| Info text on fill | `#1E5566` | `#EDFBFF` | 7.79 | 4.5 | AAA |
| Gap text on card | `#514D80` | `#FFFFFF` | 7.71 | 4.5 | AAA |
| Gap text on canvas | `#514D80` | `#F6F5FF` | 7.13 | 4.5 | AAA |
| Control border on card | `#7F848D` | `#FFFFFF` | 3.76 | 3 | Pass |
| Control border on subtle | `#7F848D` | `#F4F4F5` | 3.42 | 3 | Pass |
| Focus ring on card | `#001AFF` | `#FFFFFF` | 8.10 | 3 | Pass |
| Focus ring on inverse | `#4AD4FF` | `#000533` | 11.36 | 3 | Pass |
| Success mark on fill | `#0F8048` | `#E8FFF4` | 4.77 | 3 | Pass |
| Warning mark on fill | `#997700` | `#FFF9E5` | 3.99 | 3 | Pass |
| Error mark on fill | `#A54C48` | `#FDF0F0` | 5.07 | 3 | Pass |
| Info mark on fill | `#2C7F99` | `#EDFBFF` | 4.31 | 3 | Pass |
| Gap edge on card | `#827BCC` | `#FFFFFF` | 3.71 | 3 | Pass |
| Gap edge on canvas | `#827BCC` | `#F6F5FF` | 3.44 | 3 | Pass |
| Heat grid label on step 1 | `#000533` | `#99A3FF` | 8.45 | 4.5 | AAA |
| Heat grid label on step 2 | `#000533` | `#6676FF` | 5.24 | 4.5 | AA |
| Heat grid label on step 3 | `#FFFFFF` | `#3348FF` | 5.98 | 4.5 | AA |
| Heat grid label on step 4 | `#FFFFFF` | `#001AFF` | 8.10 | 4.5 | AAA |
| Heat grid label on step 5 | `#FFFFFF` | `#0012B2` | 12.14 | 4.5 | AAA |
| Container border on card | `#D1D4D8` | `#FFFFFF` | 1.49 | none | Decorative |
| Container border on canvas | `#D1D4D8` | `#F6F5FF` | 1.38 | none | Decorative |
| Connector on card | `#BBBEC4` | `#FFFFFF` | 1.86 | none | Decorative |
| Connector on canvas | `#BBBEC4` | `#F6F5FF` | 1.72 | none | Decorative |

The gap edge was Violet L2 (2.01:1 on white) in version 0.1 and is now Violet D2. A heat grid
cell label is Navy on the two lightest steps of the magnitude scale and white on the three
darkest; white on step 2 would be 3.75:1 and is not used.

Deliberately outside the table:

- `text-disabled` `#A4A9B1` on white is 2.36:1. WCAG exempts inactive controls; it is used for
  nothing else.
- `border-subtle` and `border-hairline` are decorative (1.3:1), as are `border-container` and
  `connector` in the last four rows of the table. No meaning depends on any of them: a
  container's edge and a connector only group what the text and the status shape already say.
- The seven bright secondaries (Green `#1EFF8F`, Yellow `#EAFF00`, Gold `#FFE900`, Cyan
  `#4AD4FF`, Orange `#FFC600`, Violet `#A29AFF`, Reef `#FF7C56`) are all below 3:1 on white.
  They are never text or thin lines on a light surface. Cyan is used once, as the focus ring
  on Navy.

## Type

Three families, all under the SIL Open Font License 1.1, so their files can be committed and
served from `'self'`.

| Family | Role | Weights |
| :--- | :--- | :--- |
| Schibsted Grotesk | Headings | 600, 700 |
| Geist | Body, interface, figures (tabular numerals) | 400, 500, 600 |
| Geist Mono | Evidence page and trace drawer only: ids, hashes, file names | 400, 500 |

Fallback stack: `system-ui, sans-serif`; `ui-monospace, monospace` for mono.

| Token | Size / line | Weight | Family | Tracking | Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `display` | 44 / 48 | 600 | Geist | -0.02em | Issuer name on a library cover |
| `h1` | 32 / 38 | 600 | Geist | -0.02em | Page title |
| `h2` | 24 / 30 | 600 | Geist | -0.015em | Section title |
| `h3` | 20 / 28 | 600 | Geist | -0.01em | Bottom line, card title |
| `h4` | 18 / 26 | 600 | Geist | 0 | Sub-section, tile title |
| `lead` | 18 / 28 | 400 | Geist | 0 | Verdict and opening paragraph |
| `body` | 15 / 24 | 400 | Geist | 0 | Prose |
| `small` | 14 / 22 | 400 | Geist | 0 | Supporting notes; text in pieces written here |
| `caption` | 12 / 16 | 500 | Geist | 0 | Labels above a figure; the gap badge |
| `metric` | 36 / 40 | 500 | Geist, tabular | -0.02em | Headline figure on a metric tile |
| `mono` | 13 / 20 | 400 | Geist Mono | 0 | Evidence identifiers |

The scale sets page text and the pieces written here. A page title is `h1` even inside a
source's page header, and judgement prose (key findings, contrary evidence, what would change
the view) is `body` even inside a source component (review 2, ruling 2). Any other text inside
a source component (a table cell, a badge, a button, a hint, a module item, a limitation)
keeps the source's own sizes, in these families.

Sentence case everywhere. Prose columns are capped near 72 characters. Figures in tables are
right-aligned with tabular numerals. Nothing written here is set below 13px.

## Space, radius, elevation, borders

**Spacing** (base 4): 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96.
Page gutter 32, card padding 32, tile padding 24, gap between cards 24, gap between sections 64.
These, and the radius, elevation and border values below, are for pieces written here and for
page layout only (see "What this system supplies").

| Radius token | Value | Use |
| :--- | :--- | :--- |
| `radius-xs` | 6px | Skeleton block |
| `radius-sm` | 8px | Small pieces written here (trace control hit area, chart tooltip) |
| `radius-md` | 12px | Tiles, gap panels |
| `radius-lg` | 20px | Cards |
| `radius-full` | 999px | Status shapes, gap badge, withheld bar |

| Elevation token | Value | Use |
| :--- | :--- | :--- |
| `shadow-1` | `0 0 0 0 rgba(10, 10, 10, 0)` | Card at rest |
| `shadow-2` | `0 8px 24px rgba(10, 10, 10, 0.08), 0 1px 2px rgba(10, 10, 10, 0.04)` | Chart tooltip |

Shadows are Navy at low alpha. Depth separates layers and never decorates. A source drawer,
modal or menu keeps its source's own shadow.

**Borders** on pieces written here: 1px; 2px for the focus ring; dashed only for a gap. A
source component keeps its own border widths in this system's border colours.

## Icons

- Set: Untitled UI Icons (line style), used only through the `@untitledui/icons` npm package
  the base components already import. No icon file is committed (ruling 5). Source:
  <https://www.untitledui.com/free-icons>.
- Sizes: an icon inside a source component keeps the source's size. In pieces written here,
  16 beside `small` text and 20 beside `body` text.
- Icons inherit the text colour. An icon never stands without a label, except the trace
  control, which carries an accessible name.
- The eleven status shapes (filled circle, half-filled circle, ring, dashed ring, slashed circle,
  triangle, diamond, square, cross, pause bars, hollow square) are part of this system and are
  drawn in CSS, 10px; they are not taken from the icon set.
- The Claude Design page draws icons and the logo symbol as placeholders. The predecessor's
  symbol file is committed at step D2a (ruling 10); the wordmark is not.

## Components

This table names, for each base component, the variants and states this system uses, the
colours they take, and the live page it is built from (read 2026-11-13). Which component presents which
kind of information (metrics, facts, dated records, activity, statements and the rest) is the
[component map](component-map.md)'s; it is not restated here. "UUI" is Untitled UI React (MIT,
copied in with `npx untitledui@latest add <name>`), built on React Aria, the one primitive
library (ruling 3).

Every source component follows the source-look rule in "What this system supplies" above: its
design is its source page's, in this system's colours and typefaces. That holds equally for a
Shadcnblocks piece redrawn on React Aria, which is redrawn to look like its source page.

| Component | Variants and states in this system | Source |
| :--- | :--- | :--- |
| Button | `primary`, `secondary`, `tertiary`, `primary-destructive`; the source's sizes (`sm` to `xl`; `md` by default here); hover, pressed, focus, disabled, loading | UUI <https://www.untitledui.com/react/components/buttons> |
| Input | Label, hint, error with message, disabled; the source's `md` size | UUI <https://www.untitledui.com/react/components/inputs> |
| Select | Default, focus, disabled, invalid | UUI <https://www.untitledui.com/react/components/select> |
| File upload | Drop zone; per-file progress, complete, failed with retry | UUI <https://www.untitledui.com/react/components/file-uploaders> |
| Tabs | Selected in Ultramarine with a 2px line (underline when horizontal, side line when vertical); hover changes the text colour only; count badge neutral | UUI <https://www.untitledui.com/react/components/tabs> |
| Chart or Table toggle | The source's joined button group, single selection, with the selected segment as the source shows it, in these colours | UUI <https://www.untitledui.com/react/components/button-groups> |
| Sidebar navigation | Light, in the variant the map names; selected item `surface-selected` with Ultramarine text and icon, hover `surface-subtle`, counts as neutral count badges | UUI <https://www.untitledui.com/react/components/sidebar-navigations> |
| Card and tile | Card (`radius-lg`, padding 32, `shadow-1`) and tile (`radius-md`, padding 24), written here on the tokens. A card may hold a group of source components or a chart. A metric is the source's metric card, one card per metric, never a joined strip | This system; metric card UUI <https://www.untitledui.com/react/components/metrics> |
| Table | Divider-line style; `md` rows on findings pages and `sm` rows for the dense audit tables on Evidence and the source rows in Signal settings; sortable heads; row hover `surface-subtle`; figures right-aligned with tabular numerals. The same colours and alignment apply to a HyperUI table | UUI <https://www.untitledui.com/react/components/tables> |
| Badge | `pill-color`; forms listed under "Badge forms" below | UUI <https://www.untitledui.com/react/components/badges> |
| Alert | Floating or inline; info, warning, error, success, each with its status shape | UUI <https://www.untitledui.com/react/components/alerts> |
| Empty state | Featured icon, title, one sentence, optional action | UUI <https://www.untitledui.com/react/components/empty-states> |
| Gap panel | Hatched dashed panel for "Not established for this run" | This system |
| Withheld value | Striped bar with a neutral badge | This system |
| Blocked module | Neutral badge with a slashed circle and its sentence | This system |
| Drawer | Slide-out with header, scrolling body, pinned footer; the source's own shadow and radius | UUI `SlideoutMenu` <https://www.untitledui.com/react/components/drawers> |
| Tooltip | Default with supporting text, on `surface-inverse` | UUI <https://www.untitledui.com/react/components/tooltips> |
| Progress steps | `IconsWithText` with the `number` marker; complete, current, incomplete | UUI <https://www.untitledui.com/react/components/progress-steps> |
| Progress bar | The source's track (8px by default) in `action-subtle`, fill `action` | UUI <https://www.untitledui.com/react/components/progress-indicators> |
| Loading indicator | `line-simple` spinner, on a run page while a run is live only (see Motion) | UUI <https://www.untitledui.com/react/components/loading-indicators> |
| Skeleton | Static blocks in `surface-subtle`, `radius-xs`, in the shape of what will arrive; no animation | This system |
| Timeline | Vertical, for dated records | HyperUI <https://www.hyperui.dev/components/application/timelines> |
| Featured icon | `light` theme, the source's size | UUI <https://www.untitledui.com/react/components/featured-icons> |

A component the map names that has no row here keeps its source's look unchanged, in this
system's colours and typefaces.

**Badge forms.** Five, so that a state never looks like a label:

| Form | Looks like | Used for |
| :--- | :--- | :--- |
| Status badge | Leading status shape, word, status colour | A state, and nothing else |
| Label badge | Word only, neutral (`text-secondary` on `surface-subtle`) | Pathway, kind, qualifier, "AI" |
| Count badge | Number only, neutral | Counts on tabs and navigation items |
| Dot badge | 8px `action` dot | Unread |
| Trace control | Icon only, with an accessible name and tooltip; visible at rest. The page-level source-icon switch highlights the controls where offered (R10, OQ-09). | One per paragraph, row or figure |

**Status shapes.** Eleven shapes, each with one meaning:

| Shape | Meaning |
| :--- | :--- |
| Filled circle | Complete, good |
| Half-filled circle | Under way, pending |
| Ring | Not started, idle; in the status set, a note |
| Square | Settled, approved |
| Triangle | Caution; something to look at |
| Diamond | Problem |
| Cross | Rejected |
| Pause bars | Paused, interrupted |
| Slashed circle | "Not assessable", and nothing else (a blocked module, in every set that lists modules) |
| Dashed ring | A gap, and nothing else: something this run did not establish |
| Hollow square | "Not ready", and nothing else |

A set is a group of states that can appear together in one list, table, legend or strip.
Within a set every state has a different shape; no two states differ by colour or word alone.

| Set | State, shape and colour family |
| :--- | :--- |
| Status | Success: filled circle. Warning: triangle. Error: diamond. Info: ring |
| Run states | Queued: ring, neutral. Running: half-filled circle, action. Finished: filled circle, success. Failed: diamond, error. Capped: triangle, warning. Rejected: cross, neutral. Interrupted: pause bars, warning |
| Signal source states | Proposed: half-filled circle, info. Approved: square, neutral. Healthy: filled circle, success. Quiet: ring, neutral. Paused: pause bars, neutral. Failing: diamond, error |
| Dated records | Past: filled circle, neutral. Next: half-filled circle, action. Later: ring, neutral |
| Answer state | Answered: filled circle, success. Partly answered: half-filled circle, info. Not answered: ring, neutral |
| Met or not met | Met: filled circle, success. Not met: triangle, warning |
| Source readiness | Ready: filled circle, success. Ready with limitations: triangle, warning. Conditional: half-filled circle, info. Not ready: hollow square, neutral |
| Security recommendation | Preferred: filled circle, success. Neutral: ring, neutral. Avoid: cross, error. Requires More Work: triangle, warning |
| Freshness | Checked: filled circle, success. Not checked yet: ring, neutral |
| Module state | Delivered: filled circle, success. Delivered with gaps: dashed ring, gap colours. Not assessable: slashed circle, neutral. Not run (only in a run that has ended): ring, neutral |
| Change state | Changed: triangle, action. Unchanged: square, neutral. Not assessable: slashed circle, neutral |
| Gap severity | High: diamond, error. Medium: triangle, warning. Low: ring, neutral |
| Run limits | Will refuse: diamond, error. Gap: dashed ring, gap colours. Limited: triangle, warning. Check: ring, info |
| File state | Uploading: half-filled circle, action. Read in full: filled circle, success. Read in part: triangle, warning. Unreadable: diamond, error |
| Approval | Awaiting your approval: half-filled circle, info |
| Activity that cannot be read | State not known: dashed ring, gap colours |

A shape recurs across sets with the same meaning: the filled circle is Success, Finished,
Healthy, Past, Answered, Met, Checked, Delivered and Read in full; the half-filled circle is
Running, Proposed, Next, Partly answered, Uploading and Awaiting your approval; the ring is
Info, Queued, Quiet, Later, Not answered, Not checked yet, Low, Check and Not run; the triangle is
Warning, Capped, Not met, Medium, Limited, Read in part and Changed; the diamond is Error, Failed,
Failing, High, Will refuse and Unreadable; the square is Approved and Unchanged; the pause bars
are Interrupted and Paused; the dashed ring is a gap, Gap, Delivered with gaps and State not
known; the hollow square is Not ready alone. Two states that share a shape never appear in one
list together.

The sets added at review 2 (ruling 7), and why each shape:

- **Module state and change state sit together on the Changes page,** so across the two sets
  no shape has two meanings: filled circle, dashed ring and ring belong to module state only,
  triangle and square to change state only, and the slashed circle is "Not assessable" in
  both.
- **"Delivered with gaps" is the dashed ring in the gap colours** (`#514D80` text, dashed
  `#827BCC` edge, white fill), because what it reports is gaps. It is not the half-filled
  circle, which means under way, and not a warning.
- **"Changed" is the triangle in the action colours** (`#001AFF` on `#E5E8FF`): something to
  look at, not something wrong, so it does not wear the warning colour. Its shape differs from
  Unchanged and Not assessable, so the colour is never the only cue.
- **"Unreadable" is one state with one word** for a file that could not be read or was
  rejected at run start; the sentence beside it says which. It is the diamond, not the run
  state's cross.
- **"Not ready" has its own shape** (owner, 2026-11-17, OQ-09). The shape is the hollow square:
  an outlined 10px square, drawn in the ring's 1.5px stroke. No other state uses it.
- **A module that fails inside a run reads "Not assessable"** with its sentence; "Failed" and
  the diamond on a run page stay the run's.
- **"Not run" and "Queued" share the ring** and never meet: Queued exists only in a live run,
  Not run only in one that has ended.
- **"State not known"** stands where the run state badge would be when the activity cannot be
  read. It is a gap, so it takes the gap's shape, and is never listed beside a module's
  "Delivered with gaps".
- **Gap severity** is shown only in the Evidence gap register, beside the gap, never in place
  of the gap's own form.
Two sets never share one list, table or legend, so those states never sit side by side; where
two sets are on the same page (a run-state badge in the page header above a timeline), the
word and the position tell them apart. A set the map adds later takes shapes from the first
table by meaning and keeps them distinct within the set.

Agreed with the component map: status shapes are the CSS shapes above; running is the CSS
pulsing shape (a half-filled circle, so it differs from Finished with motion off); queued is
the CSS shimmer; a gap is the hatched dashed panel; withheld is the
striped bar with a neutral badge; a blocked module is a neutral badge with its sentence; the
card is written here; dated records use the HyperUI timeline; the Chart or Table toggle is the
Untitled UI joined button group.

What the live pages showed that the build must plan for:

- **Dependencies.** UUI's manual install lists five packages, not one: `react-aria-components`,
  `tailwindcss-react-aria-components`, `tailwind-merge`, `tailwindcss-animate` and
  `@untitledui/icons`. Select adds `react-stately`. Each needs a decision record.
- **Theme.** UUI reads `--color-brand-50` to `--color-brand-950` and `--font-body`,
  `--font-display`, `--font-mono` from a `theme.css` `@theme` block. This system maps onto
  those: the Ultramarine steps fill the brand scale, and the three families fill the fonts.
- **Shadcnblocks.** Nothing is bought, and its named variants could not be read (review 2,
  ruling 3). The build takes those pieces from Untitled UI or HyperUI where an equivalent
  exists; where none does, the piece copies the Shadcnblocks page's look, built on React Aria
  in place of Radix or Base UI. shadcn/ui and Kibo UI are not approved sources: their look was
  accepted for the mocks only. This system supplies only its colour values, typefaces, status
  shapes, gap states and motion.
- **React Bits.** Nothing is taken from it (ruling 4). Every animation here is CSS or Motion (§Motion).
- **Charts.** Recharts (ruling 2), with its own decision record at D2a after it passes the
  open-from-disk check. The chart rules below apply to it.

## Chart palette

Six series in a fixed order, then "Other". A series keeps its colour when others are filtered
out; a seventh series folds into Other.

| Slot | Colour | Hex | Contrast on white | Gray value (0 to 255) | Line style |
| :--- | :--- | :--- | ---: | ---: | :--- |
| 1 | Blue 700 | `#1D4ED8` | 6.70 | 79 | Solid, circle marker |
| 2 | Plum | `#341B55` | 14.64 | 41 | Dashed, square marker |
| 3 | Reef D8 | `#8E8E96` | 3.25 | 143 | Solid, triangle marker |
| 4 | Orange D3 | `#EA580C` | 3.56 | 123 | Dotted, diamond marker |
| 5 | Violet | `#6D4BB5` | 6.32 | 97 | Long-dashed, ring marker |
| 6 | Light blue | `#4F93F7` | 3.07 | 138 | Dash-dot, cross marker |
| Other | Neutral D1 | `#71717A` | 4.83 | 114 | Solid, no marker |

Gray value is Rec. 601 luma on the 8-bit sRGB values: 0.299 R + 0.587 G + 0.114 B, rounded.

Owner, 2026-11-25: accent changed from teal to blue. Slots 1, 2, 5 and 6 were re-chosen (the
decisions are in `DESIGN.md` § Tokens); slots 3, 4 and Other are unchanged. The first three slots
have relative luminances 0.1067, 0.0217 and 0.2730; their pairwise contrast ratios are 2.19 (1
and 2), 2.06 (1 and 3) and 4.51 (2 and 3). The paragraphs below predate this palette.

The final audit's X1-020 repair darkens slot 3 within the existing Reef family. This is the
implementer's choice under OQ-09's accepted lightness recommendation, not an owner-selected hex.
The first three slots now have relative luminances 0.0796, 0.2327 and 0.0144; their pairwise
contrast ratios are 2.18, 2.01 and 4.39. Each remains at least 3:1 against white. Only the chart
slot and its waterfall-down alias changed; action and status colours did not.

The measurements below describe the **previous Reef D4 palette**, before that repair. Its
lightness-band and colour-blind separation results do not establish those properties for the
new slot 3; simulated colour-blind separation has not been re-measured for the revised palette.
Current grayscale and white-background contrast are checked independently in the frontend tests.

How the previous palette was tested (palette validator, light mode, white surface, exit 0):

- Every slot is at least 3:1 against white, inside the lightness band (OKLCH L 0.43 to 0.77)
  and above the chroma floor.
- Colour blindness: the worst neighbouring pair under simulated protanopia and deuteranopia is
  Green D5 and Orange D3 at ΔE 9.5 (target 8 or more). Under normal vision the worst
  neighbouring pair is ΔE 15.3 (floor 15).
- Slots 1 to 3 also pass with every pair compared (worst ΔE 15.6), so a scatter or a small
  multiple uses at most three series.
- Grayscale: neighbours alternate dark and light (44, 134, 95, 135, 88, 132), and every
  neighbouring pair differs by at least 39 gray levels. Slots 2, 4, 6 and Other sit within 3
  levels of each other, and slots 3 and 5 within 7, so two series that are not neighbours can
  look alike in gray. Colour is therefore never the only cue: lines carry the dash and marker
  above, at most four series are labelled directly, a legend is always present for two or more
  series, and every chart has its table form on the other side of the Chart or Table toggle.

A heat grid uses the magnitude scale below; an empty cell stays `surface-card`.

Other scales:

| Job | Steps |
| :--- | :--- |
| Magnitude (one hue, light to dark) | `#99A3FF`, `#6676FF`, `#3348FF`, `#001AFF`, `#0012B2` |
| Above and below a baseline | `#994A34`, `#E5704D`, `#DDDFE2` (neutral midpoint), `#6676FF`, `#001AFF` |

A waterfall (a walk between totals) has three kinds of column, one token each (owner, 2026-11-17,
OQ-09), so no colour in the chart is a local constant:

| Token | Colour | Hex | Column |
| :--- | :--- | :--- | :--- |
| `waterfall-total` | Plum (slot 2) | `#341B55` | A total, drawn from the baseline |
| `waterfall-up` | Blue 700 (slot 1) | `#1D4ED8` | A step up |
| `waterfall-down` | Reef D8 (slot 3) | `#EA580C` | A step down |

Marks follow the source chart (review 2, ruling 5), read on the Untitled UI line and bar
charts page on 2026-11-13: horizontal gridlines only, solid, in `border-hairline`; bars up to
32px wide (16px on a narrow screen) with 6px top corners; in a stack only the top segment is
rounded; the 8 to 12px bars of a line-and-bar chart have 4px top corners; bar spacing, legend,
tick text and height are the source's defaults. The source page draws stacked bars and
line-and-bar charts, not bars side by side; where series are compared within a period the
bars stay side by side, each with the 6px top corners (owner, 2026-11-13: "Keep side by
side"). That keeps the empty "n.a." slot of a missing value, which a stack cannot show. This system adds: one y-axis, never two; a 1px `border-control` baseline; and, on a
line, the dash and marker of the series table. A chart over periods puts the periods on the x-axis, oldest on the left. Labels, values
and legends use text colours, never the series colour. Status colours are
never used as a series. A missing value is never drawn at zero: the mark is left out and the
slot reads "n.a." (see Gap states).

## Signal scales

One scale per meaning, never reused for another (`DESIGN.md` § "Colour as signal in charts, tables and visuals"; ruling `docs/rulings/2026-11-27-colour-signal-build.md`). These scales supersede the older magnitude and baseline scales above for every visual the colour-as-signal build touches. The diverging scale (difference from a base) is its own scale with its own tokens, although its hexes equal position-3 and worse-1. Contrast is WCAG 2.x of `text-primary` on the step, two decimals; the contrast of `scale-amount-edge`, the category colours, the marks and the cap bands is not a text ground and is recorded for reference.

- C1: status never uses green, except cap band 1, told apart from a status by its form. The cap-band tokens are kept in `theme.css`, but no spending-cap bar is drawn in the UI (F-5, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
- C2: better and worse are one level each, a mark plus a tint, always with the up or down glyph and the word; the direction comes only from `signal.ts`.
- C6: the category palette is the eight colours in order; slots 1, 2 and 7 are left out where better/worse, status marks or blue chrome are present; further categories share slot 8 with their own words.

| Scale | Step | Token | Hex | Contrast of text-primary on it |
| :--- | :--- | :--- | :--- | :--- |
| position | 1 | `scale-position-1` | `#FFFFFF` | 19.80 |
| position | 2 | `scale-position-2` | `#EFF6FF` | 18.19 |
| position | 3 | `scale-position-3` | `#DBEAFE` | 16.23 |
| position | 4 | `scale-position-4` | `#BFDBFE` | 13.93 |
| better | 1 | `scale-better-1` | `#DCFCE7` | 18.03 |
| better | 2 | `scale-better-2` | `#BBF7D0` | 16.34 |
| better | 3 | `scale-better-3` | `#86EFAC` | 14.10 |
| worse | 1 | `scale-worse-1` | `#FFEDD5` | 17.28 |
| worse | 2 | `scale-worse-2` | `#FED7AA` | 14.63 |
| worse | 3 | `scale-worse-3` | `#FDBA74` | 11.74 |
| neutral | 1 | `scale-neutral-1` | `#F4F4F5` | 18.01 |
| neutral | 2 | `scale-neutral-2` | `#E4E4E7` | 15.60 |
| neutral | 3 | `scale-neutral-3` | `#D4D4D8` | 13.40 |
| diverging | lower | `scale-diverging-1` | `#DBEAFE` | 16.23 |
| diverging | higher | `scale-diverging-2` | `#FFEDD5` | 17.28 |
| amount | 1 | `scale-amount-1` | `#FEF3C7` | 17.78 |
| amount | 2 | `scale-amount-2` | `#FDE68A` | 15.90 |
| amount | 3 | `scale-amount-3` | `#FCD34D` | 13.73 |
| amount | 4 | `scale-amount-4` | `#F59E0B` | 9.22 |
| amount | 5 | `scale-amount-5` | `#D97706` | 6.21 |
| amount edge | edge | `scale-amount-edge` | `#B45309` | 3.94 |
| category | blue | `category-1` | `#1D4ED8` | 2.95 |
| category | orange | `category-2` | `#EA580C` | 5.56 |
| category | teal | `category-3` | `#0F766E` | 3.62 |
| category | purple | `category-4` | `#7E22CE` | 2.84 |
| category | amber | `category-5` | `#B45309` | 3.94 |
| category | rose | `category-6` | `#BE123C` | 3.15 |
| category | green | `category-7` | `#15803D` | 3.95 |
| category | slate | `category-8` | `#475569` | 2.61 |
| better/worse marks | better | `better-mark` | `#15803D` | 3.95 |
| better/worse marks | worse | `worse-mark` | `#C2410C` | 3.82 |
| cap band | under 50% | `cap-band-1` | `#15803D` | 3.95 |
| cap band | 50 to under 70 | `cap-band-2` | `#777C22` | 4.42 |
| cap band | 70 to under 85 | `cap-band-3` | `#D97706` | 6.21 |
| cap band | 85 to under 100 | `cap-band-4` | `#DA4E16` | 4.79 |
| cap band | 100 or more | `cap-band-5` | `#DC2626` | 4.10 |

The cap-band rows are retained for the token set only; no spending-cap bar is drawn in the UI (F-5).

## Theme values

Light, Dark and Dim values of every token that draws a ground or text across pages
(`docs/superpowers/design-grill/02-spec-amendments.md` §1.8 and §1.9.1). The Light column equals the
Light tables above (checked by `web/src/styles/theme.test.ts`); the Dark and Dim columns are the
declarations of `:root[data-theme="dark"]` and `:root[data-theme="dim"]` in `theme.css`, selected by the
`data-theme` attribute on `<html>` only. Every Dark and Dim value, the new Light values and the two Light
text changes (`text-tertiary` near-black, `text-disabled` darkened to reach 4.5:1) are **proposed** for
the owner (O-19). `action` stays signature blue in every theme and draws primary-action backgrounds only
(O-25, revised); `text-link`, `focus`, the current-tab underline and positive figures are the `pastel-blue-ink`
value (`#1D4ED8` Light, lighter blue in Dark and Dim, where the contrast rule needs it). `text-small-strong` has the
value of `text-tertiary` in each theme. The aliases `trace-gap`, `trace-limitation`, `trace-note`,
`better-mark` and `worse-mark` point at the pastel inks and are not repeated per theme. Category and
cap-band colours and the brand scale keep their Light values in Dark and Dim; chart series take Dark and Dim
values at 3:1 or more on the card (O-19).

| Token                     | Light     | Dark      | Dim       | Role                                                                                                |
| :------------------------ | :-------- | :-------- | :-------- | :-------------------------------------------------------------------------------------------------- |
| `surface-canvas`          | `#FAFAFA` | `#0B0B0D` | `#34322F` | Page background                                                                                     |
| `surface-card`            | `#FFFFFF` | `#141417` | `#403D39` | Cards, tiles, inputs, drawers                                                                       |
| `surface-subtle`          | `#F4F4F5` | `#202026` | `#48453F` | Row and item hover, disabled field, switch track                                                    |
| `surface-selected`        | `#EFF6FF` | `#14213D` | `#3A4358` | Selected navigation item                                                                            |
| `surface-raised`          | `#FFFFFF` | `#1B1B20` | `#4A4742` | A raised card: one step lighter than the card in Dark and Dim, equal to it in Light                 |
| `surface-inverse`         | `#0A0A0A` | `#2A2A31` | `#24221F` | Tooltip; the bottom line band, with white text                                                      |
| `text-primary`            | `#0A0A0A` | `#F4F4F5` | `#F6F3ED` | Headings, body, figures                                                                             |
| `text-secondary`          | `#52525B` | `#B8B8C2` | `#D6D2C8` | Supporting prose                                                                                    |
| `text-tertiary`           | `#27272A` | `#E4E4E7` | `#EBE7DE` | Captions, column headers, hints (near-black in Light, G-18)                                         |
| `text-small-strong`       | `#27272A` | `#E4E4E7` | `#EBE7DE` | Any text of 14 px or under that is not disabled; the value of text-tertiary in each theme           |
| `text-disabled`           | `#686872` | `#8C8C97` | `#C2BCB1` | Disabled controls; 4.5:1 on every ground, told apart by other means                                 |
| `text-on-action`          | `#FFFFFF` | `#FFFFFF` | `#FFFFFF` | Label on a filled button (checked on action)                                                        |
| `text-link`               | `#1D4ED8` | `#8DB4FF` | `#B3CAFF` | Links, tertiary buttons, selected tab (lighter blue in Dark and Dim for contrast)                   |
| `action`                  | `#1D4ED8` | `#1D4ED8` | `#1D4ED8` | Primary action: signature blue in every theme                                                       |
| `action-hover`            | `#1E40AF` | `#2563EB` | `#2563EB` | Primary button hover                                                                                |
| `action-pressed`          | `#1E3A8A` | `#1E40AF` | `#1E40AF` | Primary button pressed                                                                              |
| `action-subtle`           | `#EFF6FF` | `#172554` | `#2E3B5C` | Tertiary button hover, running badge fill                                                           |
| `action-subtle-hover`     | `#DBEAFE` | `#1E3A8A` | `#3C4D78` | Running badge edge; selected text ground                                                            |
| `action-disabled`         | `#E4E4E7` | `#2A2A31` | `#57534E` | Disabled button fill                                                                                |
| `focus`                   | `#1D4ED8` | `#8DB4FF` | `#B3CAFF` | Focus ring colour (3:1 on the card; lighter blue in Dark and Dim)                                   |
| `focus-inverse`           | `#93C5FD` | `#93C5FD` | `#93C5FD` | Focus ring on the inverse surface                                                                   |
| `chart-1`                 | `#1D4ED8` | `#9CBBFF` | `#D1DFFF` | Chart series 1, blue                                                                                |
| `chart-2`                 | `#341B55` | `#8341CF` | `#A372DC` | Chart series 2, plum                                                                                |
| `chart-3`                 | `#8E8E96` | `#8E8E94` | `#AEAEB3` | Chart series 3, grey                                                                                |
| `chart-4`                 | `#EA580C` | `#F36D1F` | `#F79E6A` | Chart series 4, orange                                                                              |
| `chart-5`                 | `#6D4BB5` | `#9677DD` | `#B49FE7` | Chart series 5, violet                                                                              |
| `chart-6`                 | `#4F93F7` | `#68A9F7` | `#8FBFF9` | Chart series 6, light blue                                                                          |
| `chart-other`             | `#71717A` | `#808088` | `#9D9DA3` | Chart series Other                                                                                  |
| `border-subtle`           | `#E4E4E7` | `#2A2A31` | `#57534E` | Card and tile edge (decorative)                                                                     |
| `border-hairline`         | `#E4E4E7` | `#2A2A31` | `#57534E` | Row dividers (decorative)                                                                           |
| `border-control`          | `#71717A` | `#8C8C97` | `#A8A399` | Edge of inputs and the secondary button                                                             |
| `border-container`        | `#D4D4D8` | `#3A3A43` | `#67625B` | A stronger container border (decorative)                                                            |
| `connector`               | `#A1A1AA` | `#5C5C66` | `#7D776E` | Connector dots and lines (decorative)                                                               |
| `border-gap`              | `#8E8E96` | `#9B9BA6` | `#B0AAA0` | Dashed edge of a gap state                                                                          |
| `border-strong`           | `#0A0A0A` | `#F4F4F5` | `#F6F3ED` | Rare emphasis                                                                                       |
| `success-text`            | `#1E40AF` | `#93C5FD` | `#B3CAFF` | Success status text                                                                                 |
| `success-fill`            | `#EFF6FF` | `#15233F` | `#37455F` | Success status fill                                                                                 |
| `success-edge`            | `#BFDBFE` | `#1E3A8A` | `#4F628A` | Success status edge                                                                                 |
| `success-mark`            | `#1D4ED8` | `#60A5FA` | `#93B4F5` | Success status mark                                                                                 |
| `warning-text`            | `#9A3412` | `#FDBA74` | `#FBD2A4` | Warning status text                                                                                 |
| `warning-fill`            | `#FFF7ED` | `#2B1A0B` | `#554625` | Warning status fill                                                                                 |
| `warning-edge`            | `#FED7AA` | `#7C2D12` | `#7A5A2C` | Warning status edge                                                                                 |
| `warning-mark`            | `#EA580C` | `#FB923C` | `#F9A86A` | Warning status mark                                                                                 |
| `error-text`              | `#991B1B` | `#FCA5A5` | `#FCC0BD` | Error status text                                                                                   |
| `error-fill`              | `#FEF2F2` | `#2F1214` | `#57383A` | Error status fill                                                                                   |
| `error-edge`              | `#FECACA` | `#7F1D1D` | `#7C4F4C` | Error status edge                                                                                   |
| `error-mark`              | `#DC2626` | `#F87171` | `#F59A95` | Error status mark                                                                                   |
| `info-text`               | `#334155` | `#CBD5E1` | `#D8DDE6` | Info status text                                                                                    |
| `info-fill`               | `#E9EEF4` | `#1E2430` | `#40454F` | Info status fill                                                                                    |
| `info-edge`               | `#CBD5E1` | `#334155` | `#5D6571` | Info status edge                                                                                    |
| `info-mark`               | `#475569` | `#94A3B8` | `#B0BAC8` | Info status mark                                                                                    |
| `gap-text`                | `#52525B` | `#C9C9D3` | `#D6D2C8` | Gap text on card and canvas                                                                         |
| `bg-error-solid_hover`    | `#7F1D1D` | `#991B1B` | `#991B1B` | Destructive button hover                                                                            |
| `bg-error-solid`          | `#991B1B` | `#B91C1C` | `#B91C1C` | Destructive button fill (white text)                                                                |
| `tooltip-supporting-text` | `#D4D4D8` | `#D4D4D8` | `#D4D4D8` | Supporting text on the inverse surface                                                              |
| `pastel-green-fill`       | `#F0FDF4` | `#11291A` | `#3A4A3B` | Fill of the green role                                                                              |
| `pastel-green-ink`        | `#15803D` | `#6EE7A0` | `#B5E6B8` | Ink of the green role: Better; OW; Attractive; High confidence; Passed                              |
| `pastel-green-soft-fill`  | `#F7FEE7` | `#1C2711` | `#444A33` | Fill of the green-soft role                                                                         |
| `pastel-green-soft-ink`   | `#4D7C0F` | `#BEF264` | `#D3E79A` | Ink of the green-soft role: Modest OW                                                               |
| `pastel-grey-fill`        | `#E9EEF4` | `#26282F` | `#4A4C50` | Fill of the grey role                                                                               |
| `pastel-grey-ink`         | `#475569` | `#B9C0CC` | `#D0D4DB` | Ink of the grey role: No direction; MW; Fair; a source-only icon                                    |
| `pastel-red-soft-fill`    | `#FFF1F2` | `#2E1520` | `#554046` | Fill of the red-soft role                                                                           |
| `pastel-red-soft-ink`     | `#BE123C` | `#FDA4AF` | `#FBC0C8` | Ink of the red-soft role: Modest UW                                                                 |
| `pastel-red-fill`         | `#FEF2F2` | `#2F1612` | `#574037` | Fill of the red role                                                                                |
| `pastel-red-ink`          | `#C2410C` | `#FF9A85` | `#FCC0AA` | Ink of the red role: Worse; UW; Expensive; hot; a gap; Low confidence                               |
| `pastel-amber-fill`       | `#FFF7ED` | `#2B2009` | `#554625` | Fill of the amber role                                                                              |
| `pastel-amber-ink`        | `#B45309` | `#FBBF24` | `#F6D27A` | Ink of the amber role: Warm; a limitation or adjustment; Unclear; Medium confidence                 |
| `pastel-blue-fill`        | `#EFF6FF` | `#15233F` | `#37455F` | Fill of the blue role                                                                               |
| `pastel-blue-ink`         | `#1D4ED8` | `#8DB4FF` | `#B3CAFF` | Ink of the blue role: Supporting side of a qualitative pair; a basis note; a positive signed figure |
| `pastel-violet-fill`      | `#F5F3FF` | `#241B3F` | `#473F5F` | Fill of the violet role                                                                             |
| `pastel-violet-ink`       | `#6D28D9` | `#C4B5FD` | `#D9CFFC` | Ink of the violet role: Category only                                                               |
| `pastel-teal-fill`        | `#F0FDFA` | `#102A28` | `#37504B` | Fill of the teal role                                                                               |
| `pastel-teal-ink`         | `#0F766E` | `#5EEAD4` | `#A8EBE0` | Ink of the teal role: Category only                                                                 |
| `scale-position-1`        | `#FFFFFF` | `#141417` | `#403D39` | Signal scale step (text-primary on it)                                                              |
| `scale-position-2`        | `#EFF6FF` | `#172554` | `#3A4358` | Signal scale step (text-primary on it)                                                              |
| `scale-position-3`        | `#DBEAFE` | `#1E3A8A` | `#44527A` | Signal scale step (text-primary on it)                                                              |
| `scale-position-4`        | `#BFDBFE` | `#1D4ED8` | `#4F62A0` | Signal scale step (text-primary on it)                                                              |
| `scale-better-1`          | `#DCFCE7` | `#14301E` | `#3F5640` | Signal scale step (text-primary on it)                                                              |
| `scale-better-2`          | `#BBF7D0` | `#166534` | `#476A49` | Signal scale step (text-primary on it)                                                              |
| `scale-better-3`          | `#86EFAC` | `#15803D` | `#4D7350` | Signal scale step (text-primary on it)                                                              |
| `scale-worse-1`           | `#FFEDD5` | `#3A1F0A` | `#5E4A36` | Signal scale step (text-primary on it)                                                              |
| `scale-worse-2`           | `#FED7AA` | `#7C2D12` | `#6C5238` | Signal scale step (text-primary on it)                                                              |
| `scale-worse-3`           | `#FDBA74` | `#9A3412` | `#7F5D38` | Signal scale step (text-primary on it)                                                              |
| `scale-neutral-1`         | `#F4F4F5` | `#26262B` | `#4C4A46` | Signal scale step (text-primary on it)                                                              |
| `scale-neutral-2`         | `#E4E4E7` | `#34343B` | `#58554F` | Signal scale step (text-primary on it)                                                              |
| `scale-neutral-3`         | `#D4D4D8` | `#45454D` | `#66625B` | Signal scale step (text-primary on it)                                                              |
| `scale-diverging-1`       | `#DBEAFE` | `#1E3A8A` | `#44527A` | Signal scale step (text-primary on it)                                                              |
| `scale-diverging-2`       | `#FFEDD5` | `#7C2D12` | `#77573A` | Signal scale step (text-primary on it)                                                              |
| `scale-amount-1`          | `#FEF3C7` | `#3A2F0A` | `#634C1A` | Signal scale step (text-primary on it)                                                              |
| `scale-amount-2`          | `#FDE68A` | `#5C4A0B` | `#6C531D` | Signal scale step (text-primary on it)                                                              |
| `scale-amount-3`          | `#FCD34D` | `#854D0E` | `#75591F` | Signal scale step (text-primary on it)                                                              |
| `scale-amount-4`          | `#F59E0B` | `#975A06` | `#7E6021` | Signal scale step (text-primary on it)                                                              |
| `scale-amount-5`          | `#D97706` | `#B45309` | `#876724` | Signal scale step (text-primary on it)                                                              |

Accent as text (proposed): `action` stays `#1D4ED8` as the background under white text in every theme, but
that blue cannot be read as text on the Dark and Dim grounds (1.65:1 to 2.19:1 on the accent tint). In Dark and
Dim the clean sheet's `--cs-accent` (text, current item, tab underline) therefore resolves to `text-link`;
backgrounds that carry white text use `--color-action` directly. Light is unchanged. O-25 (revised): in every
theme `text-link`, `focus`, `--cs-accent` and the tab underline `fg-brand-primary_alt` alias `pastel-blue-ink`,
so one value moves them together; `action` stays the primary-action background (`bg-brand-solid`, the primary
button, the report link) only. `focus-inverse` keeps `#93C5FD`, the ring on the inverse surface.

Brand text roles (proposed): the Untitled-UI aliases that draw text or thin marks (`utility-brand-500` and
`-700` on the badge tint, `fg-brand-primary`, `brand-tertiary`, `fg-brand-secondary_alt` and its underline,
`featured-icon-light-fg-brand`, and the selected-tab underline `fg-brand-primary_alt`) follow `text-link` in
Dark and Dim; their hover roles (`brand-secondary_hover`, `fg-brand-secondary_hover`) follow `text-primary`, so
the hover stays visible against the link blue. Light is unchanged. `theme.test.ts` holds them at 4.5:1 on the
card, raised and subtle surfaces and the badge tint, and the underline at 3:1.

The printable report paper (`.report-export-paper`) stays Light in Dark and Dim: `theme.css` re-declares, on the
paper, every property the Dark and Dim blocks set and every property declared from them, with its Light
declaration (`reportExport.css` pins six tokens itself).

Cards: Light draws `shadow-card` (two layers, `0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.05)`)
and `shadow-card-hover` (`0 1px 2px rgb(0 0 0 / 0.06), 0 6px 16px rgb(0 0 0 / 0.08)`) beside the hairline
border; Dark and Dim draw none, and a raised card uses `surface-raised`. The value of each lives in the
internal properties `--depth-card` and `--depth-card-hover`, because the `shadow-card` utility copies the
`@theme` value when it is built. Layout properties on `:root`: `--bento-gap` 16px, `--bento-row` 136px
(proposed), `--bento-row-terminal` 32px.

Lowest ratio per pair set, WCAG 2.x, two decimals (the tests check each pair; each ratio needs 4.5, the
focus row 3):

| Pair set                                                     | Light | Dark |  Dim |
| :----------------------------------------------------------- | ----: | ---: | ---: |
| Every pastel ink on its own fill (lowest)                    |  4.73 | 7.52 | 5.79 |
| Every pastel ink on card, raised and subtle (lowest)         |  4.54 | 7.80 | 5.64 |
| Every text token on card, raised, subtle and canvas (lowest) |  5.01 | 4.87 | 4.90 |
| `text-on-action` on `action` (lowest)                        |  6.70 | 6.70 | 6.70 |
| Each status text on its fill (lowest)                        |  6.88 | 8.66 | 5.88 |
| `text-primary` on every text-carrying scale step (lowest)    |  6.21 | 4.56 | 4.55 |
| `focus` on card (needs 3:1) (lowest)                         |  6.70 | 8.85 | 6.59 |
| `focus` on every ground (canvas, card, raised, subtle, selected, action-subtle) (lowest) |  6.10 | 7.07 | 5.64 |
| Chart series 1 to 6 and Other on card (needs 3:1) (lowest)   |  3.07 | 3.17 | 3.08 |

## Motion

Four rules (ruling 6, amended 2026-12-11 and 2026-12-12: D598, D639, D643): only live run state and an in-flight data load (the Coverage updating bar, D706) loop; a layout or exit animation (a marker sliding to a new selection, an element leaving, rows changing order) may use a spring bounded at 0.5 s (D819), with its slight overshoot, settled within 500 ms; anything else is a one-off transition of at most 200 ms on `cubic-bezier(.2,0,0,1)`, a staggered group included, start of the first to end of the last; numerals never animate. A numeral is a digit's own text: it never rolls, counts, scales or changes colour. A container holding figures (a row, tile or card) may move or fade as a whole. A value drawn as a shape (a bar's length) may change on a spring bounded at 0.5 s (D703, D819), settled within 500 ms. A scroll-linked indicator moves only as the reader scrolls. All of it is off under `prefers-reduced-motion`: the stylesheet turns CSS animation and transition off, and the Motion provider (`web/src/motion/`) skips every script animation, fades included; a scroll-linked indicator is then not drawn or is static. In print every animated element is at rest and change marks are not drawn. Animation is CSS in the stylesheet, or script through `motion` and `@animate-ui/react` ([ruling](../rulings/2026-12-12-motion-dependencies.md)); no other animation library, and nothing that adds a style element to the page (`AnimatePresence mode="popLayout"`, view transitions, Animate UI Cursor).

| Kind | Where | What moves | Timing |
| :--- | :--- | :--- | :--- |
| Loop, live run only | Running badge | The half-filled circle pulses a fading Ultramarine halo | 1.6s, ease-in-out, repeating |
| Loop, live run only | Queued module | A slow shimmer where its result will appear | 1.8s, linear, repeating |
| Loop, live run only | Spinner | Rotates while a run is live and no step count exists | The source's timing |
| One-off | Run progress bar | The fill eases to each new value | 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Activity feed | A new entry rises 8px and fades in | 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Pipeline node, run step marker | Fill, border and ring ease to the new state when it changes on an open page; hover and focus take effect at once; leaving them eases | 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Drawer, tabs, accordion | Opens, switches or expands | Up to 200ms, `cubic-bezier(.2,0,0,1)` |
| Layout | Selection marker: report tabs, underline tabs, segmented controls | One marker slides from the previous selection to the new one | Spring bounded at 0.5 s (D819), settled within 500ms |
| One-off | Loading skeleton: Signal feed | Cross-fades to the content in the same space | Up to 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Expanding section | The content's height eases open and closed | 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Shell rail | The overlay's width eases between 56 and 240px; the pinned slot snaps | 200ms, `cubic-bezier(.2,0,0,1)` |
| One-off | Traced paragraph, row or figure | A quiet tint eases in while its sources drawer is open, and clears when it closes | 200ms, `cubic-bezier(.2,0,0,1)` |

Loading anywhere else is the static skeleton, never a spinner: a list that is still loading
is not live run state. Elapsed time and every other figure change to the new value with no animation. Hover
and focus change state at once, with two exceptions: the shell rail, whose width eases over 200ms
(owner, 2026-12-12, D618), and a moving highlight, where one highlight may slide to the hovered or
focused item within 200ms (screener and summary rows, command palette, shell rail items; owner,
2026-12-12, "strong fits").

`kit/Expanding.tsx` provides `ExpandingPanel` for expanding sections (S3a).
`web/src/motion/CrossFade.tsx` handles view swaps (S16a).
Motion PR size gates count non-key build lines separately from answer keys (D836).

## Rulings

The owner ruled on this system at review 1; [decision 0003](../decisions/0003-design-track.md)
("Rulings at review 1") is the record and governs. As applied here:

- **Accepted as proposed:** the violet canvas `#F6F5FF`, the Ultramarine primary button,
  Schibsted Grotesk with Geist and Geist Mono, and the muted chart colours that pass 3:1.
- **No dark mode.**
- **Charts** are built with Recharts; its decision record is written at D2a.
- **One primitive library:** React Aria. No Radix, no Base UI. Animate UI is imported only as its React Aria variants and its library-free effects.
- **React Bits:** nothing is taken from it; count-up is removed and no numeral animates.
- **Icons** come through the npm package only.
- **Motion:** loops for live run state only; a spring bounded at 0.5 s (D819) for layout and exit; one-off transitions up to 200 ms for the rest; all off under reduced motion (§Motion).
- **Logo:** the predecessor's symbol file is committed at D2a.
- **Source look:** source components copy their source page's design.

At review 2 (decision 0003, "Rulings at review 2"):

- **Cards:** a card may hold a group of source components or a chart, as page layout.
- **Type:** page titles (36px) and judgement prose (16px) use this system's sizes; every other
  source component keeps its own.
- **Shadcnblocks:** nothing is bought; the build uses Untitled UI or HyperUI where an
  equivalent exists.
- **Statement table:** no Trend sparkline column.
- **Charts and tiles follow the source:** faint horizontal gridlines, the source's bar
  corners, separate metric cards; "what would change the view" is the source toast in the
  info status colours.
- **Bottom line:** a Navy band with white text.
- **New status sets:** module state, change state, gap severity, file state and approval are
  defined above; "Delivered with gaps" and "Changed" do not use the half-filled circle.

After review 2 (owner, 2026-11-13, in the design system session; not yet in decision 0003):

- **Bars compared within a period stay side by side,** each with the source's 6px top
  corners, rather than the source's stack: "Keep side by side".

## Not verified

- Read live but not built: no component here has been installed in `web/` or opened from disk
  under the content security policy.
- Untitled UI's full licence agreement was not read beyond the repository licence files; which
  components sit behind its paid tier is known only where a page said so (card headers).
- Shadcnblocks pages are the source of the look for the components the map takes from them;
  none was read for this page. Flowbite React, Ant Design, Preline and Uiverse are unused
  (decision 0003).
- Recharts has not been installed or opened from disk; whether it can draw the dash, marker
  and missing-value rules above is untested.
- The half-filled circle and the square were checked at 10px in one headless Chrome render
  only.
- The states named in the Answer state, Met or not met and Freshness sets are this page's
  reading of the map's rows; the map does not list their names.
- The Claude Design page is at version 0.7 and shows the review 2 sets, the two border
  tokens, the joined button group, separate metric cards, the Navy bottom line band and a chart
  with gridlines. Its bars have the source's 6px top corners.
- The shapes for the review 2 sets were chosen from the mocks' written proposals; the mock
  pages themselves were not opened. The sets were checked at 10px in one headless Chrome
  render of the Claude Design page only.
- The Untitled UI metrics page answered HTTP 200 on 2026-11-13; its content was not read in
  this round, so the metric card on the Claude Design page (30px figure, 12px radius) follows
  the library mock's description of it.
- The Claude Design page was rendered in headless Chrome at 1440px wide from a local copy that
  is byte-identical to the uploaded file, with no console messages; it was not checked at
  narrow widths, in Edge, or in the Claude Design editor.
- The page's source component samples (button, input, tabs, badge, table, navigation) are
  drawings at the sizes, radius and shadow read on the Untitled UI pages on 2026-11-13. They
  were not compared pixel by pixel with those pages, and the checkbox and switch were not
  redrawn.
- The owner's rules were read from the typed prompts in the session transcripts on this
  machine for this project and its predecessors (452 messages). A prompt in a session not
  stored there was not read, and each rule's wording here is a reading of the owner's words.
- Tabular numerals in Geist were seen in the render, not tested glyph by glyph. The fonts were
  loaded from Google Fonts for the mock; the files to commit have not been downloaded.
- Colour-blind separation was simulated (Machado 2009), not tested with readers. Tritanopia was
  reported by the validator but is not a gate.
- The Claude Design project is an ordinary project, not a registered design system:
  `list_design_systems` still returns none after it was written, so the D1 mock projects
  cannot bind it and must copy its tokens from this page. How to register one was not found.
- The prior-art search was limited to the approved component sources.

## Proposed (states 2, not ruled)

Nothing here is ruled and nothing above is changed by it. These rows would be added or changed if
the owner rules the recommended options of [States 2](states-2.md) as proposed in the draft
[decision 0013](../decisions/0013-states-2.md). Until then the tables above stand. Detail and
sources are in States 2.

| Row | Proposed change |
| :--- | :--- |
| Run states | "Capped" becomes "Stopped" (the store's `stopped`, whatever the reason): triangle, warning, no new shape. "Interrupted" keeps shape and tone; it narrows to a run with no end record. The set: Queued, Running, Finished, Failed, Stopped, Rejected, Interrupted: seven states, seven shapes |
| A reason beside a run state | Never a state. One or two label badges (word only, neutral) after the state badge, and one fixed sentence where there is room. Proposed labels: "By the analyst", "Model service"; the spend and cost labels ("Spending cap", "Spend not known", "Cost control") are retired by F-5 because no spend or cap is drawn |
| Gap states | Add "Confidence not scored", wording "Not scored": the text itself in `text-tertiary` where the scale would be, with one sentence saying why. Never 0, never a badge, never a blank beside scored modules |
| Missing figure | A missing figure uses the existing row: "n.a.", a note saying why, no progress bar (the spend-not-known case is retired by F-5: no spend is drawn) |
| Module state | No state added. A module that ran with an optional producer missing keeps "Delivered" or "Delivered with gaps" and carries the label badge "Reduced inputs" and one sentence naming what it ran without. A module not run because a module it needs was not delivered reads "Not assessable" with a sentence naming that module; "Not run" keeps its rule |

**Components.** One row would be added:

| Component | Variants and states in this system | Source |
| :--- | :--- | :--- |
| Confidence scale | The component map's F7 with four marks, one per band (`High` four filled, `Medium` three, `Low` two, `Insufficient Information` one), then the band word and the number in tabular numerals. Filled marks, word and number `text-primary`; unfilled marks `text-tertiary`. No fill, no edge, no status colour | SB <https://www.shadcnblocks.com/components/rating>, read live 2026-11-14: 15 rating blocks, all drawing stars, among them read-only ones and "Rating With Score"; the page says "Radix UI or Base UI", not React Aria (the component map's F7 line says React Aria). The built three-mark `web/src/pages/signal/parts/Rating.tsx` becomes the kit part: no new dependency |

A confidence band is not a state: it never takes a status badge or a status colour.

**Contrast.** Three pairs the proposal uses are not in the table above. They were computed in the
states 2 task with the same formula (WCAG 2.1 relative luminance), not by this system's script; the
two marks are pairs the merged run alert already draws:

| Pair | Foreground | Background | Ratio | Needs | Result |
| :--- | :--- | :--- | ---: | ---: | :--- |
| Secondary text on canvas | `#474A4F` | `#F6F5FF` | 8.23 | 4.5 | AAA |
| Warning mark on card | `#997700` | `#FFFFFF` | 4.21 | 3 | Pass |
| Error mark on card | `#A54C48` | `#FFFFFF` | 5.63 | 3 | Pass |
