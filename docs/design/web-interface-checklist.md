# Desktop web interface checklist

Use this checklist on rendered pages during task review and completion.

Source: [vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines), commit `434b7f91364665f2f733b310ec54809bf8f37937`, read 2026-12-12.

## Interactions

- [ ] Make every flow keyboard-operable and follow WAI-ARIA Authoring Patterns.
- [ ] Keep every focusable element's focus ring visible and unobscured; prefer `:focus-visible`, use `:focus-within` for groups, and keep focused elements clear of sticky UI.
- [ ] Manage focus with traps where needed, moving and returning it according to WAI-ARIA patterns.
- [ ] For visual targets under 24px, expand the hit target to at least 24px.
- [ ] Keep browser zoom enabled.
- [ ] Ensure inputs retain focus and value after hydration.
- [ ] Allow paste in inputs and textareas.
- [ ] Show a loading indicator while keeping a button’s original label.
- [ ] Give loading indicators a short show delay and minimum visible duration to avoid flicker.
- [ ] Keep URL state in sync so sharing, refresh and browser navigation work.
- [ ] Reconcile optimistic updates on response; on failure show an error and roll back or offer Undo.
- [ ] End menu options that open a follow-up and loading or processing states with an ellipsis.
- [ ] Confirm destructive actions or provide a safe Undo window.
- [ ] Make controls forgiving with clear affordances and predictable interactions.
- [ ] Delay the first tooltip in a group; show subsequent peer tooltips without delay.
- [ ] Set `overscroll-behavior: contain` intentionally in modals and drawers.
- [ ] On fine-pointer desktop layouts, set `overscroll-behavior: none` on `<html>` to suppress rubber-band bounce; retain coarse-pointer defaults.
- [ ] Restore the prior scroll position on Back and Forward navigation.
- [ ] Autofocus the single primary input on desktop screens where that speeds up work.
- [ ] Make every apparent interactive area work.
- [ ] Deep-link filters, tabs, pagination and expanded panels, including state otherwise held in `useState`.
- [ ] During dragging, disable text selection and apply `inert` so selection and hover do not compete with the drag.
- [ ] Give drag interactions a keyboard and click alternative.
- [ ] Use `<a>` or `<Link>` for navigation so standard browser link actions work; do not use buttons or divs as links.
- [ ] Announce asynchronous updates politely to assistive technology.
- [ ] Internationalize keyboard shortcuts for non-QWERTY layouts and show platform-specific symbols.

## Animations

- [ ] Respect reduced-motion preferences.
- [ ] Prefer CSS animation over JavaScript when practical.
- [ ] Prefer transform and opacity to properties that trigger layout or repaint.
- [ ] Animate only when motion explains cause and effect or adds deliberate delight.
- [ ] Choose easing that fits the change.
- [ ] Let users interrupt animations.
- [ ] Avoid autoplay except for muted, nonessential loops; provide controls for long motion beside content.
- [ ] Set transform origins where motion appears to begin.
- [ ] Name transition properties explicitly; do not use `transition: all`.
- [ ] Apply SVG transforms to group wrappers with an explicit transform box and origin.

## Layout

- [ ] Adjust alignment optically when it improves the result.
- [ ] Align each element deliberately to a grid, baseline, edge or optical center.
- [ ] Balance the weight, size, spacing and color of text and icons in lockups.
- [ ] Check laptop and ultra-wide layouts; use 50% zoom to inspect ultra-wide composition.
- [ ] Avoid unnecessary scrollbars and fix overflow.
- [ ] Prefer flex, grid and intrinsic sizing over JavaScript measurements.

## Content

- [ ] Prefer inline help; use tooltips only when needed.
- [ ] Make skeletons match final content to avoid layout shift.
- [ ] Set page titles that reflect current context.
- [ ] Give every screen a next step or recovery path.
- [ ] Design empty, sparse, dense and error states.
- [ ] Prefer typographic quotation marks.
- [ ] Check line breaks for widows and orphans.
- [ ] Use tabular numerals for comparisons.
- [ ] Pair color-coded statuses with text labels.
- [ ] Give icons an equivalent text meaning for non-sighted users.
- [ ] Keep accessible names and labels even when visual labels are omitted.
- [ ] Use the ellipsis character rather than three periods.
- [ ] Add scroll margin to headings targeted by links.
- [ ] Make layouts resilient to short, average and very long user content.
- [ ] Format dates, times, numbers, delimiters and currencies for the user's locale.
- [ ] Choose language from `Accept-Language` or `navigator.languages`, never from IP or GPS.
- [ ] Mark brand names, product names, code tokens and technical identifiers to avoid browser translation.
- [ ] Use accurate accessible names and hide decorative content from assistive technology.
- [ ] Give icon-only buttons descriptive accessible names.
- [ ] Prefer native semantic elements before ARIA.
- [ ] Use hierarchical headings and provide a “Skip to content” link.
- [ ] Caption speech and meaningful sounds; provide transcripts for audio-only content and describe essential visuals.
- [ ] Right-click the navigation logo to surface brand assets for quick access.
- [ ] Keep glued units, shortcuts and names together with nonbreaking spaces where appropriate.

## Forms

- [ ] Submit on Enter for a single text control, or on the final control in a multi-control form.
- [ ] In textareas, use Command/Control+Enter to submit and Enter for a new line.
- [ ] Associate every control with an accessible label.
- [ ] Make clicking a label focus its control.
- [ ] Keep submit enabled until submission begins; then disable it, show progress and send an idempotency key.
- [ ] Allow typing invalid input and explain validation feedback.
- [ ] Allow incomplete submission to show validation feedback.
- [ ] Keep checkbox and radio labels and controls within one usable hit area.
- [ ] Show errors beside fields and focus the first error after submission.
- [ ] Set autocomplete and meaningful name values to support autofill.
- [ ] Disable spellcheck selectively for emails, codes and usernames.
- [ ] Choose appropriate input types and input modes.
- [ ] End placeholders with an ellipsis.
- [ ] Use example values or patterns in placeholders.
- [ ] Warn before navigation when unsaved changes could be lost.
- [ ] Support password managers and allow pasting one-time codes.
- [ ] Avoid triggering password managers for non-authentication fields.
- [ ] Trim trailing whitespace added by text replacement and input methods.
- [ ] Set native select foreground and background colors explicitly for Windows contrast.

## Performance

- [ ] Test macOS Safari in the device and browser matrix.
- [ ] Disable extensions that add overhead or alter runtime behavior when measuring.
- [ ] Minimize rerenders and keep necessary rerenders fast.
- [ ] Use CPU and network throttling when profiling.
- [ ] Batch DOM reads and writes to reduce layout work.
- [ ] Keep POST, PATCH and DELETE requests under 500 ms.
- [ ] Prefer uncontrolled inputs or keep controlled input loops inexpensive.
- [ ] Virtualize large lists or use content visibility.
- [ ] Preload only above-the-fold images and lazy-load the rest.
- [ ] Set image dimensions and reserve space to prevent layout shift.
- [ ] Preconnect to asset and CDN origins when useful.
- [ ] Preload critical fonts to reduce flash and layout shift.
- [ ] Subset fonts to the scripts and variable axes in use.
- [ ] Move expensive long-running work off the main thread.
- [ ] Prefer video to animated GIF for loops, provide a still fallback and honor reduced motion.
- [ ] Provide an H.264 source for short decorative video used as an image in Safari and respect reduced motion.

## Design

- [ ] Use layered shadows to represent ambient and direct light.
- [ ] Combine borders and shadows for crisp edges.
- [ ] Keep nested corner radii concentric, with child radii no larger than the parent.
- [ ] Tint borders, shadows and text toward the same hue on non-neutral surfaces.
- [ ] Use color-blind-friendly chart palettes.
- [ ] Prefer APCA when checking perceptual contrast.
- [ ] Make hover, active and focus states more contrasted than the resting state.
- [ ] Set browser theme color to match the page background.
- [ ] Set the appropriate color scheme on the document root for dark themes.
- [ ] Avoid text scaling artifacts by animating a wrapper; promote a layer only when needed.
- [ ] Prevent gradient banding in fades to dark colors.

## Dropped for this application

- Verify the interface on mobile — mobile layouts are outside DESIGN.md’s desktop-only supported widths.
- Use a 44px minimum hit target on mobile — mobile touch sizing is outside this desktop checklist.
- Set mobile input text to at least 16px or use a viewport configuration to prevent iOS Safari zoom — mobile input behavior is outside this desktop checklist.
- Account for safe areas around notches and insets — this desktop-only interface has no notched-device layouts.
- Set `touch-action: manipulation` to prevent double-tap zoom on controls — touch-specific interaction is outside this desktop pointer-and-keyboard checklist.
- Set `webkit-tap-highlight-color` to match the design — tap highlights are touch-specific.
- Preserve pull-to-refresh defaults on coarse-pointer devices and test hybrid touch devices separately — mobile and hybrid touch devices are outside the desktop-only scope.
- Rarely autofocus on mobile because opening the keyboard can shift layout — the mobile keyboard behavior is outside the desktop-only scope.
- Test iOS Low Power Mode — the application supports desktop browsers.
- Vercel-specific Copywriting, Integrate with Agents and Join Vercel sections — these are explicitly excluded from the source guidance adopted here.

Adapted from vercel-labs/web-interface-guidelines, MIT License:

MIT License

Copyright (c) 2025 Vercel Labs

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
