// GlowUp engine: Python (Pyodide) + the GlowUp Flask app, running inside a hidden WebView of the iPhone app.
// Swift talks to it with callAsyncJavaScript (glowupHandle, glowupPlan, ...) and gets plain objects back.
"use strict";
const BASE = location.origin + "/";
const tell = (type, extra) => {
  try { window.webkit.messageHandlers.engine.postMessage(Object.assign({ type }, extra || {})); } catch (e) { /* not in the app */ }
};
let py = null, gi = null;

const plain = proxy => {
  if (!proxy || typeof proxy.toJs !== "function") return proxy;
  const out = proxy.toJs({ dict_converter: Object.fromEntries, create_pyproxies: false });
  proxy.destroy();
  return out;
};

async function bytes(path) {
  const res = await fetch(BASE + path);
  if (!res.ok) throw new Error(path + " -> " + res.status);
  return new Uint8Array(await res.arrayBuffer());
}

async function boot() {
  const manifest = await (await fetch(BASE + "manifest.json")).json();
  tell("status", { text: "بنجهز بايثون" });
  py = await loadPyodide({ indexURL: BASE + "pyodide/" });
  tell("status", { text: "بنحمّل المكتبات" });
  await py.loadPackage(manifest.pyodide_packages, { messageCallback: () => {}, errorCallback: m => tell("log", { text: m }) });
  await py.loadPackage(manifest.wheels.map(w => BASE + "wheels/" + w), { messageCallback: () => {} });

  tell("status", { text: "بنجهز GlowUp" });
  py.unpackArchive(await bytes(manifest.app_zip), "zip", { extractDir: "/glowup" });

  // the user's saved files (database, settings, ...) from the app's storage
  const files = await (await fetch(BASE + "__data__/index.json")).json();
  py.FS.mkdirTree("/data");
  for (const rel of files) {
    const dir = rel.split("/").slice(0, -1).join("/");
    if (dir) py.FS.mkdirTree("/data/" + dir);
    py.FS.writeFile("/data/" + rel, await bytes("__data__/" + rel.split("/").map(encodeURIComponent).join("/")));
  }
  py.runPython("import sys; sys.path.insert(0, '/glowup')");
  gi = py.pyimport("glowup_ios");
  gi.boot("/data");
  tell("ready", { tz: new Date().getTimezoneOffset(), pytz: py.runPython("import time; -time.localtime().tm_gmtoff // 60") });
}

// one page request: {method, path, headers, body (base64), follow}
window.glowupHandle = async req => {
  const headers = py.toPy(req.headers || {});
  try {
    return plain(gi.handle(req.method || "GET", req.path || "/", headers, req.body || "", !!req.follow));
  } finally {
    headers.destroy();
  }
};
window.glowupSetSteps = async args => plain(gi.set_steps(args.json || "{}"));
window.glowupPlan = async args => plain(gi.plan(args.now || "", args.shown || "[]"));
window.glowupPreview = async args => plain(gi.preview(args.now || ""));
window.glowupAction = async args => plain(gi.action(args.name || "", args.when || ""));

boot().catch(e => tell("error", { text: String(e && (e.message || e)) }));
