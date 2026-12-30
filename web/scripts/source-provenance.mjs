import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { lstat, readdir, readFile, realpath, stat } from "node:fs/promises";
import path from "node:path";
import { isDeepStrictEqual } from "node:util";

const sourceDirectories = [
  "src",
  "react_frontend",
  "apps/issuer-library",
  "proof",
  "web/src",
  "web/scripts",
  "web/public",
];
const sourceFiles = [
  "AGENTS.md",
  "SOURCE-COMMIT.txt",
  "pyproject.toml",
  "uv.lock",
  "tests/fixtures/cp1-instruction-pr/answer-key.json",
  "web/index.html",
  "web/connected.html",
  "web/front.html",
  "web/snapshot.html",
  "web/package.json",
  "web/package-lock.json",
  "web/tsconfig.json",
  "web/vite.config.ts",
  "web/vite.connected.config.ts",
  "web/vite.front.config.ts",
  "web/vite.snapshot.config.ts",
];
const maxFiles = 30000;
const maxBytes = 256 * 1024 * 1024;

async function filesUnder(root, relative, total = { count: 0 }) {
  const absolute = path.join(root, relative);
  let entries;
  try {
    entries = await readdir(absolute, { withFileTypes: true });
  } catch (error) {
    if (error.code === "ENOENT") return [];
    throw error;
  }
  const files = [];
  for (const entry of entries) {
    if (entry.name === "__pycache__" || entry.name === ".pytest_cache") continue;
    const child = path.posix.join(relative, entry.name);
    if (entry.isFile()) {
      total.count += 1;
      if (total.count > maxFiles) throw new Error("Source fingerprint exceeds the file limit");
      files.push(child);
    } else if (entry.isDirectory()) files.push(...(await filesUnder(root, child, total)));
  }
  return files;
}

function gitOutput(root, args) {
  try {
    return execFileSync("git", args, {
      cwd: root,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
  } catch {
    return null;
  }
}

function gitResult(root, args) {
  try {
    const output = execFileSync("git", args, {
      cwd: root,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
    return { ok: true, output, stderr: "" };
  } catch (error) {
    return { ok: false, output: "", stderr: String(error.stderr ?? error.message).trim() };
  }
}

async function gitMetadata(root) {
  const rootPath = await realpath(root);
  const topLevel = gitOutput(rootPath, ["rev-parse", "--show-toplevel"]);
  if (topLevel && path.relative(rootPath, topLevel) === "") {
    const status = gitOutput(rootPath, ["status", "--porcelain=v1", "--untracked-files=all"]);
    return {
      available: true,
      commit: gitOutput(rootPath, ["rev-parse", "HEAD"]),
      tree: gitOutput(rootPath, ["rev-parse", "HEAD^{tree}"]),
      clean: status === null ? null : status === "",
    };
  }
  try {
    await lstat(path.join(rootPath, ".git"));
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
    return { available: false, commit: null, tree: null, clean: null };
  }
  return {
    available: true,
    commit: null,
    tree: null,
    clean: null,
  };
}

export async function sourceProvenance(root) {
  const files = new Set(sourceFiles);
  const total = { count: 0 };
  for (const directory of sourceDirectories)
    for (const file of await filesUnder(root, directory, total)) files.add(file);
  const ordered = [...files].sort();
  if (ordered.length > maxFiles) throw new Error("Source fingerprint exceeds the file limit");

  const hash = createHash("sha256");
  let totalBytes = 0;
  let includedFiles = 0;
  for (const file of ordered) {
    let contents;
    try {
      const metadata = await stat(path.join(root, file));
      if (totalBytes + metadata.size > maxBytes)
        throw new Error("Source fingerprint exceeds the size limit");
      contents = await readFile(path.join(root, file));
    } catch (error) {
      if (error.code === "ENOENT") continue;
      throw error;
    }
    totalBytes += contents.length;
    if (totalBytes > maxBytes) throw new Error("Source fingerprint exceeds the size limit");
    includedFiles += 1;
    hash.update(file);
    hash.update("\0");
    hash.update(contents);
    hash.update("\0");
  }

  const git = await gitMetadata(root);
  return {
    git_available: git.available,
    git_commit: git.commit,
    git_tree: git.tree,
    git_clean: git.clean,
    source_sha256: hash.digest("hex"),
    source_file_count: includedFiles,
    source_bytes: totalBytes,
  };
}

export function requireCleanGitSource(source, required) {
  if (!required || !source.git_available) return;
  if (source.git_commit === null || source.git_clean !== true)
    throw new Error("Hosted merge proof requires a committed, clean Git worktree");
}

export function assertManifestMatches(actual, expected) {
  if (!isDeepStrictEqual(actual, expected))
    throw new Error("Served build manifest differs from the retained local build manifest");
}

export async function builtBundleHashes(connectedAssets) {
  const bundles = {};
  for (const entry of await readdir(connectedAssets, { withFileTypes: true })) {
    if (!entry.isFile() || !/\.(?:js|css)$/u.test(entry.name)) continue;
    const bytes = await readFile(path.join(connectedAssets, entry.name));
    bundles[entry.name] = createHash("sha256").update(bytes).digest("hex");
  }
  return bundles;
}

export function verifyServedBundle(pathname, bytes, builtBundles) {
  const prefix = "/connected-assets/";
  if (!pathname.startsWith(prefix) || path.basename(pathname) !== pathname.slice(prefix.length))
    throw new Error(`Unexpected connected asset path ${pathname}`);
  const filename = pathname.slice(prefix.length);
  const actual = createHash("sha256").update(bytes).digest("hex");
  if (builtBundles[filename] !== actual)
    throw new Error(`Served bundle ${pathname} differs from the recorded build artifact`);
  return actual;
}

/**
 * The proof's base: the merge base of the source commit with the ref the caller names in
 * `CREDIT_OS_PROOF_BASE`, else with `origin/$GITHUB_BASE_REF` (set on pull requests); an empty
 * variable counts as unset. With neither, the base is recorded as unknown, with the reason; there
 * is no default ref. A named ref that git cannot resolve, or a source that is not a git checkout,
 * fails the proof.
 */
export function proofBase(root, source, env = process.env) {
  const named = env.CREDIT_OS_PROOF_BASE || null;
  const ref = named ?? (env.GITHUB_BASE_REF ? `origin/${env.GITHUB_BASE_REF}` : null);
  if (ref === null)
    return {
      base_ref: null,
      base_commit: null,
      base_reason: "no base ref given (CREDIT_OS_PROOF_BASE or GITHUB_BASE_REF)",
    };
  const unresolved = (detail) =>
    new Error(`Cannot resolve the proof base ${JSON.stringify(ref)} in ${root}: ${detail}`);
  if (source.git_commit === null) throw unresolved("the source has no git commit");
  const resolved = gitResult(root, [
    "rev-parse",
    "--verify",
    "--end-of-options",
    `${ref}^{commit}`,
  ]);
  if (!resolved.ok) throw unresolved(`the ref does not resolve. ${resolved.stderr}`);
  const merged = gitResult(root, ["merge-base", "--end-of-options", source.git_commit, ref]);
  if (!merged.ok || !/^[0-9a-f]{40}$/u.test(merged.output))
    throw new Error(
      `The proof base ${JSON.stringify(ref)} in ${root} shares no history with the source commit ${source.git_commit}. ${merged.stderr}`,
    );
  const commit = merged.output;
  const variable = named === null ? "GITHUB_BASE_REF" : "CREDIT_OS_PROOF_BASE";
  return {
    base_ref: ref,
    base_commit: commit,
    base_reason: `merge base of the source commit with ${variable}`,
  };
}
