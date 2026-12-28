# Fallow dead-code check in the web CI job

by: user
date: 2026-11-28

This is a decision record for a new CI tool. It carries no `lifts:` or `configs:` line and no
provider was called in writing it.

## What the owner said

Recommended adding Fallow to CI after PR #150 brought two duplicate exports into `main` with
every check green, the owner answered "fallow and merge it" (2026-11-28).

## Decision

- The `web` job in `.github/workflows/checks.yml` runs `npx --yes fallow@3.8.1 dead-code --root
  web` after knip. It uses the existing `web/.fallowrc.json` and fails on any unused file, export,
  dependency or duplicate export.
- The version is pinned in the command. It is not added to `web/package.json`, so the lockfile,
  `npm audit` and knip are unchanged. Raising the version is a one-line change to that step.

## Options considered

1. Knip alone (already in CI): does not report duplicate export names across files, which is what
   PR #150 introduced.
2. A `web` devDependency: changes the lockfile and the audited tree for a check CI alone runs.
3. Pinned `npx` in the CI step (chosen): no dependency tree change, exact version, one place.

## Licence and source

`fallow` 3.8.1, MIT, https://github.com/fallow-rs/fallow, with prebuilt binaries for Linux,
macOS and Windows published as optional packages.
