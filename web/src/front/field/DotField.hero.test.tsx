// The sweep into the Workspace shows the whole symbol whatever the scroll (W3-01).
import { afterEach, describe, expect, it } from "vitest";
import { glCanvas, glStateOf, installDoubles, step } from "./canvasDouble";
import { mount } from "./mount";

installDoubles();

// One frame's uniform calls: the dot pass makes eight (R, P, t, c, dpr, m, A, B), then the symbol pass
// begins with u_hero.
const HERO_CALL = 8;

const scrolled = Object.getOwnPropertyDescriptor(window, "scrollY");
afterEach(() => {
  if (scrolled) Object.defineProperty(window, "scrollY", scrolled);
  else Reflect.deleteProperty(window, "scrollY");
});

describe("the sweep", () => {
  it("draws the symbol pass at full strength though the page is scrolled part way down the hero", () => {
    // 20% of the window's height down: the symbol pass has faded to about half.
    Object.defineProperty(window, "scrollY", { configurable: true, value: 180 });
    const { sweep } = mount();
    const state = glStateOf(glCanvas());
    step(16);
    state.uniforms = [];
    step(16);
    expect(state.uniforms[HERO_CALL]?.[0]).toBeLessThan(1); // not sweeping: faded with the scroll
    sweep();
    step(16);
    state.uniforms = [];
    step(16);
    expect(state.uniforms[HERO_CALL]).toEqual([1]);
  });
});
