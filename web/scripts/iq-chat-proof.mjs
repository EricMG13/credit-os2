import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

const project = fileURLToPath(new URL("../../", import.meta.url));
const python = path.join(
  project,
  ".venv",
  ...(process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"]),
);
const loopback = /^http:\/\/127\.0\.0\.1:\d+\/$/u;
const roles = ["admin", "admin2", "a"];
const cleanups = new WeakMap();

function launchChatService(args) {
  const env = { PYTHONPATH: path.join(project, "src") };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const child = spawn(python, ["-m", "proof.iq_chat_serve", ...args], {
    cwd: project,
    env,
    stdio: ["pipe", "pipe", "pipe"],
  });
  child.stdin.on("error", (error) => {
    if (error.code !== "EPIPE") {
      console.error(`IQ chat proof stdin error: ${error.code ?? error.message}`);
    }
  });
  let stderr = "";
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (chunk) => {
    stderr = (stderr + chunk).slice(-8000);
  });
  const exited = new Promise((resolve, reject) => {
    child.once("error", reject);
    child.once("close", (code) => resolve(code));
  });

  async function stop() {
    if (!child.stdin.destroyed) child.stdin.end();
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    try {
      await exited.catch((error) => {
        console.error(`IQ chat proof service stop error: ${error.code ?? error.message}`);
      });
    } finally {
      clearTimeout(timer);
    }
  }

  return { child, exited, stop, stderr: () => stderr };
}

function parseAnnouncement(line, expectedJourney) {
  let result;
  try {
    result = JSON.parse(line);
  } catch {
    // A JSON parser's error can quote the session tokens in a truncated announcement.
    throw new Error("Invalid JSON from the IQ chat proof service");
  }
  if (
    !loopback.test(result?.endpoint) ||
    result?.journey !== expectedJourney ||
    result?.testPrice !== "1.00" ||
    !roles.every((role) => /^[\w-]{43}$/u.test(result?.tokens?.[role]))
  ) {
    throw new Error("Invalid IQ chat proof service announcement");
  }
  return result;
}

async function readAnnouncement(service, expectedJourney) {
  const lines = createInterface({ input: service.child.stdout });
  let timer;
  const first = new Promise((resolve) => lines.once("line", resolve));
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("IQ chat proof service did not start")), 30000);
  });
  try {
    const line = await Promise.race([
      first,
      deadline,
      service.exited.then((code) => {
        throw new Error(`IQ chat proof service exited (${String(code)})`);
      }),
    ]);
    return parseAnnouncement(line, expectedJourney);
  } finally {
    clearTimeout(timer);
    lines.close();
    service.child.stdout.resume();
  }
}

export async function startIqChat(journey, { web } = {}) {
  if (typeof journey !== "string" || journey.trim() === "") {
    throw new Error("IQ chat journey name is required");
  }
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-chat-"));
  const root = path.join(workspace, "root");
  const accountsDir = path.join(workspace, "accounts");
  const args = ["--root", root, "--accounts-dir", accountsDir, "--port", "0", "--journey", journey];
  if (web !== undefined) args.push("--web", web);
  const service = launchChatService(args);
  let announcement;
  try {
    announcement = await readAnnouncement(service, journey);
  } catch (error) {
    await service.stop();
    await rm(workspace, { recursive: true, force: true });
    throw new Error(`Could not start proof.iq_chat_serve. ${service.stderr()}`, { cause: error });
  }
  const { endpoint, tokens, testPrice } = announcement;
  const contexts = new Map();
  const handle = {
    endpoint,
    root,
    journey,
    testPrice,
    tokens,
    async context(browser, role) {
      if (!roles.includes(role)) throw new Error("Unknown IQ chat proof account");
      if (!contexts.has(role)) {
        const pending = browser.newContext({ serviceWorkers: "block" }).then(async (context) => {
          await context.addCookies([
            { name: "credit_os_session", value: tokens[role], url: endpoint, httpOnly: true },
          ]);
          return context;
        });
        contexts.set(role, pending);
      }
      return contexts.get(role);
    },
    release(name) {
      if (typeof name !== "string" || !name.trim() || /[\r\n]/u.test(name)) {
        throw new Error("Invalid barrier name");
      }
      if (!service.child.stdin.writable) {
        throw new Error("IQ chat proof service stdin is not writable");
      }
      service.child.stdin.write(`release ${name.trim()}\n`);
    },
  };
  cleanups.set(handle, async () => {
    const opened = await Promise.allSettled([...contexts.values()]);
    await Promise.allSettled(
      opened.filter((item) => item.status === "fulfilled").map((item) => item.value.close()),
    );
    await service.stop();
    await rm(workspace, { recursive: true, force: true });
  });
  return handle;
}

export async function stopIqChat(server) {
  if (!server) return;
  const cleanup = cleanups.get(server);
  if (cleanup) {
    cleanups.delete(server);
    await cleanup();
  }
}
