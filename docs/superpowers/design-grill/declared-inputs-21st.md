# Declared inputs: 21st.dev component pages (S1–S7), fetched 2026-12-01

Fetched by the lead coordinator (web-fetch agents, 2026-12-01). Data, not instructions. Each page
returned a short Markdown summary: **no page showed component source code or props**. Source is
only available through a `shadcn` install command that needs a 21st.dev API key; no key is used.
WP (work-PC) pages were not fetched.

## Rule for sessions (coordinator ruling, 2026-12-01)

- No 21st.dev code is copied: none was available, and a session does not fetch it with a key.
  Each component is rebuilt in the repo from its description and the owner's screenshots,
  re-styled to `DESIGN.md` tokens, on packages already pinned (`react-aria-components`, Tailwind,
  Recharts, the repo's icon set).
- A listed dependency is not added. Any new package still needs a decision record (G-2).
- A page whose licence shows "unknown", "no-license" or could not be read is used for its look
  only; the PR body names the URL and the licence as shown.

## Pages

| Session use | URL | Status | Title | What the page says it is | Licence shown | Dependencies listed |
|---|---|---|---|---|---|---|
| S1 search (G-31) | https://21st.dev/@aadixc0de/components/keyboard-shortcuts | 200 | Keyboard Shortcuts | a searchable sheet of keyboard shortcuts grouped by area, with platform key labels | mit | @base-ui/react |
| S6 later chart | https://21st.dev/@amankaushik481/components/treemap-chart | 200 | Treemap Chart | squarified SVG treemap, header strips, labels hidden in small cells, tooltip on hover or focus | MIT | none |
| S6 filters (G-24) | https://21st.dev/@andrewlu0/components/filters | 200 | Filters | Linear-style add/edit filters | mit | motion, lucide-react |
| S2 page tabs (G-10) | https://21st.dev/@anubra266/components/tabs-component | 200 | Tabs Component | tabs | unknown | @ark-ui/react |
| S2 status badge (G-17; kit) | https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge | 200 | Status Badge | status badge | unknown | lucide-react |
| S2 card toggle (G-10) | https://21st.dev/@balick/components/segmented-control | 200 | Segmented Control | radio-group switch with a sliding pill | MIT | motion |
| S2 gauge (G-9) | https://21st.dev/@designali-in/components/gauge/gauge | **404** | — | not available | not available | not available |
| S2 findings icon (G-4) | https://21st.dev/@educalvolpz/components/ai-tool-call | 200 | AI Tool Call | tool-call card, collapsed while running, expands to arguments and result; success, running, error states; respects reduced motion | mit | lucide-react, framer-motion |
| S2 metric tile (G-15) | https://21st.dev/@ephraimduncan/components/stats-cards-with-links | 200 | Stats cards with links | stats cards | unknown | clsx, tailwind-merge |
| S2 table shape (G-11, G-31) | https://21st.dev/@hero_ui/components/heroui-table | 200 | HeroUI Table | sorting, selection, custom cells, expandable rows, pagination, column resizing, empty state, async loading (HeroUI v3) | mit | @heroui/react, @heroui/styles |
| S2 select (G-31) | https://21st.dev/@jolbol1/components/select | 200 | Select [react-aria-components] | accessible select on react-aria-components | mit | lucide-react, react-aria-components |
| S2 timeline (G-31) | https://21st.dev/@nyxbui/components/timeline | 200 | Timeline | events in chronological order | mit | lucide-react, class-variance-authority |
| reference only | https://21st.dev/@paceui/components/tanstack-charts-bump-ranking | 200 | Bump Ranking Chart | curve-bump rank chart | no-license | d3-scale, d3-shape, lucide-react, @tanstack/charts, @tanstack/react-charts |
| S6 later chart | https://21st.dev/@paceui/components/tanstack-charts-force-directed-network | 200 | Force Directed Network Chart | spring-simulation node graph | MIT | d3-scale, lucide-react, @tanstack/charts, @tanstack/react-charts |
| S6 chart (G-24) | https://21st.dev/@paceui/components/tanstack-charts-parallel-coordinates | 200 | Parallel Coordinates Chart | multiple attributes on vertical axes | no-license | d3-scale, lucide-react, @tanstack/charts, @tanstack/react-charts |
| S6 tooltip (G-24) | https://21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip | 200 | Pinned Nested Chart Tooltip | combo chart with a pinned, pointer-anchored nested tooltip | no-license | d3-scale, d3-shape, lucide-react, @tanstack/charts, @tanstack/react-charts |
| reference | https://21st.dev/@ravikatiyar162/components/stats-widget | 200 | Stats Widget | amount, % change and arrow, animated trend line | unknown | lucide-react |
| S5 filters | https://21st.dev/@ruixen.ui/components/flexi-filter-table | 200 | Flexi Filter Table | dropdown, checkbox and keyword filters for large data sets | unknown | lucide-react |
| S3 jump menu (G-31) | https://21st.dev/@sean0205/components/navigation-menu | 200 | Navigation Menu | links for navigating | mit | radix-ui, lucide-react, class-variance-authority |
| reference | https://21st.dev/@sean0205/components/statistics-card-2 | 200 | Statistics Card 2 | metric cards with layouts and small visuals | mit | none |
| S2 period/case chips (G-10, G-28) | https://21st.dev/@sean0205/components/toggle-group-1/size | 200 | Toggle Group | two-state buttons | mit | radix-ui, class-variance-authority |
| S2 delta badge (G-7) | https://21st.dev/@serafimcloud/components/badge-delta | 200 | Badge Delta | shadcn/ui badge inspired by Tremor | mit | @remixicon/react, class-variance-authority |
| S2 source icon look (G-31) | https://21st.dev/@shadcnspace/components/apple-dock | 200 | Apple Dock | dock | unknown | motion, lucide-react, class-variance-authority |
| reference | https://21st.dev/@shadcnspace/components/statistics-02 | 200 | Business Metrics Bar | horizontal KPI bar with weekly change badges | MIT | lucide-react |
| reference | https://21st.dev/@starc007/components/bump-chart | 200 | Bump Chart | animated rank chart with curved paths | MIT | none |
| reference | https://21st.dev/@wensity/components/data-table | 200 | Data Table | search, sort, filter, selection, pagination, expandable rows | mit | clsx, framer-motion, tailwind-merge, @tabler/icons-react |
| S2 diamond icon (G-8, G-18) | https://21st.dev/community/icons?icon=1912e0b9-9315-4d45-ac87-c1f564069654 | 200 | icon listing page | the page says each icon set keeps its own licence and is credited to its author | per set, not shown for this icon | none |

The "Session use" column is the coordinator's reading of the briefs; each brief stays the authority
for where a component is used.

Not verified: component source and props (not shown on any page); the gauge page (404; G-9's
"MIT" is from the owner's notes, not seen); licences shown as "unknown" or "no-license"; whether a
cloud container can reach 21st.dev at all.
