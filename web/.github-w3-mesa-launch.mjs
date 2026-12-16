import { writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const flags = [
  "--ignore-gpu-blocklist",
  "--use-gl=angle",
  "--use-angle=gl",
  "--ozone-platform=x11",
];
const launch = chromium.launch.bind(chromium);
chromium.launch = async (options) => {
  const browser = await launch({ ...options, args: [...(options.args ?? []), ...flags] });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const renderer = await page.evaluate(() => {
      const gl = document.createElement("canvas").getContext("webgl2");
      const info = gl?.getExtension("WEBGL_debug_renderer_info");
      return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : null;
    });
    await context.close();
    const result = { channel: options.channel, version: browser.version(), renderer, flags };
    await writeFile(process.env.W3_MESA_RENDERER, JSON.stringify(result, null, 2));
    console.log("W3 Mesa renderer", result.channel, result.version, renderer);
    if (!/ANGLE.*Mesa.*llvmpipe/i.test(renderer ?? "") || /SwiftShader/i.test(renderer)) {
      throw new Error(`Expected ANGLE Mesa llvmpipe WebGL2, got ${renderer ?? "none"}`);
    }
    return browser;
  } catch (error) {
    await browser.close();
    throw error;
  }
};
