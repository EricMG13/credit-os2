import { readFileSync, realpathSync, statSync } from "node:fs";
import path from "node:path";

export function readConnectedAsset(distDir, pathname) {
  let cleanPath;
  try {
    cleanPath = decodeURIComponent(pathname).replace(/^\/+/, "");
  } catch (error) {
    if (!(error instanceof URIError)) console.error("Invalid connected asset request", error);
    return { status: 400 };
  }
  if (cleanPath.includes("\0")) return { status: 400 };

  try {
    const root = realpathSync(distDir);
    const requested = path.resolve(root, cleanPath);
    if (!requested.startsWith(`${root}${path.sep}`)) return { status: 404 };
    const target = realpathSync(requested);
    if (!target.startsWith(`${root}${path.sep}`) || !statSync(target).isFile()) {
      return { status: 404 };
    }
    return { status: 200, extension: path.extname(requested), body: readFileSync(target) };
  } catch (error) {
    // A missing, unreadable or concurrently removed fixture asset is unavailable to the browser.
    if (!["ENOENT", "ENOTDIR", "ELOOP", "EACCES", "EPERM"].includes(error?.code)) {
      console.error("Unable to read connected fixture asset", error);
    }
    return { status: 404 };
  }
}
