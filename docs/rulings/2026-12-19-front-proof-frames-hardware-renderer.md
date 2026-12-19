# Ruling: the front-page frame budget is judged only on a hardware WebGL renderer (D1555)

**Status:** ruled by the owner, 2026-12-19 (D1555). Implemented in PR #1090, squash-merged into main as `bb8376bad`.
**By:** owner, answering the coordinator's recommendation of option 1: "your recommendation".

## Why

- The front-page proof (`web/scripts/front-proof.mjs`, `judgeFrames` / `proveFrames`) times animation frames against a budget of 17 ms median and 34 ms 95th percentile. The design spec ties that budget to the proof machine, an NVIDIA L4.
- GitHub-hosted runners have no GPU, so Chrome and Edge render WebGL in software (ANGLE on SwiftShader). There the sign-in page's full-screen per-pixel symbol shader takes about 200 to 380 ms a frame.
- Since #793 sampled frames per chapter, the sign-in sample was judged whenever runner load was below the core count, so main failed every hosted run.

## Options put to the owner

1. Judge the budget only on a hardware WebGL renderer; record software samples as unjudged, with the renderer named.
2. Make the shader cheap in software. This conflicts with the spec's budget table and two frozen answer keys, and by estimate still misses 17 ms.
3. Run frame timing only on the L4 for front-page changes. This needs an L4 runner and costs money.

## Ruling: option 1

- The renderer is read from the page (WebGL debug renderer info).
- A sample on a software renderer is recorded as unjudged with the renderer named. Software patterns include SwiftShader and "Software Renderer" (Apple Software Renderer, for example); the full list is `softwareRenderer` in `web/scripts/front-proof.mjs`.
- A masked or missing renderer name counts as unknown, and the sample is unjudged.
- The 17 ms / 34 ms budget is unchanged and is still judged on a hardware renderer.

## Consequence

- After this ruling no automated job judges the frame budget: hosted runners always render in software, and no workflow runs the proof in `--mode frames` on the L4.
- The budget is checked only by a manual L4 run. A green hosted run says nothing about frame time.

## Parked (end batch)

- `record.json` does not save the renderer of a judged sample.
