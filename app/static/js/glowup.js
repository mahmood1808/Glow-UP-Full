/* GlowUp shared front-end helpers: theme, toast, confirm dialogs, CSRF-aware fetch, charts. */
(() => {
  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";
  const root = document.documentElement;

  // ---------- toast ----------
  let toastTimer;
  const toast = (text, kind = "") => {
    const t = document.getElementById("toast");
    if (!t || !text) return;
    t.textContent = text;
    t.className = "toast " + kind;
    t.hidden = false;
    try { if (window.AndroidApp && window.AndroidApp.haptic) window.AndroidApp.haptic(kind === "error" ? "reject" : "confirm"); } catch (e) {}
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 3400);
  };

  // ---------- API calls (JSON, CSRF header, Arabic error messages) ----------
  const api = async (url, { method = "GET", body, raw = false } = {}) => {
    const opts = { method, headers: { "X-CSRF-Token": csrf(), "Accept": "application/json" }, credentials: "same-origin" };
    if (body !== undefined) {
      if (body instanceof FormData) opts.body = body;
      else { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    }
    let res;
    try { res = await fetch(url, opts); }
    catch (e) { const err = new Error("مفيش اتصال بالسيرفر. اتأكد إن نافذة GlowUp مفتوحة."); err.network = true; throw err; }
    if (raw) return res;
    let data = null;
    try { data = await res.json(); } catch (e) { /* not json */ }
    if (res.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.hash); throw new Error("سجل دخولك الأول"); }
    if (!res.ok) {
      const err = new Error((data && (data.error || data.message)) || "حصل خطأ (" + res.status + ")");
      err.status = res.status; err.data = data; throw err;
    }
    return data;
  };

  // ---------- confirm dialog ----------
  const dialog = document.getElementById("confirm-dialog");
  const ask = (text, { title = "متأكد؟", ok = "أيوه، كمّل" } = {}) => new Promise(resolve => {
    if (!dialog || !dialog.showModal) { resolve(window.confirm(text)); return; }
    dialog.querySelector("#confirm-title").textContent = title;
    dialog.querySelector("#confirm-text").textContent = text;
    dialog.querySelector("#confirm-ok").textContent = ok;
    const done = v => { dialog.close(); resolve(v); };
    dialog.querySelector("#confirm-ok").onclick = () => done(true);
    dialog.querySelector("#confirm-cancel").onclick = () => done(false);
    dialog.oncancel = () => resolve(false);
    dialog.onclick = e => { if (e.target === dialog) done(false); };
    dialog.showModal();
    dialog.querySelector("#confirm-cancel").focus();
  });
  document.addEventListener("submit", async e => {
    const form = e.target;
    if (!form.dataset || !form.dataset.confirm || form.dataset.confirmed) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (await ask(form.dataset.confirm)) {
      form.dataset.confirmed = "1";
      if (form.requestSubmit) form.requestSubmit(e.submitter || undefined); else form.submit();
      delete form.dataset.confirmed;
    }
  }, true);

  // ---------- loading state for normal form posts ----------
  document.addEventListener("submit", e => {
    const form = e.target;
    if (e.defaultPrevented || form.hasAttribute("data-ajax") || form.method !== "post") return;
    const btn = e.submitter || form.querySelector("button:not([type=button])");
    if (btn) setTimeout(() => { btn.disabled = true; btn.setAttribute("aria-busy", "true"); }, 0);
  });
  addEventListener("pageshow", () => document.querySelectorAll("button[aria-busy]").forEach(b => { b.disabled = false; b.removeAttribute("aria-busy"); }));

  // ---------- theme ----------
  const isDark = () => root.dataset.theme === "dark" || (root.dataset.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.querySelectorAll("[data-theme-toggle]").forEach(b => b.addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("glowup-theme", next); } catch (e) {}
    const body = new FormData(); body.set("theme", next); body.set("csrf", csrf());
    fetch("/account/theme", { method: "POST", body, headers: { "X-Requested-With": "fetch" } }).catch(() => {});
    document.dispatchEvent(new CustomEvent("themechange"));
  }));

  // ---------- charts (Chart.js, loaded per page) ----------
  const color = name => getComputedStyle(document.body).getPropertyValue(name).trim();
  const charts = [];
  const chart = (canvas, config) => {
    if (!window.Chart || !canvas) return null;
    const ink = color("--muted"), line = color("--line");
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = ink;
    Chart.defaults.borderColor = line;
    const c = new Chart(canvas, config);
    charts.push([c, canvas, config]);
    return c;
  };
  document.addEventListener("themechange", () => setTimeout(() => {
    for (let i = charts.length - 1; i >= 0; i--) if (!charts[i][0].canvas) charts.splice(i, 1);  // drop destroyed charts
    charts.forEach(([c]) => { c.options.color = color("--muted"); c.update("none"); });
  }, 30));

  // ---------- flash messages: also announce as toast on small screens ----------
  const flash = document.querySelector(".flashes .note");
  if (flash && innerWidth < 600) flash.scrollIntoView({ block: "nearest" });

  // ---------- motion: cards fade up once as they enter, numbers count up, a soft light follows the pointer ----------
  const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const countUp = el => {
    const target = Number(el.dataset.count), suffix = el.dataset.suffix || "";
    if (!isFinite(target) || still()) return;
    const fmt = n => Math.round(n).toLocaleString("en-US") + suffix;
    const t0 = performance.now(), dur = 1100;
    const step = now => { const p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3); el.textContent = fmt(target * e); if (p < 1) requestAnimationFrame(step); };
    el.textContent = fmt(0); requestAnimationFrame(step);
  };
  const io = "IntersectionObserver" in window ? new IntersectionObserver(entries => entries.forEach(en => {
    if (!en.isIntersecting) return;
    en.target.classList.add("in"); io.unobserve(en.target);
    en.target.querySelectorAll("[data-count]").forEach(countUp);
  }), { rootMargin: "0px 0px -6% 0px", threshold: 0.08 }) : null;
  let batch = 0, batchTimer = null;
  const reveal = (scope = document) => {
    if (!io || still()) return;
    scope.querySelectorAll(".bento > .card, .section-head, .mod .card, .mod .ls-hero, main .panel").forEach(el => {
      if (el.classList.contains("rv") || el.closest("dialog")) return;
      el.classList.add("rv"); el.style.setProperty("--i", Math.min(batch++, 8));
      io.observe(el);
    });
    clearTimeout(batchTimer); batchTimer = setTimeout(() => { batch = 0; }, 120);
  };
  const main = document.querySelector("main");
  if (main) {
    reveal(main);
    new MutationObserver(muts => { if (muts.some(m => m.addedNodes.length)) reveal(main); }).observe(main, { childList: true, subtree: true });
    // pointer light on cards
    main.addEventListener("pointermove", e => {
      const card = e.target.closest(".bento > .card, .mod .card, .panel");
      if (!card || still() || e.pointerType !== "mouse") return;
      card.classList.add("glow-track");
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", (e.clientX - r.left) + "px"); card.style.setProperty("--my", (e.clientY - r.top) + "px");
    }, { passive: true });
  }

  // welcome photos drift a little with the pointer
  const mosaic = document.querySelector("[data-mosaic]");
  if (mosaic) document.addEventListener("pointermove", e => {
    if (still() || e.pointerType !== "mouse") return;
    const x = e.clientX / innerWidth - .5, y = e.clientY / innerHeight - .5;
    mosaic.style.setProperty("--px", (x * -14).toFixed(1) + "px"); mosaic.style.setProperty("--py", (y * -10).toFixed(1) + "px");
  }, { passive: true });

  // ---------- phone app (Android): haptics, system bar colours, step counter, native file saving ----------
  const A = window.AndroidApp;
  const haptic = kind => { try { A && A.haptic && A.haptic(kind || "tick"); } catch (e) { /* older app */ } };
  if (A) {
    document.documentElement.classList.add("app");
    const syncBars = () => { try { A.setTheme(isDark(), getComputedStyle(document.body).getPropertyValue("--bg").trim() || (isDark() ? "#0c1424" : "#eaf1fb")); } catch (e) {} };
    syncBars(); document.addEventListener("themechange", () => setTimeout(syncBars, 30));
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncBars);
    const wantSteps = root.dataset.phoneSteps;
    if (wantSteps) { try { A.setStepCounter(wantSteps === "on"); } catch (e) {} }
    document.addEventListener("click", e => {
      const el = e.target.closest("button, .btn, .tabbar a, .subnav a, .tile, .option, .quick a, .cbox, input[type=checkbox], input[type=radio], .seg label, .hero-dots button");
      if (el) haptic(el.matches(".tabbar a, .subnav a") ? "select" : "tick");
    }, { passive: true });
    document.addEventListener("submit", () => haptic("confirm"), true);
    // long lists / sheets: tell the app when pull-to-refresh must not trigger
    const sheetOpen = () => !!document.querySelector("dialog[open]");
    window.GlowUpCanRefresh = () => scrollY <= 0 && !sheetOpen();
  }

  window.GlowUp = { api, toast, ask, chart, color, csrf, isDark, reveal, still, haptic };
})();
