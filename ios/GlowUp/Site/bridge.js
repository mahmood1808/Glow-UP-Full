// Injected into every GlowUp page in the iPhone app.
// 1) POST requests (forms and fetch) go to the in-app Python engine through Swift, because WebKit drops the
//    body of POSTs sent to a custom URL scheme. GET requests are served by the app's URL scheme handler.
// 2) window.AndroidApp: the same native API the pages already use on Android (haptics, steps, files, ...).
(() => {
  if (window.__glowBridge) return;
  window.__glowBridge = true;
  const H = window.webkit && window.webkit.messageHandlers;
  if (!H || !H.engine) return;
  const native = (type, extra) => { try { H.glowup.postMessage(Object.assign({ type }, extra || {})); } catch (e) {} };

  const toB64 = buf => new Promise(resolve => {
    if (!buf || !buf.byteLength) { resolve(""); return; }
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] || "");
    r.readAsDataURL(new Blob([buf]));
  });
  const fromB64 = s => { const bin = atob(s || ""); const out = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i); return out; };
  const local = u => { const x = new URL(u, location.href); return x.pathname + x.search; };
  const headerOf = (list, name) => { const h = (list || []).find(p => p[0].toLowerCase() === name); return h ? h[1] : ""; };

  async function send(request, follow) {
    const headers = {};
    request.headers.forEach((v, k) => { headers[k] = v; });
    const body = await toB64(await request.arrayBuffer());
    return H.engine.postMessage({ method: request.method, path: local(request.url), headers, body, follow });
  }

  // ---------- fetch(): POST/PUT/DELETE to our own pages ----------
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const request = new Request(input, init);
    const url = new URL(request.url, location.href);
    if (url.origin !== location.origin || request.method === "GET" || request.method === "HEAD") return realFetch(input, init);
    const r = await send(request, true);
    const empty = r.status === 204 || r.status === 304;
    const res = new Response(empty ? null : fromB64(r.body), { status: r.status, headers: r.headers });
    Object.defineProperty(res, "url", { value: location.origin + r.url });
    Object.defineProperty(res, "redirected", { value: r.url !== local(request.url) });
    return res;
  };

  // ---------- normal form posts ----------
  const saveDownload = (r, fallbackName) => {
    const m = /filename="?([^";]+)"?/.exec(headerOf(r.headers, "content-disposition"));
    native("saveFileB64", { name: m ? m[1] : fallbackName, data: r.body });
  };
  async function post(form, submitter) {
    const action = (submitter && submitter.getAttribute("formaction")) || form.getAttribute("action") || location.href;
    const data = new FormData(form);
    if (submitter && submitter.name) data.append(submitter.name, submitter.value || "");
    let r;
    try {
      r = await send(new Request(new URL(action, location.href), { method: "POST", body: data }), false);
    } catch (e) {
      form.querySelectorAll("button[aria-busy]").forEach(b => { b.disabled = false; b.removeAttribute("aria-busy"); });
      native("toast", { text: "حصل خطأ، جرّب تاني" });
      return;
    }
    if (r.status >= 300 && r.status < 400) { location.assign(location.origin + local(headerOf(r.headers, "location") || "/")); return; }
    if (/attachment/i.test(headerOf(r.headers, "content-disposition"))) {
      saveDownload(r, "glowup.txt");
      form.querySelectorAll("button[aria-busy]").forEach(b => { b.disabled = false; b.removeAttribute("aria-busy"); });
      return;
    }
    const html = new TextDecoder().decode(fromB64(r.body));
    history.replaceState(null, "", r.url || local(action));
    document.open(); document.write(html); document.close();
    install();
  }
  const isPost = (form, submitter) =>
    ((submitter && submitter.getAttribute("formmethod")) || form.getAttribute("method") || "get").toLowerCase() === "post";
  function onSubmit(e) {
    const form = e.target;
    if (e.defaultPrevented || !(form instanceof HTMLFormElement) || !isPost(form, e.submitter)) return;
    e.preventDefault();
    post(form, e.submitter);
  }
  function install() { window.removeEventListener("submit", onSubmit); window.addEventListener("submit", onSubmit); }
  install();
  const realSubmit = HTMLFormElement.prototype.submit;
  HTMLFormElement.prototype.submit = function () { if (isPost(this, null)) post(this, null); else realSubmit.call(this); };

  // ---------- the native API the pages use (same names as Android) ----------
  window.AndroidApp = {
    haptic: kind => native("haptic", { kind: kind || "tick" }),
    setTheme: (dark, color) => native("theme", { dark: !!dark, color: color || "" }),
    setStepCounter: on => native("steps", { on: !!on }),
    stepStatus: () => window.__glowSteps || "off",
    askSteps: () => native("askSteps"),
    saveFile: (name, text) => native("saveFile", { name, text }),
    setReminder: () => native("replan"),
    testReminder: () => native("testNotify"),
    testNotification: () => native("testNotify"),
    askNotifications: () => native("askNotify")
  };
  window.__glowSetSteps = s => { window.__glowSteps = s; document.dispatchEvent(new Event("steps-changed")); };
})();
