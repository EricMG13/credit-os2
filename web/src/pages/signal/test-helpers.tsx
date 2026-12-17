// Shared set-up for the Signal page and slice tests: render Signal pages on the Signal fixture,
// the page query, the settle wait and the fixture copy helpers. Test-only: no test's expected value lives here.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import fixture from "../../../test-fixtures/signal-scenes.json";
import { useHashRoute } from "../../route";
import { PageHeader } from "../../shell/PageHeader";
import { Shell } from "../../shell/Shell";
import { matchRoute } from "../route-match";
import { SourceContext } from "../source";
import { signalRoutes } from "./routes";
import { readSlice } from "./slice";

export type Json = { [key: string]: Json } | Json[] | string | number | boolean | null;
export type Members = { [key: string]: Json };
export type Scene = (typeof fixture.slice.scenes)[number];

const HOME = signalRoutes.find((route) => route.home !== undefined)?.home ?? "";
const TEST_SECTIONS = [
  { area: "library", href: "#/" },
  { area: "model", href: "#/model" },
  { area: "run", href: "#/run" },
  { area: "signal", href: "#/signal" },
] as const;

/** Test-only host matching `signalRoutes` without mounting Signal in static `<App>`. */
function SignalTestHost({ slice }: { slice: unknown }) {
  const route = useHashRoute();
  const trimmed = route.endsWith("/") ? route.slice(0, -1) : route;
  const target = trimmed === "" || trimmed === "/signal" ? HOME : route;
  const matched = matchRoute(target, signalRoutes);
  if (matched === null) {
    return (
      <Shell current={null} sections={TEST_SECTIONS}>
        <PageHeader title="Page not found" />
        <p className="mt-6 text-text-secondary">No page has this address</p>
      </Shell>
    );
  }
  const parsed = readSlice(slice);
  if (parsed.kind === "invalid") {
    return (
      <Shell current="signal" sections={TEST_SECTIONS}>
        <PageHeader title={matched.route.title} />
        <p className="mt-6 text-text-secondary">This part of the library could not be read</p>
        <p className="mt-2 text-text-secondary">{parsed.reason}</p>
      </Shell>
    );
  }
  return (
    <Shell current="signal" bleed sections={TEST_SECTIONS}>
      <SourceContext.Provider value={{ schema: "credit-os-data/1", issuers: [], signal: slice }}>
        {matched.route.render(matched.params)}
      </SourceContext.Provider>
    </Shell>
  );
}

/** Renders the Signal host at `hash` with `slice` (the fixture's own unless a test passes a replacement). */
export function show(hash: string, ...rest: [slice?: unknown]) {
  const slice = rest.length > 0 ? rest[0] : fixture.slice;
  window.location.hash = `#${hash}`;
  return render(<SignalTestHost slice={slice} />);
}

/** Queries within the Signal page itself, without the channel list beside it. */
export const page = () => within(document.getElementById("signal-content") as HTMLElement);

/** Chooses a native feed filter by the label displayed in its option list. */
export function chooseFeedOption(label: string, name: string) {
  const select = screen.getByRole<HTMLSelectElement>("combobox", { name: label, exact: true });
  const option = within(select).getByRole<HTMLOptionElement>("option", { name, exact: true });
  fireEvent.change(select, { target: { value: option.value } });
}

/** Lets the animation frames after a close run, where the dialog library restores focus by itself. */
export const settled = () =>
  act(async () => {
    for (let i = 0; i < 5; i += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  });

/** A copy of the fixture slice with scene `scene` changed at `path` (`undefined` deletes the member). */
export function change(scene: number, path: (string | number)[], value: Json | undefined): unknown {
  const copy = structuredClone(fixture.slice) as unknown as { scenes: Json[] };
  let at: Json = copy.scenes[scene] ?? null;
  for (const step of path.slice(0, -1)) at = (at as Members)[step] ?? null;
  const last = path[path.length - 1] ?? "";
  if (value === undefined) Reflect.deleteProperty(at as Members, last);
  else (at as Members)[last] = value;
  return copy;
}

/** A copy of the fixture whose "main" scene (index 0) is changed by `edit`. */
export function withMain(edit: (scene: Scene) => void): unknown {
  const copy = structuredClone(fixture.slice);
  const main = copy.scenes[0];
  if (main === undefined) throw new Error("the fixture has a first scene");
  edit(main);
  return copy;
}

// Every page test starts from its own hash and leaves none behind.
afterEach(() => {
  window.location.hash = "";
});
