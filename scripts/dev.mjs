#!/usr/bin/env node
// Start the whole Aentazo stack for local development with ONE command (Windows, macOS, Linux):
//
//   pnpm dev                     # from the repo root: API http://localhost:8000 + worker + dashboard http://localhost:3000
//   API_PORT=8001 WEB_PORT=3100 pnpm dev
//
// Needs (one-time, see docs/setup/local-dev.md): apps/api/.venv with `pip install -e ".[dev]"`, apps/api/.env,
// `python -m app.cli migrate` + `bootstrap`, and `pnpm install`. Ctrl+C stops all three processes.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const apiDir = path.join(root, "apps", "api");
const webDir = path.join(root, "apps", "web");
const win = process.platform === "win32";
const py = path.join(apiDir, ".venv", win ? "Scripts" : "bin", win ? "python.exe" : "python");
const nextBin = path.join(webDir, "node_modules", "next", "dist", "bin", "next");
const API_PORT = process.env.API_PORT || "8000";
const WEB_PORT = process.env.WEB_PORT || "3000";

function fail(msg) {
  console.error(`\nERROR: ${msg}\n`);
  process.exit(1);
}

if (!existsSync(py)) {
  fail(`Python venv missing. One-time setup:\n  cd apps/api\n  python -m venv .venv\n  ${win ? ".\\.venv\\Scripts\\pip" : ".venv/bin/pip"} install -e ".[dev]"`);
}
if (!existsSync(nextBin)) fail("Dashboard dependencies missing. Run `pnpm install` in the repo root.");
if (!existsSync(path.join(apiDir, ".env"))) {
  console.warn("WARNING: apps/api/.env not found — copy apps/api/.env.example to apps/api/.env (docs/setup/local-dev.md).");
}

const COLORS = { api: "\x1b[36m", worker: "\x1b[35m", web: "\x1b[32m" };
const procs = [];
let stopping = false;

function prefix(name, chunk) {
  const tag = `${COLORS[name] || ""}[${name}]\x1b[0m `;
  return chunk
    .toString()
    .split(/\r?\n/)
    .filter((line, i, all) => line.length > 0 || i < all.length - 1)
    .map((line) => tag + line)
    .join("\n") + "\n";
}

function start(name, cmd, args, cwd, env = {}) {
  const child = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
  child.stdout.on("data", (d) => process.stdout.write(prefix(name, d)));
  child.stderr.on("data", (d) => process.stderr.write(prefix(name, d)));
  child.on("exit", (code) => {
    if (!stopping) {
      console.error(`[${name}] exited with code ${code}; stopping the others`);
      stop(code ?? 1);
    }
  });
  procs.push(child);
}

function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  console.log("\nStopping API, worker and dashboard…");
  for (const p of procs) {
    if (p.exitCode !== null) continue;
    if (win) spawn("taskkill", ["/pid", String(p.pid), "/t", "/f"], { stdio: "ignore" });
    else p.kill("SIGTERM");
  }
  setTimeout(() => process.exit(code), 1500);
}

process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));

console.log("Starting Aentazo");
console.log(`  API        http://localhost:${API_PORT}/api/v1/health`);
console.log(`  Dashboard  http://localhost:${WEB_PORT}/login`);
console.log("  Worker     runs agents and workflows in the background");
console.log("  Ctrl+C stops everything\n");

start("api", py, ["-m", "uvicorn", "app.main:app", "--reload", "--reload-dir", "app", "--reload-dir", "aentazo", "--port", API_PORT], apiDir);
start("worker", py, ["-m", "app.worker"], apiDir);
start("web", process.execPath, [nextBin, "dev", "--port", WEB_PORT], webDir, {
  API_INTERNAL_URL: `http://localhost:${API_PORT}`,
  NEXT_TELEMETRY_DISABLED: "1",
});
