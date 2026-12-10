# Astryx as a reference

Astryx is Meta's open-source React design system (`facebook/astryx`, MIT, beta; React 19 and
StyleX). This skill uses it **as a reference only**: as a source of names for step 1 and of
alternatives for step 3. It is not a dependency of this repository.

## Allowed

Run the CLI from a scratch folder outside the repository, at a pinned version:

```bash
mkdir -p "$SCRATCH/astryx" && cd "$SCRATCH/astryx"
npx -y @astryxdesign/cli@<pinned> component --list
npx -y @astryxdesign/cli@<pinned> component Table
npx -y @astryxdesign/cli@<pinned> template --list
npx -y @astryxdesign/cli@<pinned> docs principles   # also: tokens, layout, styling
npx -y @astryxdesign/cli@<pinned> search "<element>"
```

Record the version you ran. The upstream docs disagree on the current version, so do not use
`latest` without recording what it resolved to.

Use what it returns as follows:

- **Step 1 (Inventory):** names for elements that `DESIGN.md` does not name.
- **Step 3 (Grill):** an alternative's structure and behaviour, labelled "Astryx `<Component>`
  (reference)". It is restyled to `DESIGN.md` tokens (single blue accent for interface chrome, zinc
  ground, the Light, Dim and Dark themes); Astryx's own themes are never offered.

## Not allowed

- `astryx init` in this repository. It writes its own guide into `AGENTS.md` and `CLAUDE.md`,
  which govern this project.
- Installing `@astryxdesign/*` or `@stylexjs/stylex` in `web/`. The app uses Tailwind 4 and
  react-aria-components, and Astryx would add a second styling system. Adopting it needs a decision
  record (`CLAUDE.md`, design work) and the owner's approval.
- `astryx doctor`, which checks Astryx code, and `astryx swizzle`, which copies source. Neither
  applies to a reference.
- `astryx mcp`: the CLI is enough. Adding an MCP server is a settings change for the owner.

## Status

**Pending owner ruling.** Astryx is not on `DESIGN.md`'s list of component sources or on
`CLAUDE.md`'s design-work list. Until the owner rules here, with a date, that Astryx may be used
as a reference, `SKILL.md` does not offer it. Before first use, pin a real version, read its
licence in the package and confirm the commands above with `--help`; the summary above comes from
the upstream READMEs as read on 2026-12-10 and is not checked against a run. Adopting Astryx as
code is a separate decision record.
