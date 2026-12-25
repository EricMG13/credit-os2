// Proof only: an encrypted front at this machine's own IP address, and Edge signing in through it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { createRequire } from "node:module";
const { chromium } = createRequire(path.resolve("web/package.json"))("playwright");
const [origin, backend, keyFile, certFile, evidence, email, passcode] = process.argv.slice(2);
const code = process.env.PROOF_INVITE;
const url = new URL(origin);
const port = Number(url.port || 443);
const front = https.createServer(
  { key: readFileSync(keyFile), cert: readFileSync(certFile) },
  (request, response) => {
    const upstream = http.request(
      { host: "127.0.0.1", port: Number(backend), method: request.method, path: request.url, headers: request.headers },
      (reply) => {
        response.writeHead(reply.statusCode, reply.rawHeaders);
        reply.pipe(response);
      },
    );
    upstream.on("error", () => response.writeHead(502).end());
    request.pipe(upstream);
  },
);
await new Promise((resolve, reject) => front.once("error", reject).listen(port, url.hostname, resolve));
const browser = await chromium.launch({ channel: "msedge", headless: true });
const results = {};
try {
  // The certificate is the runner's own and self-signed; trusting it is IT's part on a real host.
  const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await page.goto(`${origin}/sign-in`);
  await page.screenshot({ path: path.join(evidence, "sign-in.png") });
  await page.getByRole("button", { name: "I have an invite", exact: true }).click();
  await page.getByLabel("Invite code", { exact: true }).fill(code);
  await page.getByLabel("Work email", { exact: true }).fill(email);
  await page.getByLabel("New passcode", { exact: true }).fill(passcode);
  await page.locator("#front-submit").click();
  await page.waitForURL(`${origin}/workspace`);
  await page.reload();
  const loaded = async () => {
    await page.getByText("Loading Credit OS").waitFor({ state: "detached" });
    await page.getByRole("link", { name: "Library", exact: true }).first().waitFor();
  };
  await loaded();
  assert.equal(new URL(page.url()).pathname, "/workspace", "the session was lost on reload");
  await page.screenshot({ path: path.join(evidence, "workspace.png") });
  const cookies = await context.cookies();
  results.cookies = cookies.map(({ name, domain, secure, httpOnly, path: p }) => ({ name, domain, secure, httpOnly, path: p }));
  const session = cookies.find((cookie) => cookie.name === "__Host-credit_os_session");
  assert.ok(session?.secure && session.httpOnly && session.path === "/", "session cookie");
  assert.equal(session.domain, url.hostname);
  await page.goto(`${origin}/signal`);
  await loaded();
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(evidence, "signal.png") });
  const get = (route) => page.evaluate(async (r) => (await fetch(r)).status, route);
  results.me = await get("/auth/me");
  results.feed = await get("/signal/api/feed?view=latest");
  results.diagnostics = await get("/connected/admin/runtime-diagnostics");
  const wrongHost = await new Promise((resolve, reject) => {
    http.get({ host: "127.0.0.1", port: Number(backend), path: "/sign-in" }, (r) => { r.resume(); resolve(r.statusCode); }).on("error", reject);
  });
  results.loopbackAddress = wrongHost;
  assert.equal(wrongHost, 403, "the loopback address must be refused in office mode");
  // Signed out in the page, then the session no longer opens anything.
  const out = await page.evaluate(async () => (await fetch("/auth/sign-out", { method: "POST" })).status);
  results.signOut = out;
  results.afterSignOut = await get("/signal/api/feed?view=latest");
  await page.goto(`${origin}/sign-in`);
  await page.getByLabel("Work email", { exact: true }).fill(email);
  await page.getByLabel("Passcode", { exact: true }).fill(passcode);
  await page.locator("#front-submit").click();
  await page.waitForURL(`${origin}/workspace`);
  await loaded();
  results.signInAgain = true;
  assert.deepEqual(
    [results.me, results.feed, results.diagnostics, results.signOut, results.afterSignOut],
    [200, 200, 200, 204, 401],
  );
} finally {
  console.log(JSON.stringify(results, null, 1));
  await browser.close();
  front.close();
  front.closeAllConnections();
}
