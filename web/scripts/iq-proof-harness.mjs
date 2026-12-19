import { execFileSync, spawn } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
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
const roles = ["a", "b", "reader", "admin"];

function launch(module, args) {
  const env = { PYTHONPATH: path.join(project, "src") };
  for (const key of ["PATH", "LANG", "TMPDIR", "TMP", "TEMP", "SystemRoot", "LOCALAPPDATA"]) {
    if (process.env[key] !== undefined) env[key] = process.env[key];
  }
  const child = spawn(python, ["-m", module, ...args], {
    cwd: project,
    env,
    stdio: ["ignore", "pipe", "pipe"],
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
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    try {
      await exited;
    } finally {
      clearTimeout(timer);
    }
  }

  return { child, exited, stop, stderr: () => stderr };
}

function signedInAnnouncement(line) {
  let result;
  try {
    result = JSON.parse(line);
  } catch {
    // A JSON parser's error can quote the session tokens in a truncated announcement.
    throw new Error("Invalid JSON from the signed-in proof service");
  }
  if (
    !loopback.test(result?.endpoint) ||
    !Array.isArray(result.runs) ||
    !result.runs.every((folder) => typeof folder === "string") ||
    !roles.every((role) => /^[\w-]{43}$/u.test(result.tokens?.[role]))
  ) {
    throw new Error("Invalid signed-in proof service announcement");
  }
  return result;
}

async function announcement(service, parse) {
  const lines = createInterface({ input: service.child.stdout });
  let timer;
  const first = new Promise((resolve) => lines.once("line", resolve));
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("Proof service did not start")), 30000);
  });
  try {
    const line = await Promise.race([
      first,
      deadline,
      service.exited.then((code) => {
        throw new Error(`Proof service exited (${code})`);
      }),
    ]);
    return parse(line);
  } finally {
    clearTimeout(timer);
    lines.close();
    service.child.stdout.resume();
  }
}

async function start(resources, module, args, parse) {
  const service = launch(module, args);
  resources.defer(() => service.stop());
  try {
    return await announcement(service, parse);
  } catch (error) {
    throw new Error(`Could not start ${module}. ${service.stderr()}`, { cause: error });
  }
}

export async function startIqService(
  resources,
  { scenario = "base", refusedStore = false, web } = {},
) {
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const root = path.join(workspace, "root");
  const args = [
    "--root",
    root,
    "--accounts-dir",
    path.join(workspace, "accounts"),
    "--port",
    "0",
    "--scenario",
    scenario,
  ];
  if (web !== undefined) args.push("--web", web);
  if (refusedStore) args.push("--refused-store");
  const { endpoint, runs, tokens } = await start(
    resources,
    "proof.iq_serve",
    args,
    signedInAnnouncement,
  );
  const contexts = new Map();

  return {
    endpoint,
    root,
    runs,
    async context(browser, role) {
      if (!roles.includes(role)) throw new Error("Unknown IQ proof account");
      if (!contexts.has(role)) {
        const pending = browser.newContext({ serviceWorkers: "block" }).then(async (context) => {
          resources.defer(() => context.close());
          await context.addCookies([
            { name: "credit_os_session", value: tokens[role], url: endpoint, httpOnly: true },
          ]);
          return context;
        });
        contexts.set(role, pending);
      }
      return contexts.get(role);
    },
    async republish(next) {
      const writer = launch("proof.iq_serve", ["--root", root, "--republish", next]);
      writer.child.stdout.resume();
      const timer = setTimeout(() => writer.child.kill("SIGKILL"), 30000);
      try {
        const code = await writer.exited;
        if (code !== 0) throw new Error(`Could not publish ${next}. ${writer.stderr()}`);
      } finally {
        clearTimeout(timer);
      }
    },
  };
}

export async function startSyntheticService(resources) {
  const root = await mkdtemp(path.join(tmpdir(), "iq-synthetic-"));
  resources.defer(() => rm(root, { recursive: true, force: true }));
  const endpoint = await start(
    resources,
    "proof.serve",
    ["--root", root, "--port", "0"],
    (line) => {
      if (!loopback.test(line)) throw new Error("Invalid synthetic proof service address");
      return line;
    },
  );
  return { endpoint };
}

/** The commit the proof ran on. A tree without git cannot say, and the proof then fails. */
export function proofRevision(directory) {
  try {
    return execFileSync("git", ["rev-parse", "HEAD"], {
      cwd: directory,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  } catch (error) {
    throw new Error(
      `The IQ proof needs a git checkout at ${directory} to record its revision: ${String(error.stderr ?? error.message).trim()}`,
      { cause: error },
    );
  }
}

export async function createIqArtifacts() {
  const base = path.join(project, "proof-artifacts");
  await mkdir(base, { recursive: true });
  const directory = await mkdtemp(path.join(base, "iq-"));
  const revision = proofRevision(project);
  await writeFile(path.join(directory, "proof.json"), JSON.stringify({ revision }, null, 2) + "\n");
  return {
    directory,
    capture: (page, step) =>
      page.screenshot({ path: path.join(directory, `${step}.png`), animations: "disabled" }),
  };
}
