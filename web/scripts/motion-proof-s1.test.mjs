import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";
import { captureMedia, startPrint } from "./motion-proof-s1.mjs";

function makeSandbox() {
  const sandbox = {
    performance: Object.create({ now: () => 500 }),
    requestAnimationFrame: (callback) => setTimeout(() => callback(sandbox.performance.now()), 0),
    DOMMatrixReadOnly: class {
      isIdentity = true;
    },
  };
  sandbox.window = sandbox;
  return { sandbox, context: vm.createContext(sandbox) };
}

function makeTarget(context, sandbox, item, waitFor) {
  return {
    and: () => ({ waitFor }),
    evaluate: (fn, arg) => {
      sandbox.__item = item;
      sandbox.__arg = arg;
      return vm.runInContext(`(${fn.toString()})(window.__item, window.__arg)`, context);
    },
  };
}

test("startPrint restores performance.now when target evaluation throws", async () => {
  const { sandbox, context } = makeSandbox();
  const item = {
    click() {},
    getAttribute: () => "page",
    querySelector: () => ({ style: { transform: "none" } }),
  };
  const page = { locator: () => ({}) };
  const target = makeTarget(context, sandbox, item, async () => undefined);

  await assert.rejects(
    () => startPrint(page, target),
    /Print proof did not catch a marker in flight/u,
  );
  assert.equal(Object.hasOwn(sandbox.performance, "now"), false);
  assert.equal(sandbox.performance.now(), 500);
});

test("captureMedia resets media and performance.now when startPrint rejects", async () => {
  const { sandbox, context } = makeSandbox();
  const emulateCalls = [];
  const item = {
    click() {},
    getAttribute: () => null,
    querySelector: () => null,
  };
  const page = {
    isClosed: () => false,
    locator: () => ({}),
    emulateMedia: async (options) => {
      emulateCalls.push(options);
    },
    evaluate: (fn) => vm.runInContext(`(${fn.toString()})()`, context),
  };
  const printTarget = makeTarget(context, sandbox, item, async () => {
    await new Promise((resolve) => setTimeout(resolve, 10));
    throw new Error("waitFor timed out");
  });

  await assert.rejects(
    () => captureMedia(page, item, item, "s1", "/tmp", [printTarget, item], ["print"]),
    /waitFor timed out/u,
  );
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(sandbox.__s1PrintActive, false);
  assert.equal(Object.hasOwn(sandbox.performance, "now"), false);
  assert.equal(sandbox.performance.now(), 500);
  assert.deepEqual(emulateCalls, [{ media: "screen", forcedColors: "none" }]);
});
