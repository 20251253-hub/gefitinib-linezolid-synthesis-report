import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join } from "node:path";
import { createInterface } from "node:readline";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import { inside, plainDirectory, plainFile, samePath } from "./files.mjs";
import { setPrivateWindowsDirectory } from "./prepare.mjs";

const here = plainDirectory(dirname(fileURLToPath(import.meta.url)));
const fixturePlugin = join(here, "private-bridge-plugin.mjs");
const preparedHosts = new WeakSet();

export function preparePrivateHost(executable, { database, reviewed, runRoot } = {}) {
  const binary = realpathSync(executable);
  plainFile(binary, true);
  if (reviewed && !database) throw new Error("Existing OpenCode database path required");
  if (database !== undefined) {
    if (!isAbsolute(database)) throw new Error("Expected an absolute database path");
    plainFile(database);
  }
  const parent = plainDirectory(runRoot);
  const root = mkdtempSync(join(parent, reviewed ? "bridge-" : "bridge-fixture-"));
  setPrivateWindowsDirectory(root);
  const dirs = Object.fromEntries(["home", "data", "config", "cache", "state", "temp", "project", "appdata",
    "localappdata", "plugin"].map((name) => [name, join(root, name)]));
  for (const path of Object.values(dirs)) mkdirSync(path);
  const db = database ?? join(root, "fixture.sqlite");
  const config = join(dirs.config, "opencode");
  const explicit = join(root, "bridge-opencode.json");
  const status = join(root, "bridge-result.json");
  const start = join(root, "bridge-start");
  const plugin = reviewed ? join(here, "reviewed-bridge-plugin.mjs") : fixturePlugin;
  if (reviewed) writeFileSync(join(root, "reviewed-spec.json"), JSON.stringify(reviewed.spec), { flag: "wx", mode: 0o600 });
  writeFileSync(join(dirs.plugin, "server.ts"),
    "export { default } from " + JSON.stringify(pathToFileURL(plugin).href) + ";\n", { flag: "wx" });
  writeFileSync(explicit, JSON.stringify({ plugins: [pathToFileURL(dirs.plugin).href],
    providers: { upstage: { settings: { baseURL: "https://api.upstage.ai/v1" } } } }), { flag: "wx" });
  const system = process.env.SystemRoot ?? process.env.SYSTEMROOT;
  if (!system) throw new Error("Windows system path unavailable");
  const env = {
    SystemRoot: system, WINDIR: system, Path: join(system, "System32"),
    USERPROFILE: dirs.home, HOME: dirs.home, APPDATA: dirs.appdata, LOCALAPPDATA: dirs.localappdata,
    TEMP: dirs.temp, TMP: dirs.temp, XDG_DATA_HOME: dirs.data, XDG_CONFIG_HOME: dirs.config,
    XDG_CACHE_HOME: dirs.cache, XDG_STATE_HOME: dirs.state, OPENCODE_TEST_HOME: dirs.home,
    OPENCODE_DB: db, OPENCODE_CONFIG_DIR: config, OPENCODE_CONFIG: explicit,
    OPENCODE_CONFIG_PROJECT_DISABLE: "1", OPENCODE_DISABLE_MODELS_FETCH: "1", OPENCODE_DISABLE_FFF: "1",
    GIT_CONFIG_NOSYSTEM: "1", GIT_CEILING_DIRECTORIES: root, CI: "1", NO_COLOR: "1",
    PI_WRITER_BRIDGE_ROOT: root, PI_WRITER_BRIDGE_DB: db,
    ...(reviewed ? { PI_WRITER_REVIEWED_SPEC_SHA256: reviewed.digest } : {}),
  };
  const host = Object.freeze({ root, cwd: dirs.project, executable: binary, env: Object.freeze(env), db, status, start,
    existingDatabase: database !== undefined, reviewed: Boolean(reviewed),
    pluginId: reviewed ? "pi.writer-reviewed-readonly" : "pi.writer-private-launch-fixture",
    paths: Object.freeze({ home: dirs.home, db, data: join(dirs.data, "opencode"), config, cache: join(dirs.cache, "opencode"),
      state: join(dirs.state, "opencode"), tmp: join(dirs.temp, "opencode"), bin: join(dirs.cache, "opencode", "bin"),
      log: join(dirs.data, "opencode", "log"), repos: join(dirs.data, "opencode", "repos") }) });
  preparedHosts.add(host);
  return host;
}

function assertPrivateHost(host) {
  if (!Object.entries(host.paths).every(([name, path]) =>
    name === "db" && host.existingDatabase || inside(host.root, path))
      || existsSync(host.db) !== host.existingDatabase || existsSync(join(host.paths.data, "auth.json"))) {
    throw new Error("Unexpected host storage paths");
  }
  const invoke = (args) => spawnSync(host.executable, args, {
    cwd: host.cwd, env: host.env, encoding: "utf8", timeout: 45_000, windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 * 1024,
  });
  const version = invoke(["--version"]);
  if (version.status !== 0 || version.stdout.trim() !== "opencode v2.0.18") throw new Error("Unsupported OpenCode executable");
  const paths = invoke(["debug", "paths"]);
  const found = new Map((paths.stdout ?? "").trimEnd().split(/\r?\n/).map((line) => {
    const [, name, path] = /^(\w+)\s+(.+)$/.exec(line) ?? [];
    return [name, path];
  }));
  if (paths.status !== 0 || found.size !== Object.keys(host.paths).length
      || Object.entries(host.paths).some(([name, path]) => !found.get(name) || !samePath(path, found.get(name)))) {
    throw new Error("Host storage path mismatch");
  }
}

function getEndpoint(line) {
  try {
    const url = new URL(JSON.parse(line).url);
    if (url.protocol === "http:" && url.hostname === "127.0.0.1" && url.port
        && !url.username && !url.password && url.pathname === "/" && !url.search && !url.hash) return url;
  } catch { /* Ignore raw native stdout. */ }
  throw new Error("Invalid private server endpoint");
}

const metadataPaths = new Set(["/api/model/default", "/api/plugin"]);

export async function runPrivateHost(host, { activationOnly = false } = {}) {
  if (!preparedHosts.delete(host)) throw new Error("Expected a fresh locally prepared host");
  assertPrivateHost(host);
  const password = randomBytes(32).toString("base64url");
  const child = spawn(host.executable, ["serve", "--stdio", "--hostname", "127.0.0.1", "--port", "0"], {
    cwd: host.cwd, env: { ...host.env, OPENCODE_PASSWORD: password },
    windowsHide: true, shell: false, stdio: ["pipe", "pipe", "ignore"],
  });
  child.stdin.on("error", () => {});
  const closed = new Promise((resolve) => child.once("close", resolve));
  const lines = createInterface({ input: child.stdout });
  let timer;
  try {
    const line = await new Promise((resolve, reject) => {
      lines.once("line", resolve);
      child.once("error", () => reject(new Error("Private server failed to start")));
      child.once("exit", () => reject(new Error("Private server exited before readiness")));
      timer = setTimeout(() => reject(new Error("Private server readiness timed out")), 45_000);
    });
    clearTimeout(timer);
    const endpoint = getEndpoint(line);
    const request = (name, authenticated) => {
      if (!metadataPaths.has(name)) throw new Error("Unapproved fixture route");
      const url = new URL(name, endpoint);
      url.searchParams.set("location[directory]", host.cwd);
      const headers = authenticated ? { authorization: "Basic " + Buffer.from("opencode:" + password).toString("base64") } : {};
      return fetch(url, { headers, redirect: "error", signal: AbortSignal.timeout(20_000) });
    };
    const unauthorized = await request("/api/plugin", false);
    await unauthorized.body?.cancel();
    if (unauthorized.status !== 401) throw new Error("Private server accepted unauthenticated traffic");
    const ready = await request("/api/model/default", true);
    await ready.body?.cancel();
    if (!ready.ok) throw new Error("Private server metadata was unavailable");

    for (let attempt = 0; attempt < 20; attempt++) {
      const response = await request("/api/plugin", true);
      if (!response.ok) {
        await response.body?.cancel();
        throw new Error("Private plugin metadata was unavailable");
      }
      const plugins = (await response.json()).data;
      const plugin = plugins.find((entry) => entry.id === host.pluginId);
      if (plugin?.state.status === "active") {
        const proof = { root: host.root, privatePathsVerified: true, unauthenticatedRejected: true, pluginLoaded: true };
        if (activationOnly) return proof;
        writeFileSync(host.start, "start\n", { flag: "wx", mode: 0o600 });
        const deadline = Date.now() + (host.reviewed ? 36 * 60_000 : 20_000);
        while (!existsSync(host.status)) {
          if (child.exitCode !== null || child.signalCode !== null || Date.now() >= deadline) {
            throw new Error("Private bridge did not complete within the lease");
          }
          await delay(250);
        }
        return proof;
      }
      if (plugin?.state.status === "failed") throw new Error("Private bridge plugin failed to load");
      await delay(500);
    }
    throw new Error("Private fixture plugin did not activate");
  } finally {
    clearTimeout(timer);
    child.stdin.end();
    const kill = setTimeout(() => child.kill(), 4000);
    await closed;
    clearTimeout(kill);
    lines.close();
  }
}
