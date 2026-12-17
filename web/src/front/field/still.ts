// The still picture, for a window where WebGL2 is not there, a shader fails, the context is lost or has
// been given up: the figure's dots at their settled light on a flat canvas, the symbol's until a chapter's
// step asks for another.
import { DEFAULT_PICTURE, sceneLight, shownDots, type Picture } from "./scenes";

const LEVELS = 8;

/** Draw the figure on `canvas` for a window of `width` x `height` CSS pixels at `ratio` canvas pixels each. */
export function drawStill(
  canvas: HTMLCanvasElement,
  width: number,
  height: number,
  ratio: number,
  picture: Picture = DEFAULT_PICTURE,
) {
  // Rounded down, so the canvas never holds more pixels than the budget.
  canvas.width = Math.floor(width * ratio);
  canvas.height = Math.floor(height * ratio);
  // A flat canvas that gives no context stays blank: the sign-in form does not depend on it.
  const paint = canvas.getContext("2d");
  if (!paint) return;
  paint.setTransform(ratio, 0, 0, ratio, 0, 0);
  paint.clearRect(0, 0, width, height);
  // The dot colour is the page's own variable; the strength is the alpha.
  paint.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--dot").trim();
  const dots = shownDots(picture.scene, width, height);
  // Beyond the step's light the dots are dim, as on the moving field.
  const [head] = sceneLight(picture);
  // Compare the Runs edge at the same precision as the vertex phase and the shader uniform.
  const edge = picture.scene === "runs" ? Math.fround(head) : head + 0.01;
  const cell = height / 150;
  // Dots of near the same light share one path and one fill.
  const levels = Array.from({ length: LEVELS }, () => [] as number[]);
  for (let i = 0; i < dots.length; i += 4) {
    const phase = dots[i + 3] ?? 0;
    const strength = dots[i + 2] ?? 0;
    const light = phase < 0 ? strength * 0.93 : strength * (phase > edge ? 0.2 : 1);
    if (light >= 0.004)
      levels[Math.min(LEVELS - 1, Math.floor(light * LEVELS))]?.push(
        dots[i] ?? 0,
        dots[i + 1] ?? 0,
      );
  }
  levels.forEach((points, level) => {
    const light = (level + 0.5) / LEVELS;
    const radius = 0.53 * cell * Math.sqrt(light);
    paint.globalAlpha = Math.min(1, 0.35 + light * 0.75);
    paint.beginPath();
    for (let i = 0; i < points.length; i += 2) {
      paint.moveTo((points[i] ?? 0) + radius, points[i + 1] ?? 0);
      paint.arc(points[i] ?? 0, points[i + 1] ?? 0, radius, 0, 2 * Math.PI);
    }
    paint.fill();
  });
}
