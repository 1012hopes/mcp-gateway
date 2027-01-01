#!/usr/bin/env node
// D5 console selftest helper: drive headless Chrome over the DevTools Protocol.
//
// Usage: node scripts/d5_cdp.mjs
//   Reads JSON-line RPC commands from stdin and writes JSON-line responses to
//   stdout.  Chrome is launched headless with a throw-away profile; no user
//   profile or browser extension is touched.  Commands:
//     {"id":1,"cmd":"navigate","url":"http://127.0.0.1:8766/","waitMs":1200}
//     {"id":2,"cmd":"eval","expr":"document.title"}
//     {"id":3,"cmd":"click","selector":"..."}
//     {"id":4,"cmd":"wait","ms":300}
//     {"id":5,"cmd":"shot","path":"...","full":true,"selector":null}
//     {"id":6,"cmd":"clickTimed","selector":"...","shots":[{"atMs":130,"path":"..."}]}
//     {"id":7,"cmd":"close"}
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import readline from "node:readline";

const CHROME =
  process.env.D5_CHROME || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const PROFILE = mkdtempSync(join(tmpdir(), "d5-cdp-"));
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, Math.max(0, ms)));

const chrome = spawn(
  CHROME,
  [
    "--headless=new",
    "--remote-debugging-port=0",
    "--user-data-dir=" + PROFILE,
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-gpu",
    "--hide-scrollbars",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--window-size=1440,1000",
    "about:blank",
  ],
  { stdio: ["ignore", "ignore", "pipe"], windowsHide: true }
);

let stderrBuf = "";
let wsUrl = null;
let ws = null;
let nextId = 1;
const pending = new Map();
let sessionId = null;

function cleanup() {
  try {
    if (ws && ws.readyState === 1) ws.close();
  } catch (_) {}
  try {
    chrome.kill();
  } catch (_) {}
  try {
    rmSync(PROFILE, { recursive: true, force: true });
  } catch (_) {}
}

process.on("exit", cleanup);

function send(method, params = {}, sess = sessionId) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    const payload = { id, method, params };
    if (sess) payload.sessionId = sess;
    ws.send(JSON.stringify(payload));
  });
}

function evalValue(expr) {
  return send("Runtime.evaluate", {
    expression: expr,
    returnByValue: true,
    awaitPromise: true,
    userGesture: true,
  }).then((res) => {
    if (res.exceptionDetails) {
      const text =
        (res.exceptionDetails.exception && res.exceptionDetails.exception.description) ||
        res.exceptionDetails.text ||
        "evaluation failed";
      throw new Error(text);
    }
    return res.result ? res.result.value : undefined;
  });
}

async function waitReady(timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const state = await evalValue("document.readyState");
      if (state === "complete") return true;
    } catch (_) {}
    await sleep(100);
  }
  throw new Error("page did not reach readyState=complete");
}

async function capture({ path, full = false, selector = null, pad = 14 }) {
  const params = { format: "png", fromSurface: true, captureBeyondViewport: true };
  if (selector) {
    const rect = await evalValue(
      `(function(){var el=document.querySelector(${JSON.stringify(selector)});
        if(!el) return null; var r=el.getBoundingClientRect();
        return {x:r.left+window.scrollX,y:r.top+window.scrollY,w:r.width,h:r.height};})()`
    );
    if (!rect) throw new Error("selector not found: " + selector);
    params.clip = {
      x: Math.max(0, Math.floor(rect.x - pad)),
      y: Math.max(0, Math.floor(rect.y - pad)),
      width: Math.max(1, Math.ceil(rect.w + pad * 2)),
      height: Math.max(1, Math.ceil(rect.h + pad * 2)),
      scale: 1,
    };
  } else if (full) {
    const metrics = await send("Page.getLayoutMetrics");
    const cs = metrics.cssContentSize || metrics.contentSize;
    params.clip = {
      x: 0,
      y: 0,
      width: Math.max(1, Math.ceil(cs.width)),
      height: Math.max(1, Math.ceil(cs.height)),
      scale: 1,
    };
  }
  const shot = await send("Page.captureScreenshot", params);
  const buf = Buffer.from(shot.data, "base64");
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, buf);
  return { path, bytes: buf.length, clip: params.clip || null };
}

async function dispatch(msg) {
  const cmd = msg.cmd;
  if (cmd === "navigate") {
    await send("Page.navigate", { url: msg.url });
    await sleep(120);
    await waitReady(msg.timeoutMs || 15000);
    await sleep(msg.waitMs || 600);
    return { url: msg.url, title: await evalValue("document.title") };
  }
  if (cmd === "wait") {
    await sleep(msg.ms || 100);
    return { waited: msg.ms || 100 };
  }
  if (cmd === "eval") {
    return { value: await evalValue(msg.expr) };
  }
  if (cmd === "click") {
    const ok = await evalValue(
      `(function(){var el=document.querySelector(${JSON.stringify(msg.selector)});
        if(!el) return false; el.click(); return true;})()`
    );
    return { clicked: !!ok };
  }
  if (cmd === "shot") {
    return await capture(msg);
  }
  if (cmd === "clickTimed") {
    const shots = (msg.shots || []).slice().sort((a, b) => a.atMs - b.atMs);
    const clicked = await evalValue(
      `(function(){var el=document.querySelector(${JSON.stringify(msg.selector)});
        if(!el) return false; el.click(); return true;})()`
    );
    if (!clicked) throw new Error("selector not found: " + msg.selector);
    const tClick = Date.now();
    let overlayDetectedMs = null;
    if (msg.waitSelector) {
      const deadline = Date.now() + (msg.waitTimeoutMs || 2500);
      while (Date.now() < deadline) {
        const present = await evalValue(
          `!!document.querySelector(${JSON.stringify(msg.waitSelector)})`
        );
        if (present) {
          overlayDetectedMs = Date.now() - tClick;
          break;
        }
        await sleep(10);
      }
    }
    const t0 = Date.now();
    const out = [];
    for (const item of shots) {
      const waitMs = item.atMs - (Date.now() - t0);
      if (waitMs > 0) await sleep(waitMs);
      const actualMs = Date.now() - t0;
      let probe = null;
      if (msg.probeExpr) {
        try {
          probe = await evalValue(msg.probeExpr);
        } catch (err) {
          probe = { error: String(err && err.message ? err.message : err) };
        }
      }
      const res = await capture(item);
      out.push({ ...res, atMs: item.atMs, actualMs, probe });
    }
    return { clicked: true, overlayDetectedMs, shots: out };
  }
  if (cmd === "close") {
    try {
      await send("Browser.close", {}, undefined);
    } catch (_) {}
    setTimeout(() => {
      cleanup();
      process.exit(0);
    }, 150);
    return { closing: true };
  }
  throw new Error("unknown command: " + cmd);
}

function boot() {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Chrome DevTools endpoint timeout")), 30000);
    chrome.stderr.on("data", (chunk) => {
      stderrBuf += chunk.toString("utf8");
      const m = stderrBuf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m && !wsUrl) {
        wsUrl = m[1];
        clearTimeout(timer);
        resolve(wsUrl);
      }
    });
    chrome.on("exit", (code) => {
      if (!wsUrl) {
        clearTimeout(timer);
        reject(new Error("Chrome exited before DevTools was ready, code=" + code));
      }
    });
  });
}

async function main() {
  await boot();
  ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", () => reject(new Error("DevTools websocket error")), {
      once: true,
    });
  });
  ws.addEventListener("message", (ev) => {
    let msg;
    try {
      msg = JSON.parse(typeof ev.data === "string" ? ev.data : ev.data.toString());
    } catch (_) {
      return;
    }
    if (msg.id && pending.has(msg.id)) {
      const p = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) p.reject(new Error(msg.error.message || JSON.stringify(msg.error)));
      else p.resolve(msg.result || {});
    }
  });

  const target = await send("Target.createTarget", { url: "about:blank" }, undefined);
  const attached = await send(
    "Target.attachToTarget",
    { targetId: target.targetId, flatten: true },
    undefined
  );
  sessionId = attached.sessionId;
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1440,
    height: 1000,
    deviceScaleFactor: 1,
    mobile: false,
  });
  process.stdout.write(JSON.stringify({ ready: true, chrome: CHROME }) + "\n");

  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", async (line) => {
    const text = line.trim();
    if (!text) return;
    let msg;
    try {
      msg = JSON.parse(text);
    } catch (err) {
      process.stdout.write(JSON.stringify({ id: null, ok: false, error: "bad json" }) + "\n");
      return;
    }
    try {
      const result = await dispatch(msg);
      process.stdout.write(JSON.stringify({ id: msg.id, ok: true, result }) + "\n");
    } catch (err) {
      process.stdout.write(
        JSON.stringify({ id: msg.id, ok: false, error: String(err && err.message ? err.message : err) }) + "\n"
      );
    }
  });
  rl.on("close", () => {
    cleanup();
    process.exit(0);
  });
}

main().catch((err) => {
  process.stderr.write("d5_cdp fatal: " + (err && err.stack ? err.stack : err) + "\n");
  cleanup();
  process.exit(1);
});
