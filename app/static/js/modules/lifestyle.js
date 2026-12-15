/* Lifestyle & Habits front end (original: Mind Garden static/app.js), Arabic, inside GlowUp.
   Plain JavaScript; login, CSRF, toasts and dialogs come from the platform (glowup.js). */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v) => (v == null ? "–" : Math.round(v * 100) + "%");
const n1 = (v) => (v == null ? "–" : (Math.round(v * 10) / 10).toString());
const fmtDate = (s) => (s ? new Date(s + "T00:00:00").toLocaleDateString("ar-EG-u-nu-latn", { day: "numeric", month: "short" }) : "–");
const fmtNum = (v) => Number(v).toLocaleString("en-US");
const CLASS_AR = { High: "عالية", Moderate: "متوسطة", Low: "منخفضة" };
const TREND_AR = { up: "طالع", down: "نازل", stable: "ثابت" };
const PRIORITY_AR = { high: "عالية", medium: "متوسطة", low: "منخفضة" };

const root = document.getElementById("ls-app");
const state = { uid: Number(root.dataset.uid), user: { name: root.dataset.name }, health: null, ref: null };

function store(key, val) {
  try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { return null; }
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: { "Content-Type": "application/json", "X-CSRF-Token": GlowUp.csrf(), "Accept": "application/json" }, credentials: "same-origin" };
  if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
  let res;
  try { res = await fetch("/lifestyle/api" + path, init); }
  catch (e) { throw new Error("مفيش اتصال بالسيرفر. اتأكد إن نافذة GlowUp مفتوحة."); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* ignore */ }
  if (res.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.hash); }
  if (!res.ok) {
    const err = new Error((data && data.error) || res.statusText);
    err.status = res.status; err.code = data && data.code;
    throw err;
  }
  return data;
}

function toast(msg, isErr) { GlowUp.toast(msg, isErr ? "error" : ""); }
function askDate(title, value) {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.innerHTML = `<form method="dialog" class="dialog"><h2>${esc(title)}</h2><label>التاريخ<input type="date" name="d" value="${esc(value)}" required></label><div class="actions"><button value="ok">تمام</button><button value="cancel" class="soft" formnovalidate>إلغاء</button></div></form>`;
    document.body.append(dlg);
    dlg.addEventListener("close", () => { const v = dlg.returnValue === "ok" ? dlg.querySelector("input").value : null; dlg.remove(); resolve(v); });
    dlg.showModal();
  });
}

function formData(form) {
  const o = {};
  new FormData(form).forEach((v, k) => { if (v !== "") o[k] = v; });
  return o;
}

function addDays(iso, n) {
  const d = new Date(iso + "T00:00:00"); d.setDate(d.getDate() + n);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}
function todayIso() { return addDays(new Date().toISOString().slice(0, 10), 0); }
function nextLogDate(ref, days) { return days > 0 && ref ? addDays(ref, 1) : todayIso(); }

/* ----------------------------------------------------------------- charts (inline SVG) */
function niceMax(v) { if (v <= 0) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))); const f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p; }

function lineChart({ labels, series, min = 0, max, ref, label }) {
  const W = 640, H = 230, L = 36, R = 14, T = 14, B = 28;
  const all = series.flatMap((s) => s.values).filter((v) => v != null);
  if (!all.length) return '<div class="empty">لسه مفيش بيانات.</div>';
  const hi = max != null ? max : niceMax(Math.max(...all));
  const x = (i) => L + (labels.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (labels.length - 1));
  const y = (v) => T + (1 - (v - min) / (hi - min)) * (H - T - B);
  let g = "";
  for (let k = 0; k <= 4; k++) {
    const v = min + ((hi - min) * k) / 4;
    g += `<line class="grid-line" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${n1(v)}</text>`;
  }
  const step = Math.max(1, Math.ceil(labels.length / 6));
  const lastIdx = labels.length - 1, lastShown = lastIdx - (lastIdx % step);
  labels.forEach((lb, i) => {
    if (i % step === 0) g +=`<text x="${x(i)}" y="${H - 8}" text-anchor="${i === 0 ? "start" : "middle"}">${esc(lb)}</text>`;
  });
  if (lastIdx % step !== 0 && lastIdx - lastShown >= step * 0.7) g += `<text x="${x(lastIdx)}" y="${H - 8}" text-anchor="end">${esc(labels[lastIdx])}</text>`;
  if (ref != null) g += `<line class="ref-line" x1="${L}" x2="${W - R}" y1="${y(ref.value)}" y2="${y(ref.value)}"/><text x="${W - R}" y="${y(ref.value) - 5}" text-anchor="end" style="fill:var(--warn)">${esc(ref.label)}</text>`;
  series.forEach((s) => {
    let d = "";
    s.values.forEach((v, i) => { if (v != null) d += (d ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); });
    g += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>`;
    s.values.forEach((v, i) => { if (v != null && (labels.length <= 16 || i === labels.length - 1)) g += `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${s.color}"><title>${esc(s.name)} ${esc(labels[i])}: ${n1(v)}</title></circle>`; });
  });
  const legend = series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>` : "";
  return `<svg class="chart" dir="ltr" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${g}</svg>${legend}`;
}

function barChart({ items, max, fmt = n1, label, ref }) {
  const W = 640, H = 220, L = 44, R = 10, T = 22, B = 32;
  if (!items.length) return '<div class="empty">لسه مفيش بيانات.</div>';
  const lstep = items.length > 8 ? Math.ceil(items.length / 6) : 1;   // thin out x labels when crowded
  const showVals = items.length <= 8;                                  // value labels only when there is room
  const hi = max != null ? max : niceMax(Math.max(...items.map((i) => i.value || 0)));
  const bw = (W - L - R) / items.length;
  const y = (v) => T + (1 - v / hi) * (H - T - B);
  let g = "";
  for (let k = 0; k <= 4; k++) { const v = (hi * k) / 4; g += `<line class="grid-line" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 5}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`; }
  items.forEach((it, i) => {
    const x0 = L + i * bw + bw * 0.18, w = bw * 0.64, v = it.value || 0;
    g += `<rect x="${x0}" y="${y(v)}" width="${w}" height="${Math.max(0, y(0) - y(v))}" rx="4" fill="${it.color || "var(--accent)"}"><title>${esc(it.label)}: ${fmt(v)}</title></rect>`;
    if (showVals) g += `<text x="${x0 + w / 2}" y="${y(v) - 5}" text-anchor="middle" style="fill:var(--text)">${fmt(v)}</text>`;
    if (i % lstep === 0) g += `<text x="${x0 + w / 2}" y="${H - 12}" text-anchor="middle">${esc(it.label)}</text>`;
  });
  if (ref != null) g += `<line class="ref-line" x1="${L}" x2="${W - R}" y1="${y(ref.value)}" y2="${y(ref.value)}"/><text x="${L + 6}" y="${y(ref.value) - 6}" style="fill:var(--warn);font-weight:600">${esc(ref.label)}</text>`;
  return `<svg class="chart" dir="ltr" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${g}</svg>`;
}

function progressBar(value, cls = "") { return `<div class="bar ${cls}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(value * 100)}"><i style="width:${Math.max(0, Math.min(1, value)) * 100}%"></i></div>`; }
function dots(last7) { return `<span class="dots" aria-label="آخر 7 أيام">${last7.map((v) => `<i class="${v === 1 ? "y" : v === 0 ? "n" : ""}"></i>`).join("")}</span>`; }
function statusPill(s) { const m = { achieved: ["good", "اتحقق"], on_track: ["good", "ماشي صح"], at_risk: ["warn", "في خطر"], missed: ["bad", "فات الميعاد"] }[s] || ["", s]; return `<span class="pill ${m[0]}">${m[1]}</span>`; }
function classPill(c) { const m = { High: "good", Moderate: "warn", Low: "bad" }[c] || ""; return `<span class="pill ${m}">${esc(CLASS_AR[c] || c)}</span>`; }
function head(title, sub, extra = "") { return `<div class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div>${extra}</div>`; }


/* ----------------------------------------------------------------- illustrations + small helpers */
const art = (name, cls = "") => `<svg class="art ${cls}" aria-hidden="true"><use href="#a-${name}"/></svg>`;
const two = (n) => String(n).padStart(2, "0");
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const HABIT_ART = { sleep: "bed", early: "moon", exercise: "dumbbell", steps: "steps", caffeine: "cup" };

function modal(html) {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.className = "ls-dialog";
    dlg.innerHTML = `<div class="dialog">${html}</div>`;
    document.body.append(dlg);
    dlg.addEventListener("close", () => { dlg.remove(); resolve(dlg.returnValue); });
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    dlg.showModal();
    modal.current = dlg;
  });
}
function closeModal() { if (modal.current && modal.current.open) modal.current.close(); }

/* ----------------------------------------------------------------- local trackers (kept on this device, like the original) */
const trackerStore = {
  getSleepStart() { const raw = store("mg_sleep_start"); if (!raw) return null; const d = new Date(raw); return Number.isNaN(d.getTime()) ? null : d; },
  startSleep() { const now = new Date(); store("mg_sleep_start", now.toISOString()); return now; },
  wakeUp() {
    const start = this.getSleepStart() || new Date(Date.now() - 7 * 3600 * 1000);
    const hours = Math.max(0.5, Math.min(12, Math.round(Math.max(0.5, Math.min(16, (Date.now() - start) / 3600000)) * 2) / 2));
    const bedtime = `${two(start.getHours())}:${two(start.getMinutes())}`;
    try { localStorage.removeItem("mg_sleep_start"); } catch (e) { /* ignore */ }
    store("mg_last_sleep", JSON.stringify({ date: todayIso(), bedtime, hours }));
    return { bedtime, hours };
  },
  getTodaySleep() { try { const o = JSON.parse(store("mg_last_sleep") || "null"); if (o && o.date === todayIso()) return o; } catch (e) { /* ignore */ } return null; },
  getTimer() { try { const o = JSON.parse(store("mg_focus_timer") || "null"); if (o && o.start) return o; } catch (e) { /* ignore */ } return null; },
  startTimer(goalMin, mode) { const o = { start: new Date().toISOString(), goalMin, mode }; store("mg_focus_timer", JSON.stringify(o)); return o; },
  cancelTimer() { try { localStorage.removeItem("mg_focus_timer"); } catch (e) { /* ignore */ } },
  stopAndCalcMinutes() {
    const t = this.getTimer(); this.cancelTimer();
    if (!t) return 0;
    const sec = Math.max(0, Math.floor((Date.now() - new Date(t.start).getTime()) / 1000));
    return sec >= 20 ? Math.ceil(sec / 60) : 0;
  },
};

/* ----------------------------------------------------------------- the animated garden (grows with habit completion) */
function drawMindGarden(canvas, { rate, daysLogged }) {
  if (!canvas) return;
  if (state.gardenRaf) cancelAnimationFrame(state.gardenRaf);
  const stage = daysLogged === 0 ? 0 : rate >= 0.8 ? 4 : rate >= 0.55 ? 3 : rate >= 0.3 ? 2 : 1;
  const startTs = performance.now();
  const still = reduceMotion();

  function frame(now) {
    if (!document.body.contains(canvas)) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(280, canvas.getBoundingClientRect().width || 560), h = 190;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const dark = GlowUp.isDark();
    const phase = still ? 0.5 : ((now - startTs) / 4000) % 2;
    const t = phase <= 1 ? phase : 2 - phase;
    const sway = Math.sin(t * Math.PI) * 3.5;

    const sky = ctx.createLinearGradient(0, 0, 0, h);
    sky.addColorStop(0, dark ? "#16213d" : "#dfe9fb"); sky.addColorStop(1, dark ? "#1d2c4a" : "#f1f5ff");
    ctx.fillStyle = sky; ctx.fillRect(0, 0, w, h);
    const sx = w * 0.16, sy = h * 0.26;
    ctx.beginPath(); ctx.arc(sx, sy, 28 + sway * 0.6, 0, Math.PI * 2); ctx.fillStyle = dark ? "rgba(216,229,255,.14)" : "rgba(255,200,110,.38)"; ctx.fill();
    ctx.beginPath(); ctx.arc(sx, sy, 17, 0, Math.PI * 2); ctx.fillStyle = dark ? "#e3ebff" : "#ffb648"; ctx.fill();
    if (dark) { ctx.fillStyle = "rgba(216,229,255,.6)"; [[.32, .14], [.48, .24], [.6, .1], [.78, .2], [.9, .12]].forEach(([px, py]) => { ctx.beginPath(); ctx.arc(w * px, h * py, 1.5, 0, Math.PI * 2); ctx.fill(); }); }
    const cloud = (cx, cy, sc) => { ctx.fillStyle = dark ? "rgba(160,180,220,.16)" : "rgba(255,255,255,.85)"; [[0, 0, 12], [14, -4, 15], [28, 1, 11]].forEach(([dx, dy, r]) => { ctx.beginPath(); ctx.arc(cx + dx * sc, cy + dy * sc, r * sc, 0, Math.PI * 2); ctx.fill(); }); };
    cloud(w * 0.7 + sway * 1.6, h * 0.22, 1); cloud(w * 0.4 - sway * 1.2, h * 0.16, 0.8);
    ctx.beginPath(); ctx.moveTo(0, h * 0.74); ctx.quadraticCurveTo(w * 0.3, h * 0.56, w * 0.68, h * 0.68); ctx.quadraticCurveTo(w * 0.88, h * 0.74, w, h * 0.65); ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath();
    ctx.fillStyle = dark ? "#26404a" : "#b9d7c4"; ctx.fill();
    ctx.beginPath(); ctx.moveTo(0, h * 0.78); ctx.quadraticCurveTo(w * 0.42, h * 0.66, w, h * 0.77); ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath();
    ctx.fillStyle = dark ? "#1d3439" : "#86bd98"; ctx.fill();
    ctx.beginPath(); ctx.ellipse(w * 0.5, h * 0.86, 75, 13, 0, 0, Math.PI * 2); ctx.fillStyle = "rgba(107,83,68,.55)"; ctx.fill();

    const sprout = (bx, by, ht, sw) => { const tx = bx + sw, ty = by - ht; ctx.beginPath(); ctx.moveTo(bx, by); ctx.quadraticCurveTo(bx, by - ht * 0.5, tx, ty); ctx.strokeStyle = dark ? "#79bc8d" : "#2b6b4a"; ctx.lineWidth = 3; ctx.lineCap = "round"; ctx.stroke();
      ctx.fillStyle = "#4f9a6b"; ctx.save(); ctx.translate(tx, ty); ctx.rotate(-0.55); ctx.beginPath(); ctx.ellipse(-7, 0, 7.5, 4, 0, 0, Math.PI * 2); ctx.fill(); ctx.rotate(1.1); ctx.beginPath(); ctx.ellipse(7, 0, 7.5, 4, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore(); };
    const bush = (bx, by, r) => { ctx.fillStyle = "#3e7b56"; ctx.beginPath(); ctx.arc(bx - r * 0.55, by - r * 0.35, r * 0.6, 0, Math.PI * 2); ctx.fill(); ctx.beginPath(); ctx.arc(bx + r * 0.55, by - r * 0.35, r * 0.6, 0, Math.PI * 2); ctx.fill(); ctx.fillStyle = "#4f9a6b"; ctx.beginPath(); ctx.arc(bx, by - r * 0.65, r * 0.72, 0, Math.PI * 2); ctx.fill(); };
    const flower = (bx, by, ht, petal, sw) => { const tx = bx + sw, ty = by - ht; ctx.beginPath(); ctx.moveTo(bx, by); ctx.lineTo(tx, ty); ctx.strokeStyle = "#2e6b47"; ctx.lineWidth = 2.6; ctx.stroke(); ctx.fillStyle = petal;
      for (let i = 0; i < 6; i++) { const a = (i * Math.PI) / 3; ctx.beginPath(); ctx.arc(tx + Math.cos(a) * 6.5, ty + Math.sin(a) * 6.5, 4.6, 0, Math.PI * 2); ctx.fill(); } ctx.fillStyle = "#6b4c2a"; ctx.beginPath(); ctx.arc(tx, ty, 4.3, 0, Math.PI * 2); ctx.fill(); };
    const tree = (bx, by, sw) => { ctx.beginPath(); ctx.moveTo(bx - 9, by); ctx.lineTo(bx - 4 + sw * 0.3, by - 66); ctx.lineTo(bx + 4 + sw * 0.3, by - 66); ctx.lineTo(bx + 9, by); ctx.closePath(); ctx.fillStyle = "#7b563e"; ctx.fill();
      const cx = bx + sw * 0.5, cy = by - 82; [["#2c5e45", -26, 12, 26], ["#2c5e45", 26, 12, 26], ["#3e7c59", 0, -12, 31], ["#4f9a6b", -13, 2, 24], ["#5bae78", 15, 0, 23]].forEach(([c, dx, dy, r]) => { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(cx + dx, cy + dy, r, 0, Math.PI * 2); ctx.fill(); });
      ctx.fillStyle = "#fbe2a6"; [[-15, -9, 3.4], [17, -6, 3.2], [4, 9, 3.4], [-5, -22, 2.8]].forEach(([dx, dy, r]) => { ctx.beginPath(); ctx.arc(cx + dx, cy + dy, r, 0, Math.PI * 2); ctx.fill(); }); };
    const butterfly = (bx, by) => { ctx.fillStyle = "#8b7cf0"; ctx.beginPath(); ctx.ellipse(bx - 4.5, by - 2, 4, 2.8, -0.2, 0, Math.PI * 2); ctx.fill(); ctx.beginPath(); ctx.ellipse(bx + 4.5, by - 2, 4, 2.8, 0.2, 0, Math.PI * 2); ctx.fill(); ctx.fillStyle = "#2b2f55"; ctx.beginPath(); ctx.arc(bx, by, 2, 0, Math.PI * 2); ctx.fill(); };

    if (stage === 0) sprout(w * 0.5, h * 0.85, 22, sway * 0.4);
    else {
      sprout(w * 0.28, h * 0.84, 22, sway * 0.5); sprout(w * 0.72, h * 0.85, 20, -sway * 0.5);
      if (stage === 1) sprout(w * 0.5, h * 0.85, 38, sway * 0.6);
      else if (stage === 2) { bush(w * 0.5, h * 0.83, 30); flower(w * 0.41, h * 0.83, 28, "#f2a65e", sway); flower(w * 0.6, h * 0.84, 26, "#f3ce6b", -sway); }
      else if (stage === 3) { bush(w * 0.22, h * 0.82, 24); bush(w * 0.78, h * 0.83, 26); flower(w * 0.36, h * 0.84, 38, "#f3c64f", sway); flower(w * 0.5, h * 0.83, 46, "#ee7fac", -sway * 0.7); flower(w * 0.64, h * 0.84, 34, "#f3c64f", sway * 0.8); butterfly(w * 0.56 + sway * 1.6, h * 0.42 + sway); }
      else { tree(w * 0.5, h * 0.85, sway * 0.5); flower(w * 0.22, h * 0.84, 32, "#f3c64f", sway); flower(w * 0.34, h * 0.86, 26, "#ee7fac", -sway); flower(w * 0.67, h * 0.86, 26, "#ee7fac", sway); flower(w * 0.78, h * 0.84, 32, "#f3c64f", -sway); butterfly(w * 0.32 + sway * 1.8, h * 0.36 - sway); butterfly(w * 0.68 - sway * 1.5, h * 0.3 + sway); }
    }
    if (!still) state.gardenRaf = requestAnimationFrame(frame);
  }
  state.gardenRaf = requestAnimationFrame(frame);
}

/* ----------------------------------------------------------------- badges */
const BADGE_META = {
  first_seed: { art: "leaf", title: "أول بذرة", desc: "سجّل أول يوم ليك" },
  week_streak: { art: "flame", title: "سلسلة 7 أيام", desc: "كمّل على أي عادة 7 أيام ورا بعض" },
  steps_10k: { art: "steps", title: "نادي الـ 10 آلاف خطوة", desc: "امشي 10,000 خطوة أو أكتر في يوم واحد" },
  sleep_master: { art: "moon", title: "حارس النوم", desc: "نام 7 ساعات أو أكتر في 7 أيام" },
  garden_bloom: { art: "check", title: "أسبوع التزام كامل", desc: "كمّل أسبوع كامل بالتزام 80% أو أكتر" },
  goal_crusher: { art: "target", title: "أول هدف اتحقق", desc: "وصّل هدف شخصي لـ 100%" },
  task_hero: { art: "task", title: "بطل المهام", desc: "خلّص 5 مهام" },
  hydration_hero: { art: "drop", title: "بطل المية", desc: "اشرب 8 كوبايات مية في يوم" },
  consistent_30: { art: "book", title: "30 يوم تسجيل", desc: "سجّل يومك 30 مرة" },
};
const badgeMeta = (id) => BADGE_META[id] || { art: "check", title: "إنجاز", desc: "" };
function badgeTile(b) {
  const m = badgeMeta(b.id);
  return `<div class="badge-mini ${b.unlocked ? "on" : "locked"}" title="${esc(m.desc)}">${art(m.art)}<span>${esc(m.title)}</span>${b.unlocked ? "" : `<small>${fmtNum(b.progress)} / ${fmtNum(b.target)}</small>`}</div>`;
}
function openBadges(ach) {
  modal(`<div class="between"><h2>الشارات والإنجازات</h2><button class="btn ghost small" type="button" data-close>اقفل</button></div>
    <p class="note" style="margin-top:0">فتحت ${ach.unlocked} من ${ach.total}</p>
    <div class="list">${ach.badges.map((b) => { const m = badgeMeta(b.id); const r = b.target ? Math.min(1, b.progress / b.target) : 0;
      return `<div class="badge-row ${b.unlocked ? "on" : ""}">${art(m.art)}<div style="flex:1;min-width:0"><div class="between"><strong>${esc(m.title)}</strong>${b.unlocked ? '<span class="pill good">اتفتحت</span>' : `<span class="note" style="margin:0">${fmtNum(b.progress)} / ${fmtNum(b.target)}</span>`}</div><div class="note" style="margin:2px 0 0">${esc(m.desc)}</div>${b.unlocked ? "" : progressBar(r)}</div></div>`; }).join("")}</div>`);
  modal.current.querySelector("[data-close]").addEventListener("click", closeModal);
}

/* ----------------------------------------------------------------- widgets: one-tap sleep, focus timer */
function sleepWidget(container, onLog) {
  function draw() {
    const start = trackerStore.getSleepStart();
    if (start) {
      const el = Math.max(0, Math.floor((Date.now() - start.getTime()) / 60000));
      container.innerHTML = `<div class="card night">${art("moon", "lg")}<div style="flex:1"><h3>وضع النوم شغال</h3><p class="note" style="margin:2px 0 0">من ${two(start.getHours())}:${two(start.getMinutes())} · بقالك ${two(Math.floor(el / 60))}:${two(el % 60)}</p></div><button class="btn" type="button" data-wake>صحيت</button></div>`;
      $("[data-wake]", container).addEventListener("click", () => {
        const res = trackerStore.wakeUp(); draw();
        modal(`<h2>صباح الخير</h2><p>نمت الساعة <strong>${res.bedtime}</strong> ونمت <strong>${n1(res.hours)} ساعة</strong>. هنحطهم لك في تسجيل اليوم.</p>
          <div class="actions"><button class="btn" type="button" data-log>سجّل يومك دلوقتي</button><button class="btn ghost" type="button" data-later>بعدين</button></div>`);
        $("[data-later]", modal.current).addEventListener("click", closeModal);
        $("[data-log]", modal.current).addEventListener("click", () => { closeModal(); state.prefillCheckin = { bedtime: res.bedtime, sleep_hours: res.hours }; onLog(); });
      });
    } else {
      const today = trackerStore.getTodaySleep();
      container.innerHTML = `<div class="card widget">${art("bed", "lg")}<div style="flex:1"><h3>تتبّع النوم بضغطة</h3><p class="note" style="margin:2px 0 0">${today ? `النهارده: نمت ${today.bedtime} · ${n1(today.hours)} ساعة` : "اضغط قبل ما تنام، والصبح اضغط «صحيت» وهنحسب الساعات."}</p></div><button class="btn" type="button" data-sleep>هنام دلوقتي</button></div>`;
      $("[data-sleep]", container).addEventListener("click", () => { trackerStore.startSleep(); toast("تصبح على خير. بدأنا نحسب نومك."); draw(); });
    }
  }
  draw();
  clearInterval(state.sleepInterval);
  state.sleepInterval = setInterval(() => { if (document.body.contains(container) && trackerStore.getSleepStart()) draw(); }, 30000);
}

function focusWidget(container, workoutMinutes, onSynced) {
  let sel = { min: 25, mode: "focus" };
  const presets = [{ min: 15, mode: "focus", label: "15 د تركيز" }, { min: 25, mode: "focus", label: "25 د بومودورو" }, { min: 30, mode: "workout", label: "30 د تمرين" }, { min: 45, mode: "workout", label: "45 د رياضة" }];
  const mmss = (s) => `${two(Math.floor(s / 60))}:${two(s % 60)}`;
  function draw() {
    const active = trackerStore.getTimer();
    if (!active) {
      container.innerHTML = `<div class="card"><div class="between"><div class="inline" style="align-items:center">${art("dumbbell", "md")}<div><h3 style="margin:0">مؤقت التركيز والرياضة</h3><p class="note" style="margin:2px 0 0">اتسجل النهارده: ${workoutMinutes} دقيقة رياضة</p></div></div></div>
        <div class="chips">${presets.map((p) => `<button type="button" class="chip ${sel.min === p.min && sel.mode === p.mode ? "on" : ""}" data-min="${p.min}" data-mode="${p.mode}">${p.label}</button>`).join("")}</div>
        <button class="btn wide" type="button" data-start>ابدأ ${sel.min} دقيقة</button></div>`;
      $$(".chip", container).forEach((b) => b.addEventListener("click", () => { sel = { min: +b.dataset.min, mode: b.dataset.mode }; draw(); }));
      $("[data-start]", container).addEventListener("click", () => { trackerStore.startTimer(sel.min, sel.mode); draw(); });
    } else {
      const el = Math.max(0, Math.floor((Date.now() - new Date(active.start).getTime()) / 1000));
      const goal = (active.goalMin || 25) * 60, rem = Math.max(0, goal - el);
      container.innerHTML = `<div class="card"><div class="between"><div><div class="big timer">${mmss(rem > 0 ? rem : el)}</div><p class="note" style="margin:0">${rem > 0 ? "عدّى " + mmss(el) : "وصلت للهدف. كمّل أو احفظ."}</p></div>
        <div class="inline"><button class="btn ghost small" type="button" data-cancel>إلغاء</button><button class="btn small" type="button" data-stop>خلّص واحفظ</button></div></div>${progressBar(goal ? Math.min(1, el / goal) : 0, "good")}</div>`;
      $("[data-cancel]", container).addEventListener("click", () => { trackerStore.cancelTimer(); draw(); });
      $("[data-stop]", container).addEventListener("click", async () => {
        const mins = trackerStore.stopAndCalcMinutes();
        if (mins > 0) {
          try { const r = await api("/trackers/sync", { method: "POST", body: { add_exercise_minutes: mins } }); workoutMinutes = r.workout_minutes; toast(`اتضاف ${mins} دقيقة لرياضة النهارده.`); if (onSynced) onSynced(); }
          catch (err) { toast(err.message, true); }
        } else toast("وقفنا المؤقت (أقل من 20 ثانية، متسجلش).");
        draw();
      });
    }
  }
  draw();
  clearInterval(state.timerInterval);
  state.timerInterval = setInterval(() => { if (document.body.contains(container) && trackerStore.getTimer()) draw(); }, 1000);
}

/* ----------------------------------------------------------------- screens */
const screens = {};

screens.dashboard = async (v) => {
  const [d, ach] = await Promise.all([api("/dashboard"), api("/achievements")]);
  state.ref = d.ref_date;
  const t = d.today, series = d.series || [];
  const trk = d.trackers || { water_cups: 0, note: "", workout_minutes: 0 };
  let water = trk.water_cups || 0, note = trk.note || "";
  const goal = Math.min(16, trk.water_goal || 8);
  const avg = series.length ? series.reduce((s, r) => s + (r.habit_rate || 0), 0) / series.length : 0;
  const gardenText = d.days_logged === 0 ? "بذرة صغيرة مستنياك تبدأ" : avg >= 0.8 ? "حديقتك مزدهرة" : avg >= 0.55 ? "حديقتك بتفتّح" : avg >= 0.3 ? "حديقتك بتكبر يوم ورا يوم" : "بذرة صغيرة محتاجة اهتمامك";
  const preds = d.latest_predictions || {};
  const hp = preds.habit_adherence && preds.habit_adherence.output, pp = preds.productivity && preds.productivity.output;
  const labels = series.map((s) => fmtDate(s.date));

  v.innerHTML = `
  <section class="ls-hero">
    <div class="ls-hero-copy">
      ${t ? `<p class="kicker">آخر تسجيل · ${fmtDate(t.date)}</p><h1>عملت ${t.habits_done} من ${t.habits_total} عادات</h1>
        <div class="ls-hero-bar">${progressBar(t.habits_done / (t.habits_total || 5))}</div>
        <p>إنتاجية اليوم ده: <strong>${esc(CLASS_AR[t.productivity_class] || t.productivity_class)}</strong> · ${d.days_logged} يوم متسجل</p>`
      : `<p class="kicker">أهلاً ${esc(state.user.name || "")}</p><h1>ازرع أول بذرة</h1><p>سجّل يومك النهارده، وعاداتك والتوقعات والحديقة هيبدأوا يكبروا.</p>`}
      <a class="btn" href="#sleep">${t ? "سجّل يوم جديد" : "ابدأ التسجيل"}</a>
    </div>
    <div class="ls-hero-media" aria-hidden="true">${art("moon", "h1")}${art("book", "h2")}${art("leaf", "h3")}</div>
  </section>

  <div class="grid g4 mt">
    ${[["bed", "النوم", t ? n1(t.sleep_hours) + " ساعة" : "–", "الهدف: 7 ساعات أو أكتر"],
       ["steps", "الخطوات", t ? fmtNum(t.steps) : "–", "الهدف: 7,500"],
       ["dumbbell", "الرياضة", t ? t.exercise_minutes + " دقيقة" : "–", "الهدف: 30 دقيقة أو أكتر"],
       ["heart", "المزاج", t ? n1(t.mood_score) + " / 10" : "–", t ? "الإنتاجية " + (CLASS_AR[t.productivity_class] || "") : "لسه مفيش تسجيل"]]
      .map(([a, l, val, sub]) => `<div class="card stat lift">${art(a, "md")}<div><div class="label">${l}</div><div class="value">${val}</div><div class="sub">${sub}</div></div></div>`).join("")}
  </div>

  <div class="grid g2 mt">
    <div class="stack"><div id="sleepSlot"></div><div id="focusSlot"></div></div>
    <div class="card">
      <div class="between"><div class="inline" style="align-items:center">${art("drop", "md")}<div><h3 style="margin:0">المية النهارده</h3><p class="note" style="margin:2px 0 0" id="waterLabel"></p></div></div>
        <div class="inline"><button class="btn ghost small" type="button" id="waterMinus" aria-label="كوباية أقل">−</button><button class="btn small" type="button" id="waterPlus" aria-label="كوباية زيادة">+</button></div></div>
      <div class="cups" id="cups"></div>
      <hr class="sep">
      <button type="button" class="note-box" id="noteBtn"><span><strong>مذكرة اليوم</strong><span id="notePreview" class="${note ? "" : "muted"}">${note ? esc(note) : "اكتب حاجة حلوة حصلت النهارده أو حاجة ممتن ليها"}</span></span><span class="btn ghost small">${note ? "عدّل" : "اكتب"}</span></button>
    </div>
  </div>

  <div class="grid g2 mt">
    <div class="card garden-card">
      <div class="between"><h2 style="margin:0">حديقتك</h2><span class="pill good">${pct(avg)}</span></div>
      <canvas class="garden" id="garden" role="img" aria-label="${esc(gardenText)}"></canvas>
      <h3 style="margin:10px 0 2px">${esc(gardenText)}</h3>
      <p class="note" style="margin:0">${series.length ? `التزامك بالعادات في آخر ${series.length} يوم: ${pct(avg)}. كل ما تلتزم أكتر الحديقة بتكبر.` : "سجّل أول يوم عشان تزرع أول بذرة."}</p>
    </div>
    <div class="card">
      <div class="between"><h2 style="margin:0">الشارات</h2><button class="btn ghost small" type="button" id="allBadges">${ach.unlocked} / ${ach.total} · كلها</button></div>
      <div class="badges">${ach.badges.map(badgeTile).join("")}</div>
    </div>
  </div>

  <div class="grid g2 mt">
    <div class="card"><h2>المزاج والإنتاجية آخر 14 يوم</h2>${lineChart({ labels, min: 0, max: 10, label: "المزاج والإنتاجية آخر 14 يوم", series: [
      { name: "الإنتاجية", color: "var(--s1)", values: series.map((s) => s.productivity_rating) },
      { name: "المزاج", color: "var(--s2)", values: series.map((s) => s.mood_score) }] })}</div>
    <div class="card"><h2>الالتزام بالعادات كل أسبوع</h2>${barChart({ label: "الالتزام بالعادات كل أسبوع", max: 1, fmt: (x) => Math.round(x * 100) + "%", items: (d.weekly || []).map((w) => ({ label: fmtDate(w.week_start), value: w.habit_rate, color: w.complete ? "var(--s1)" : "var(--s1-soft)" })) })}<p class="note">الأعمدة الفاتحة أسابيع متسجل فيها أقل من 7 أيام.</p></div>
  </div>

  <div class="grid g2 mt">
    <div class="card"><h2>عاداتك</h2><div class="list">${d.habits.map((h) => `<div class="item">${art(HABIT_ART[h.auto_key] || "check", "sm")}<div style="flex:1"><div class="title">${esc(h.name)}</div><div class="meta">سلسلة ${h.current_streak} يوم · أحسن سلسلة ${h.best_streak}</div></div>${dots(h.last7)}</div>`).join("") || '<div class="empty">لسه مفيش عادات.</div>'}</div></div>
    <div class="stack">
      <div class="card"><h2>المهام</h2><p style="margin:0">${d.tasks.pending} فاضلة${d.tasks.overdue ? ` · <span class="pill bad">${d.tasks.overdue} متأخرة</span>` : ""}</p>
        <div class="list" style="margin-top:10px">${d.tasks.next.map((k) => `<div class="item"><span>${esc(k.title)}</span><span class="meta">${k.due_date ? fmtDate(k.due_date) : "من غير ميعاد"}</span></div>`).join("") || '<div class="empty">مفيش حاجة فاضلة.</div>'}</div></div>
      <div class="card"><h2>الأهداف</h2><div class="list">${d.goals.map((g) => `<div><div class="between" style="margin-bottom:6px"><strong>${esc(g.title)}</strong>${statusPill(g.status)}</div>${progressBar(g.progress_pct)}</div>`).join("") || '<div class="empty">لسه مفيش أهداف.</div>'}</div></div>
      <div class="card"><h2>آخر توقعات الذكاء الاصطناعي</h2>
        ${hp ? `<p style="margin:0 0 6px">الالتزام المتوقع الأسبوع الجاي: <strong>${pct(hp.predicted_habit_rate)}</strong> (${esc(TREND_AR[hp.trend] || hp.trend)})</p>` : ""}
        ${pp ? `<p style="margin:0">الإنتاجية المتوقعة: ${classPill(pp.label)}</p>` : ""}
        ${!hp && !pp ? '<p class="note" style="margin:0">افتح «توقعات الذكاء» عشان تطلعها.</p>' : ""}</div>
    </div>
  </div>`;

  drawMindGarden($("#garden"), { rate: avg, daysLogged: d.days_logged });
  sleepWidget($("#sleepSlot"), () => { location.hash = "#sleep"; });
  focusWidget($("#focusSlot"), trk.workout_minutes || 0, () => render());
  $("#allBadges").addEventListener("click", () => openBadges(ach));

  const drawWater = () => {
    $("#waterLabel").textContent = `${water} من ${goal} كوبايات` + (trk.linked ? " · متزامنة مع قسم التغذية" : "");
    $("#cups").innerHTML = Array.from({ length: goal }, (_, i) => `<button type="button" class="cup ${i < water ? "on" : ""}" data-cup="${i + 1}" aria-label="${i + 1} كوباية" aria-pressed="${i < water}"><i></i></button>`).join("");
    $$(".cup", $("#cups")).forEach((b) => b.addEventListener("click", () => { const i = +b.dataset.cup; saveWater(i === water ? i - 1 : i); }));
  };
  const saveWater = async (next) => {
    water = Math.max(0, Math.min(20, next)); drawWater();
    try { await api("/trackers/sync", { method: "POST", body: { water_cups: water } }); if (water === goal) toast(`برافو، كمّلت ${goal} كوبايات النهارده.`); }
    catch (err) { toast(err.message, true); }
  };
  drawWater();
  $("#waterMinus").addEventListener("click", () => saveWater(water - 1));
  $("#waterPlus").addEventListener("click", () => saveWater(water + 1));
  $("#noteBtn").addEventListener("click", () => {
    modal(`<h2>مذكرة اليوم</h2><form class="stack" id="noteForm"><label>حاجة حلوة أو حاجة ممتن ليها النهارده<textarea name="note" rows="4" maxlength="1000">${esc(note)}</textarea></label>
      <div class="actions"><button class="btn" type="submit">احفظ</button><button class="btn ghost" type="button" data-close>إلغاء</button></div></form>`);
    $("[data-close]", modal.current).addEventListener("click", closeModal);
    $("#noteForm").addEventListener("submit", async (e) => {
      e.preventDefault(); note = new FormData(e.target).get("note").trim();
      try { await api("/trackers/sync", { method: "POST", body: { note } }); $("#notePreview").textContent = note || "اكتب حاجة حلوة حصلت النهارده أو حاجة ممتن ليها"; $("#notePreview").className = note ? "" : "muted"; closeModal(); toast("اتحفظت المذكرة."); }
      catch (err) { toast(err.message, true); }
    });
  });
};

screens.sleep = async (v) => {
  const [logs, dash] = await Promise.all([api("/daily-log?limit=60"), api("/dashboard")]);
  state.ref = dash.ref_date;
  const rows = logs.logs, last = rows.slice(-14), trk = dash.trackers || {};
  const today = trackerStore.getTodaySleep(), pre = state.prefillCheckin; state.prefillCheckin = null;
  const val = (k, dflt) => (pre && pre[k] != null ? pre[k] : dflt);
  const defDate = val("log_date", nextLogDate(dash.ref_date, dash.days_logged));
  v.innerHTML = head("النوم واليوم", "تسجيل واحد في اليوم بيحسب عاداتك وإحصائياتك وتوقعات الذكاء الاصطناعي.") + `
  <div id="sleepSlot" class="mb"></div>
  <div class="card"><h2>${pre && pre.log_date ? "تعديل تسجيل " + fmtDate(pre.log_date) : "تسجيل اليوم"}</h2>
    <form id="logForm" class="stack">
      <div class="formgrid">
        <label>التاريخ<input type="date" name="log_date" value="${esc(defDate)}" required></label>
        <label>نمت الساعة كام<input type="time" name="bedtime" value="${esc(val("bedtime", today ? today.bedtime : "23:30"))}" required></label>
        <label>ساعات النوم<input type="number" name="sleep_hours" step="0.1" min="0" max="24" value="${val("sleep_hours", today ? today.hours : 7)}" required></label>
        <label>وقت الشاشات (ساعة)<input type="number" name="screen_time_hours" step="0.1" min="0" max="24" value="${val("screen_time_hours", 6)}" required></label>
        <label>الخطوات<input type="number" name="steps" min="0" max="100000" value="${val("steps", 6000)}" required></label>
        <label>رياضة (دقيقة)<input type="number" name="exercise_minutes" min="0" max="600" value="${val("exercise_minutes", trk.workout_minutes > 0 ? trk.workout_minutes : 20)}" required></label>
        <label>كافيين (ملجم)<input type="number" name="caffeine_mg" min="0" max="2000" value="${val("caffeine_mg", 150)}" required><small>كوباية قهوة حوالي 95 ملجم</small></label>
        <label>المزاج (1-10)<input type="number" name="mood_score" step="0.1" min="1" max="10" value="${val("mood_score", 6)}" required></label>
        <label>الإنتاجية (1-10)<input type="number" name="productivity_rating" min="1" max="10" value="${val("productivity_rating", 6)}" required></label>
        <label>كوبايات المية<input type="number" name="water_cups" min="0" max="30" value="${val("water_cups", trk.water_cups || 0)}"></label>
      </div>
      <label>مذكرة اليوم (اختياري)<textarea name="note" rows="2" maxlength="1000" placeholder="حاجة حلوة حصلت النهارده">${esc(val("note", trk.note || ""))}</textarea></label>
      <div class="actions"><button class="btn" type="submit">احفظ اليوم</button></div>
    </form>
    <p class="note" id="prefillNote">لو سجلت نفس التاريخ تاني، بيتحدث.</p>
  </div>
  <div class="grid g2 mt">
    <div class="card"><h2>ساعات النوم آخر 14 يوم</h2>${barChart({ label: "ساعات النوم آخر 14 يوم", max: 12, ref: { value: 7, label: "هدف 7 ساعات" }, items: last.map((r) => ({ label: fmtDate(r.log_date), value: r.sleep_hours, color: r.sleep_hours >= 7 ? "var(--s1)" : "var(--s1-soft)" })) })}</div>
    <div class="card"><h2>ميعاد النوم آخر 14 يوم</h2>${lineChart({ label: "ميعاد النوم آخر 14 يوم", labels: last.map((r) => fmtDate(r.log_date)), min: 0, max: 12, ref: { value: 6, label: "12 بالليل" }, series: [{ name: "ساعات بعد 6 المغرب", color: "var(--s1)", values: last.map((r) => r.bedtime_num) }] })}<p class="note">عدد الساعات بعد 6 المغرب، يعني 6 = 12 بالليل. الأقل = نوم أبدر.</p></div>
  </div>
  <div class="card mt"><h2>آخر التسجيلات</h2>${rows.length ? `<div class="scroll"><table><thead><tr><th>التاريخ</th><th>النوم الساعة</th><th>النوم</th><th>الخطوات</th><th>الرياضة</th><th>المية</th><th>المزاج</th><th>الإنتاجية</th><th>العادات</th><th></th></tr></thead><tbody>${rows.slice().reverse().map((r) => `<tr><td>${esc(r.log_date)}</td><td>${esc(r.bedtime)}</td><td>${n1(r.sleep_hours)} س</td><td>${fmtNum(r.steps)}</td><td>${r.exercise_minutes} د</td><td>${r.water_cups || 0} كوب</td><td>${n1(r.mood_score)}</td><td>${r.productivity_rating} ${classPill(r.productivity_class)}</td><td>${r.habits_done}/5</td><td class="row-acts"><button class="btn ghost small" data-edit="${esc(r.log_date)}">عدّل</button><button class="btn ghost small danger" data-del="${esc(r.log_date)}">امسح</button></td></tr>`).join("")}</tbody></table></div>` : '<div class="empty">لسه مفيش تسجيلات.</div>'}</div>`;
  sleepWidget($("#sleepSlot"), () => render());
  prefillFromFitness($("#logForm"), !pre);
  $("#logForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { const r = await api("/daily-log", { method: "POST", body: formData(e.target) }); toast("اتحفظ. عملت " + r.habits_done + " من 5 عادات، والإنتاجية " + (CLASS_AR[r.productivity_class] || r.productivity_class) + "."); render(); }
    catch (err) { toast(err.message, true); }
  });
  $$("[data-edit]", v).forEach((b) => b.addEventListener("click", () => { const r = rows.find((x) => x.log_date === b.dataset.edit); if (r) { state.prefillCheckin = r; render(); window.scrollTo({ top: 0, behavior: reduceMotion() ? "auto" : "smooth" }); } }));
  $$("[data-del]", v).forEach((b) => b.addEventListener("click", async () => {
    if (!(await GlowUp.ask(`تمسح تسجيل يوم ${b.dataset.del}؟`))) return;
    try { await api("/daily-log/" + encodeURIComponent(b.dataset.del), { method: "DELETE" }); toast("اتمسح."); render(); } catch (err) { toast(err.message, true); }
  }));
};

screens.habits = async (v, selected = null) => {
  const d = await api("/habits" + (selected ? "?date=" + encodeURIComponent(selected) : ""));
  state.ref = d.ref_date;
  v.innerHTML = head("العادات", "5 عادات بتتحسب لوحدها من تسجيلك اليومي، وتقدر تضيف عاداتك وتعلّم عليها بإيدك.") + `
  <div class="card">
    <div class="between">
      <div class="inline" style="align-items:center"><button class="btn ghost small" type="button" id="dPrev" aria-label="اليوم اللي قبله">‹</button><input type="date" id="dPick" value="${esc(d.ref_date)}" style="width:auto"><button class="btn ghost small" type="button" id="dNext" aria-label="اليوم اللي بعده">›</button><button class="btn ghost small" type="button" id="dToday">النهارده</button></div>
      <form id="habitForm" class="inline" style="align-items:center"><input name="name" required maxlength="80" placeholder="عادة جديدة: أقرا 20 دقيقة" aria-label="اسم العادة"><button class="btn" type="submit">ضيف</button></form>
    </div>
  </div>
  <div class="list mt">${d.habits.map((h) => `
    <div class="card">
      <div class="between">
        <div class="inline" style="align-items:center">${art(HABIT_ART[h.auto_key] || "check", "md")}<div><h3 style="margin:0">${esc(h.name)}</h3><div class="note" style="margin:2px 0 0">${h.kind === "auto" ? "بتتحسب لوحدها من تسجيل يومك" : "يدوي: علّم عليها بإيدك"}</div></div></div>
        <div>${dots(h.last7)}</div>
      </div>
      <div class="grid g4" style="margin-top:12px">
        <div class="stat"><div class="label">السلسلة الحالية</div><div class="value">${h.current_streak}</div></div>
        <div class="stat"><div class="label">أحسن سلسلة</div><div class="value">${h.best_streak}</div></div>
        <div class="stat"><div class="label">آخر 30 يوم</div><div class="value">${pct(h.adherence_30d)}</div></div>
        <div class="stat"><div class="label">مرات الإنجاز</div><div class="value">${h.total_completions}</div></div>
      </div>
      ${h.kind === "manual" ? `<div class="between" style="margin-top:12px"><div class="inline"><button class="btn small ${h.done_on_date ? "" : "ghost"}" data-act="tick" data-id="${h.id}" data-v="1">${h.done_on_date ? "اتعملت يوم " + fmtDate(d.ref_date) : "عملتها يوم " + fmtDate(d.ref_date)}</button><button class="btn ghost small" data-act="tick" data-id="${h.id}" data-v="0">فاتتني</button></div>
        <div class="inline"><button class="btn ghost small" data-act="rename" data-id="${h.id}" data-name="${esc(h.name)}">غيّر الاسم</button><button class="btn ghost small danger" data-act="del" data-id="${h.id}">امسح</button></div></div>` : ""}
    </div>`).join("") || '<div class="empty">لسه مفيش عادات.</div>'}</div>`;
  const go = (dt) => screens.habits(v, dt);
  $("#dPrev").addEventListener("click", () => go(addDays(d.ref_date, -1)));
  $("#dNext").addEventListener("click", () => go(addDays(d.ref_date, 1)));
  $("#dToday").addEventListener("click", () => go(todayIso()));
  $("#dPick").addEventListener("change", (e) => e.target.value && go(e.target.value));
  $("#habitForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/habits", { method: "POST", body: { name: new FormData(e.target).get("name") } }); toast("اتضافت العادة."); go(d.ref_date); } catch (err) { toast(err.message, true); }
  });
  $$("[data-act]", v).forEach((b) => b.addEventListener("click", async () => {
    const id = b.dataset.id;
    try {
      if (b.dataset.act === "tick") { await api("/habits/" + id + "/log", { method: "POST", body: { log_date: d.ref_date, completed: b.dataset.v === "1" } }); toast("اتحفظ."); }
      if (b.dataset.act === "rename") {
        modal(`<form class="stack" id="renameForm"><h2>غيّر اسم العادة</h2><label>الاسم<input name="n" value="${esc(b.dataset.name)}" maxlength="80" required></label><div class="actions"><button class="btn" type="submit">احفظ</button><button class="btn ghost" type="button" data-close>إلغاء</button></div></form>`);
        $("[data-close]", modal.current).addEventListener("click", closeModal);
        $("#renameForm").addEventListener("submit", async (e) => {
          e.preventDefault();
          try { await api("/habits/" + id, { method: "PUT", body: { name: e.target.n.value.trim() } }); closeModal(); toast("اتغير الاسم."); go(d.ref_date); }
          catch (err) { toast(err.message, true); }
        });
        return;
      }
      if (b.dataset.act === "del") { if (!(await GlowUp.ask("تمسح العادة دي وكل تسجيلاتها؟"))) return; await api("/habits/" + id, { method: "DELETE" }); toast("اتمسحت العادة."); }
      go(d.ref_date);
    } catch (err) { toast(err.message, true); }
  }));
};

const PATTERN = {
  sleep_prod: ["bed", (p) => `في الأيام اللي بتنام فيها 7.5 ساعة أو أكتر، إنتاجيتك بتزيد ${p.pct_diff}%`, "إنتاجية"],
  steps_prod: ["steps", (p) => `لما بتمشي 7,500 خطوة أو أكتر، إنتاجيتك بتزيد ${p.pct_diff}%`, "إنتاجية"],
  exercise_prod: ["dumbbell", (p) => `الرياضة 30 دقيقة أو أكتر بتزوّد إنتاجيتك ${p.pct_diff}%`, "إنتاجية"],
  screen_mood: ["sun", (p) => `لما الشاشات 4 ساعات أو أقل، مزاجك بيتحسن ${p.pct_diff}%`, "مزاج"],
  screen_sleep: ["moon", (p) => `الشاشات الأقل بتزوّد نومك ${n1(p.diff)} ساعة`, "نوم"],
  caffeine_sleep: ["cup", (p) => `لما الكافيين 200 ملجم أو أقل، نومك بيزيد ${n1(p.diff)} ساعة`, "نوم"],
  caffeine_mood: ["cup", (p) => `الكافيين المعتدل مرتبط بمزاج أحسن ${p.pct_diff}%`, "مزاج"],
};
function patternRow(p) {
  const m = PATTERN[p.key] || ["check", () => "نمط لقيناه في أيامك", ""];
  const unit = m[2] === "نوم" ? " ساعة" : " / 10";
  return `<div class="item pattern">${art(m[0], "md")}<div style="flex:1;min-width:200px"><div class="title">${esc(m[1](p))}</div><div class="meta">متوسط ${m[2]}: ${n1(p.good_avg)}${unit} مقابل ${n1(p.other_avg)}${unit} · ${p.good_days} يوم مقابل ${p.other_days}</div></div><span class="pill good">+${Math.round(p.pct_diff || 0)}%</span></div>`;
}

screens.goals = async (v) => {
  const [d, dash] = await Promise.all([api("/goals"), api("/dashboard")]);
  state.ref = dash.ref_date;
  const start = nextLogDate(dash.ref_date, dash.days_logged);
  v.innerHTML = head("الأهداف", "حدد رقم وميعاد، وGlowUp يحسبلك هل معدلك الحالي هيوصلك.") + `
  <div class="card"><h2>هدف جديد</h2>
    <form id="goalForm" class="stack"><div class="formgrid">
      <label style="grid-column:span 2">الهدف<input name="title" required maxlength="100" placeholder="أقرا 12 كتاب"></label>
      <label>من<input type="number" step="any" name="start_value" value="0"></label>
      <label>لحد<input type="number" step="any" name="target_value" required></label>
      <label>الوحدة<input name="unit" maxlength="20" placeholder="كتاب"></label>
      <label>تاريخ البداية<input type="date" name="start_date" value="${start}"></label>
      <label>الميعاد النهائي<input type="date" name="deadline" value="${addDays(start, 30)}" required></label></div>
      <div class="actions"><button class="btn" type="submit">ابدأ الهدف</button></div></form></div>
  <div class="grid g2 mt">${d.goals.map((g) => `
    <div class="card"><div class="between"><h3 style="margin:0">${esc(g.title)}</h3><div class="inline" style="align-items:center">${statusPill(g.status)}<button class="btn ghost small" data-editgoal="${g.id}">عدّل</button><button class="btn ghost small danger" data-delgoal="${g.id}">امسح</button></div></div>
      <p class="big" style="margin:8px 0 2px">${pct(g.progress_pct)}</p>
      <p class="note" style="margin:0 0 8px">${n1(g.current_value)} من ${n1(g.target_value)} ${esc(g.unit || "")} · الميعاد ${fmtDate(g.deadline)} (فاضل ${g.days_left} يوم)</p>
      ${progressBar(g.progress_pct, g.status === "at_risk" ? "warn" : g.status === "missed" ? "bad" : "good")}
      <div class="callout ${g.status === "at_risk" ? "warn" : g.status === "missed" ? "bad" : ""}" style="margin-top:12px">${esc(g.message)}
        <div class="note">معدلك: ${n1(g.pace_per_day)} ${esc(g.unit || "")}/يوم · المتوقع في الميعاد: ${n1(g.projected_at_deadline)}${g.needed_per_day != null ? " · المطلوب: " + n1(g.needed_per_day) + "/يوم" : ""}</div></div>
      ${g.history.length > 1 ? lineChart({ label: "تقدم " + g.title, labels: g.history.map((h) => fmtDate(h.date)), min: Math.min(0, g.start_value), max: Math.max(g.target_value, g.current_value), ref: { value: g.target_value, label: "الهدف" }, series: [{ name: "التقدم", color: "var(--s1)", values: g.history.map((h) => h.value) }] }) : ""}
      <form class="inline" data-goal="${g.id}" style="margin-top:12px"><label>وصلت لحد كام؟<input type="number" step="any" name="value" value="${g.current_value}" required></label><label>التاريخ<input type="date" name="log_date" value="${todayIso()}"></label><button class="btn small" type="submit">حدّث التقدم</button></form>
    </div>`).join("") || '<div class="empty">لسه مفيش أهداف.</div>'}</div>`;
  $("#goalForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/goals", { method: "POST", body: formData(e.target) }); toast("اتعمل الهدف."); render(); } catch (err) { toast(err.message, true); }
  });
  $$("form[data-goal]", v).forEach((f) => f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/goals/" + f.dataset.goal + "/progress", { method: "POST", body: formData(f) }); toast("اتحدث التقدم."); render(); } catch (err) { toast(err.message, true); }
  }));
  $$("[data-delgoal]", v).forEach((b) => b.addEventListener("click", async () => {
    if (!(await GlowUp.ask("تمسح الهدف ده وكل تقدمه؟"))) return;
    try { await api("/goals/" + b.dataset.delgoal, { method: "DELETE" }); toast("اتمسح الهدف."); render(); } catch (err) { toast(err.message, true); }
  }));
  $$("[data-editgoal]", v).forEach((b) => b.addEventListener("click", () => {
    const g = d.goals.find((x) => String(x.id) === b.dataset.editgoal);
    modal(`<form class="stack" id="goalEdit"><h2>عدّل الهدف</h2><label>الهدف<input name="title" value="${esc(g.title)}" maxlength="100" required></label>
      <div class="formgrid"><label>من<input type="number" step="any" name="start_value" value="${g.start_value}"></label><label>لحد<input type="number" step="any" name="target_value" value="${g.target_value}" required></label><label>الوحدة<input name="unit" value="${esc(g.unit || "")}" maxlength="20"></label><label>الميعاد النهائي<input type="date" name="deadline" value="${esc(g.deadline)}" required></label></div>
      <div class="actions"><button class="btn" type="submit">احفظ</button><button class="btn ghost" type="button" data-close>إلغاء</button></div></form>`);
    $("[data-close]", modal.current).addEventListener("click", closeModal);
    $("#goalEdit").addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await api("/goals/" + g.id, { method: "PUT", body: formData(e.target) }); closeModal(); toast("اتعدل الهدف."); render(); } catch (err) { toast(err.message, true); }
    });
  }));
};

screens.analytics = async (v) => {
  const a = await api("/analytics/productivity");
  const byDay = a.by_day.map((d) => ({ label: d.day, value: d.avg_productivity, color: d.day === a.best_day ? "var(--s1)" : d.day === a.weakest_day ? "var(--s2)" : "var(--s1-soft)" }));
  const byH = a.by_habits_done.map((h) => ({ label: h.habits_done + " عادات", value: h.avg_productivity }));
  const cc = a.class_counts, tot = cc.Low + cc.Moderate + cc.High;
  const sm = a.sleep_mood_series || [], patterns = a.personal_patterns || [];
  v.innerHTML = head("الإنتاجية والأنماط", a.note) + `
  <div class="card"><h2>أنماطك الشخصية</h2>
    ${patterns.length ? `<div class="list">${patterns.map(patternRow).join("")}</div><p class="note">مقارنة بين أيامك اللي فيها العادة وأيامك اللي من غيرها. علاقة إحصائية، مش دليل إن ده السبب.</p>`
      : '<div class="callout">سجّل 6 أيام على الأقل وهنكتشف إزاي النوم والكافيين والخطوات والشاشات بيأثروا عليك إنت بالذات.</div>'}</div>
  <div class="grid g2 mt">
    <div class="card"><h2>متوسط الإنتاجية حسب اليوم</h2>${barChart({ label: "متوسط الإنتاجية حسب اليوم", max: 10, items: byDay })}
      <p class="note">أحسن يوم: <strong>${esc(a.best_day || "–")}</strong> · أضعف يوم: <strong>${esc(a.weakest_day || "–")}</strong>.</p></div>
    <div class="card"><h2>النوم والمزاج آخر 14 يوم</h2>${lineChart({ label: "النوم والمزاج", labels: sm.map((e) => fmtDate(e.date)), min: 0, max: 12, series: [
      { name: "النوم (ساعة)", color: "var(--s1)", values: sm.map((e) => e.sleep_hours) },
      { name: "المزاج (من 10)", color: "var(--s2)", values: sm.map((e) => e.mood_score) }] })}</div>
  </div>
  <div class="grid g2 mt">
    <div class="card"><h2>الإنتاجية حسب عدد العادات</h2>${barChart({ label: "متوسط الإنتاجية حسب عدد العادات في اليوم", max: 10, items: byH })}<p class="note">دي علاقة إحصائية، مش دليل إن العادات هي السبب.</p></div>
    <div class="card"><h2>تصنيف أيامك</h2>${tot ? ["High", "Moderate", "Low"].map((c) => `<div class="pbar" style="margin-bottom:8px"><span>${CLASS_AR[c]}</span>${progressBar(cc[c] / tot, c === "High" ? "good" : c === "Moderate" ? "warn" : "bad")}<span class="num">${cc[c]}</span></div>`).join("") : '<div class="empty">لسه مفيش أيام متسجلة.</div>'}
      <p class="note">منخفضة = تقييم من 1 لـ 4، متوسطة = 5 و6، عالية = من 7 لـ 10.</p></div>
  </div>
  <div class="card mt"><h2>تفاصيل الأيام</h2><div class="scroll"><table><thead><tr><th>اليوم</th><th>متوسط الإنتاجية</th><th>أيام عالية</th><th>متوسط النوم</th></tr></thead><tbody>${a.by_day.map((d) => `<tr><td>${esc(d.day)}</td><td>${n1(d.avg_productivity)}</td><td>${pct(d.high_share)}</td><td>${n1(d.avg_sleep)} ساعة</td></tr>`).join("")}</tbody></table></div></div>`;
};

function probRows(p) { return ["High", "Moderate", "Low"].map((c) => `<div class="pbar" style="margin-bottom:8px"><span>${CLASS_AR[c]}</span>${progressBar(p[c] || 0, c === "High" ? "good" : c === "Moderate" ? "warn" : "bad")}<span class="num">${pct(p[c])}</span></div>`).join(""); }
function suggestionRows(s) { return s && s.length ? `<h3 style="margin:14px 0 8px">إيه اللي هيفرق أكتر</h3><div class="list">${s.map((t) => `<div class="item"><span>${esc(t.change)}</span><span class="pill good">+${Math.round(t.delta * 100)} نقطة لفرصة يوم عالي</span></div>`).join("")}</div>` : '<p class="note">مفيش تغيير صغير واحد بيأثر على التوقع بشكل واضح.</p>'; }
function modelError(err) { return `<div class="callout bad">${esc(err.message)}</div>`; }

screens.predictions = async (v) => {
  let m1 = "", m2 = "", feats = null;
  try { const r = await api("/predict/habit-adherence");
    m1 = r.available ? `<p class="big" style="margin:0">${pct(r.predicted_habit_rate)}</p><p class="note" style="margin:4px 0 12px">الالتزام المتوقع بالعادات لأسبوع ${fmtDate(r.target_week_start)}</p>
      <div class="pbar" style="margin-bottom:8px"><span>الأسبوع اللي فات</span>${progressBar(r.last_week_rate)}<span class="num">${pct(r.last_week_rate)}</span></div>
      <div class="pbar"><span>المتوقع</span>${progressBar(r.predicted_habit_rate, r.trend === "down" ? "warn" : "good")}<span class="num">${pct(r.predicted_habit_rate)}</span></div>
      <p style="margin:12px 0 0">الاتجاه: <span class="pill ${r.trend === "up" ? "good" : r.trend === "down" ? "warn" : ""}">${esc(TREND_AR[r.trend] || r.trend)}</span> <span class="note">· من ${r.weeks_used} أسبوع كامل</span></p>`
      : `<div class="callout">${esc(r.reason)}</div>`;
  } catch (e) { m1 = modelError(e); }
  let m2ok = true;
  try { const r = await api("/predict/productivity", { method: "POST", body: {} });
    feats = r.features_used || null;
    m2 = r.available ? `<p class="note" style="margin:0">من آخر تسجيل ليك</p><p class="verdict ${r.label}" style="margin:2px 0 12px">إنتاجية ${esc(CLASS_AR[r.label] || r.label)}</p>${probRows(r.probabilities)}${suggestionRows(r.suggestions)}` : `<div class="callout">${esc(r.reason)}</div>`;
  } catch (e) { m2 = modelError(e); m2ok = e.code !== "model_unavailable"; }
  const f = feats || { sleep_hours: 7, screen_time_hours: 6, steps: 6000, exercise_minutes: 20, caffeine_mg: 150, bedtime_num: 5.5 };
  const slider = (id, label, min, max, step, value, fmt) => `<label class="sim"><span>${label}: <strong id="v_${id}">${fmt(value)}</strong></span><input type="range" id="s_${id}" min="${min}" max="${max}" step="${step}" value="${value}" data-fmt="${id}"></label>`;
  const bed = (b) => { const mins = Math.round(((18 + Number(b)) % 24) * 60); return `${two(Math.floor(mins / 60) % 24)}:${two(mins % 60)}`; };
  const FMT = { sleep: (x) => n1(x) + " ساعة", steps: (x) => fmtNum(x), ex: (x) => x + " دقيقة", screen: (x) => n1(x) + " ساعة", caf: (x) => x + " ملجم", bed };
  v.innerHTML = head("توقعات الذكاء الاصطناعي", "موديلين متدربين على 30,212 يوم من 500 شخص.") + `
  <div class="grid g2">
    <div class="card"><h2>التزامك بالعادات الأسبوع الجاي</h2><p class="note" style="margin-top:-6px">الموديل 1: Linear Regression</p>${m1}</div>
    <div class="card"><h2>تصنيف إنتاجية اليوم</h2><p class="note" style="margin-top:-6px">الموديل 2: XGBoost</p>${m2}</div>
  </div>
  <div class="card mt">
    <div class="between"><div><h2 style="margin:0">جرّب «لو»</h2><p class="note" style="margin:2px 0 0">حرّك المؤشرات والتوقع بيتغير على طول. التجربة دي مش بتتحفظ.</p></div><span id="simBadge" class="pill">–</span></div>
    <div id="simProbs" style="margin:14px 0"></div>
    <div class="formgrid sims">
      ${slider("sleep", "النوم", 0, 12, 0.5, f.sleep_hours, FMT.sleep)}${slider("steps", "الخطوات", 0, 20000, 500, Math.round(f.steps / 500) * 500, FMT.steps)}
      ${slider("ex", "الرياضة", 0, 120, 5, Math.round(f.exercise_minutes / 5) * 5, FMT.ex)}${slider("screen", "الشاشات", 0, 16, 0.5, f.screen_time_hours, FMT.screen)}
      ${slider("caf", "الكافيين", 0, 600, 10, Math.round(f.caffeine_mg / 10) * 10, FMT.caf)}${slider("bed", "نمت الساعة", 0, 10, 0.5, f.bedtime_num ?? 5.5, FMT.bed)}
    </div>
    <p class="note">الموديل مش بياخد المزاج في الحساب عن قصد، لأنه بيتسجل في نفس يوم الإنتاجية.</p>
  </div>`;
  if (!m2ok) { $("#simProbs").innerHTML = '<div class="callout bad">موديل الإنتاجية مش متاح دلوقتي، فالتجربة مش هتشتغل.</div>'; return; }
  let seq = 0, timer = null;
  const run = async () => {
    $$("input[type=range]", v).forEach((i) => { $("#v_" + i.dataset.fmt).textContent = FMT[i.dataset.fmt](i.value); });
    const my = ++seq;
    try {
      const r = await api("/predict/productivity", { method: "POST", body: { save: false, features: {
        sleep_hours: +$("#s_sleep").value, steps: +$("#s_steps").value, exercise_minutes: +$("#s_ex").value,
        screen_time_hours: +$("#s_screen").value, caffeine_mg: +$("#s_caf").value, bedtime_num: +$("#s_bed").value } } });
      if (my !== seq || !$("#simBadge")) return;
      $("#simBadge").className = "pill " + (r.label === "High" ? "good" : r.label === "Moderate" ? "warn" : "bad");
      $("#simBadge").textContent = "إنتاجية " + (CLASS_AR[r.label] || r.label);
      $("#simProbs").innerHTML = probRows(r.probabilities || {});
    } catch (err) { if (my === seq) $("#simProbs").innerHTML = modelError(err); }
  };
  $$("input[type=range]", v).forEach((i) => i.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 140); }));
  run();
};

screens.report = async (v) => {
  let current = null;
  const load = async (ws) => {
    try {
      const r = await api("/reports/weekly" + (ws ? "?week_start=" + encodeURIComponent(ws) : ""));
      current = r;
      if (!r.available) return `<div class="empty">${esc(r.reason)}</div>`;
      const weeks = r.available_weeks || [];
      $("#weekWrap").innerHTML = weeks.length > 1 ? `<label class="inline-label">الأسبوع<select id="weekSel">${weeks.map((w) => `<option value="${esc(w.week_start)}" ${w.week_start === r.week_start ? "selected" : ""}>${fmtDate(w.week_start)} (${w.days} أيام${w.complete ? "" : "، مش كامل"})</option>`).join("")}</select></label>` : "";
      const sel = $("#weekSel"); if (sel) sel.addEventListener("change", async (e) => { $("#repOut").innerHTML = await load(e.target.value); });
      return reportHtml(r);
    } catch (e) { return `<div class="callout bad">${esc(e.message)}</div>`; }
  };
  v.innerHTML = head("التقرير الأسبوعي", "ملخص أسبوع: العادات والنوم والإنتاجية والمهام والأهداف ونصايح.", `<div class="inline no-print" style="align-items:flex-end"><div id="weekWrap"></div><button class="btn small" id="repCsv" type="button">نزّل CSV</button><button class="btn ghost small" id="repPrint" type="button">اطبع</button></div>`) + '<div id="repOut" class="loading">بنجهز التقرير…</div>';
  $("#repOut").classList.remove("loading");
  $("#repOut").innerHTML = await load();
  $("#repPrint").addEventListener("click", () => window.print());
  $("#repCsv").addEventListener("click", () => {
    if (!current || !current.available) return toast("مفيش تقرير ننزله.", true);
    location.href = "/lifestyle/api/reports/weekly/csv?week_start=" + encodeURIComponent(current.week_start);
  });
};

screens.profile = async (v) => {
  const [me, ach] = await Promise.all([api("/profile"), api("/achievements")]);
  const u = me.user || {};
  v.innerHTML = head("بياناتي والنسخة الاحتياطية", "بيانات قسم العادات، الشارات، وتصدير أو استرجاع بياناتك في ملف.") + `
  <div class="grid g2">
    <div class="card"><h2>بياناتك في القسم ده</h2>
      <form id="profForm" class="stack">
        <label>الاسم<input name="name" required maxlength="60" value="${esc(u.name || "")}"></label>
        <div class="formgrid"><label>السن<input name="age" type="number" min="5" max="120" value="${u.age ?? ""}"></label>
          <label>النوع<select name="gender"><option value="">–</option><option value="Female" ${u.gender === "Female" ? "selected" : ""}>أنثى</option><option value="Male" ${u.gender === "Male" ? "selected" : ""}>ذكر</option></select></label></div>
        <label>الشغل أو الدراسة<input name="occupation" maxlength="60" value="${esc(u.occupation || "")}"></label>
        <label>نشاطك امتى<select name="chronotype">${Object.entries(me.chronotypes || {}).map(([k, l]) => `<option value="${k}" ${u.chronotype === k ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
        <div class="actions"><button class="btn" type="submit">احفظ</button></div>
      </form></div>
    <div class="stack">
      <button type="button" class="card widget clickable" id="badgesCard">${art("target", "lg")}<span style="flex:1;text-align:start"><strong>الشارات والإنجازات</strong><span class="note" style="display:block;margin:2px 0 0">فتحت ${ach.unlocked} من ${ach.total}</span></span><span class="btn small">اعرض</span></button>
      <div class="card"><h2>النسخة الاحتياطية</h2>
        <p class="note" style="margin-top:0">نزّل ملف JSON فيه كل تسجيلاتك وعاداتك ومهامك وأهدافك في القسم ده، أو رجّع ملف نزّلته قبل كده. الاسترجاع بيضيف ويحدّث، مش بيمسح حاجة.</p>
        <div class="inline"><a class="btn" href="/lifestyle/api/backup/export" download>نزّل نسخة</a>
          <label class="btn ghost" style="cursor:pointer;margin:0">رجّع من ملف<input type="file" id="restoreFile" accept=".json,application/json" hidden></label></div>
      </div>
    </div>
  </div>`;
  $("#badgesCard").addEventListener("click", () => openBadges(ach));
  $("#profForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/profile", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); toast("اتحفظت بياناتك."); } catch (err) { toast(err.message, true); }
  });
  $("#restoreFile").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0]; if (!file) return;
    try { const json = JSON.parse(await file.text()); const r = await api("/backup/restore", { method: "POST", body: json }); toast(`رجّعنا النسخة (${r.restored_logs} يوم).`); render(); }
    catch (err) { toast(err instanceof SyntaxError ? "الملف ده مش JSON سليم." : err.message, true); }
    e.target.value = "";
  });
};


screens.tasks = async (v) => {
  const d = await api("/tasks?user_id=" + state.uid);
  state.ref = d.ref_date;
  const pending = d.tasks.filter((t) => t.status === "pending");
  const done = d.tasks.filter((t) => t.status === "done");
  const row = (t) => `<div class="item ${t.status === "done" ? "done" : ""}">
      <div><div class="title">${esc(t.title)}</div><div class="meta">${t.due_date ? "الميعاد " + fmtDate(t.due_date) : "من غير ميعاد"} · أولوية ${esc(PRIORITY_AR[t.priority] || t.priority)}${t.postponed_times ? " · اتأجلت " + t.postponed_times + " مرة" : ""}</div></div>
      <div class="inline">${t.overdue ? '<span class="pill bad">متأخرة</span>' : ""}${t.status === "pending" ? `<button class="btn small" data-act="done" data-id="${t.id}">خلصت</button><button class="btn ghost small" data-act="postpone" data-id="${t.id}" data-due="${esc(t.due_date || todayIso())}">أجّل</button>` : ""}<button class="btn ghost small danger" data-act="del" data-id="${t.id}" aria-label="امسح المهمة">امسح</button></div></div>`;
  v.innerHTML = head("المهام", "المهام المتأجلة والمتأخرة بتظهر في التقرير الأسبوعي.") + `
  <div class="card"><h2>مهمة جديدة</h2>
    <form id="taskForm" class="inline">
      <label style="flex:3 1 220px">المهمة<input name="title" required maxlength="120"></label>
      <label>الميعاد<input type="date" name="due_date"></label>
      <label>الأولوية<select name="priority"><option value="medium">متوسطة</option><option value="high">عالية</option><option value="low">منخفضة</option></select></label>
      <button class="btn" type="submit">ضيف</button></form></div>
  <div class="card" style="margin-top:16px"><h2>فاضلة (${pending.length})</h2><div class="list">${pending.map(row).join("") || '<div class="empty">مفيش حاجة فاضلة.</div>'}</div></div>
  <div class="card" style="margin-top:16px"><h2>خلصت (${done.length})</h2><div class="list">${done.map(row).join("") || '<div class="empty">لسه مفيش مهام خلصت.</div>'}</div></div>`;
  $("#taskForm").addEventListener("submit", async (e) => {
    e.preventDefault(); const body = formData(e.target); body.user_id = state.uid;
    try { await api("/tasks", { method: "POST", body }); toast("اتضافت المهمة."); render(); } catch (err) { toast(err.message, true); }
  });
  $$("[data-act]", v).forEach((b) => b.addEventListener("click", async () => {
    const id = b.dataset.id;
    try {
      if (b.dataset.act === "done") { await api("/tasks/" + id + "/complete", { method: "POST", body: {} }); toast("برافو، خلصت المهمة."); }
      if (b.dataset.act === "del") { if (!(await GlowUp.ask("تمسح المهمة دي؟"))) return; await api("/tasks/" + id, { method: "DELETE" }); toast("اتمسحت."); }
      if (b.dataset.act === "postpone") { const nd = await askDate("أجّل المهمة لإمتى؟", addDays(b.dataset.due, 1)); if (!nd) return; await api("/tasks/" + id + "/postpone", { method: "POST", body: { new_due_date: nd } }); toast("اتأجلت."); }
      render();
    } catch (err) { toast(err.message, true); }
  }));
};


function reportHtml(r) {
  const prev = r.habit_completion_prev_week;
  const diff = prev == null ? "" : (r.habit_completion_rate - prev >= 0 ? "+" : "") + Math.round((r.habit_completion_rate - prev) * 100) + " نقطة عن الأسبوع اللي فات";
  return `<p class="note">من ${fmtDate(r.week_start)} لـ ${fmtDate(r.week_end)} · ${r.days_logged} يوم متسجل${r.complete_week ? "" : " (أسبوع مش كامل)"}</p>
  <div class="grid g4">
    <div class="card stat"><div class="label">الالتزام بالعادات</div><div class="value">${pct(r.habit_completion_rate)}</div><div class="sub">${esc(diff)}</div></div>
    <div class="card stat"><div class="label">متوسط النوم</div><div class="value">${r.avg_sleep_hours} ساعة</div><div class="sub">الهدف 7 ساعات</div></div>
    <div class="card stat"><div class="label">متوسط الإنتاجية</div><div class="value">${r.avg_productivity}</div><div class="sub">${classPill(r.productivity_class)}</div></div>
    <div class="card stat"><div class="label">متوسط المزاج</div><div class="value">${r.avg_mood}</div><div class="sub">${fmtNum(r.avg_steps)} خطوة/يوم</div></div>
  </div>
  <div class="grid g2" style="margin-top:16px">
    <div class="card"><h2>العادات الأسبوع ده</h2>${r.per_habit.map((h) => `<div class="pbar" style="margin-bottom:10px;grid-template-columns:200px 1fr 44px"><span>${esc(h.habit)}</span>${progressBar(h.rate, h.rate >= 0.7 ? "good" : h.rate >= 0.4 ? "warn" : "bad")}<span class="num">${pct(h.rate)}</span></div>`).join("")}</div>
    <div class="card"><h2>أهم الأرقام</h2><div class="list">
      <div class="item"><span>أحسن يوم</span><span>${fmtDate(r.best_day.date)} · ${r.best_day.rating}/10</span></div>
      <div class="item"><span>أضعف يوم</span><span>${fmtDate(r.weakest_day.date)} · ${r.weakest_day.rating}/10</span></div>
      <div class="item"><span>مهام خلصت</span><span>${r.tasks.completed}</span></div>
      <div class="item"><span>مهام فاضلة (ميعادها الأسبوع ده)</span><span>${r.tasks.still_pending_due_this_week}</span></div>
      <div class="item"><span>مهام اتأجلت</span><span>${r.tasks.postponed}</span></div></div></div>
  </div>
  <div class="grid g2" style="margin-top:16px">
    <div class="card"><h2>الأهداف</h2>${r.goals.map((g) => `<div style="margin-bottom:12px"><div class="inline" style="justify-content:space-between;margin-bottom:6px"><strong>${esc(g.title)}</strong>${statusPill(g.status)}</div>${progressBar(g.progress_pct)}</div>`).join("") || '<div class="empty">مفيش أهداف.</div>'}</div>
    <div class="card"><h2>الأسبوع الجاي</h2>${r.next_week_prediction ? `<p class="big" style="margin:0">${pct(r.next_week_prediction.predicted_habit_rate)}</p><p class="note">الالتزام المتوقع بالعادات (الاتجاه ${esc(TREND_AR[r.next_week_prediction.trend] || r.next_week_prediction.trend)})</p>` : '<p class="note">لسه مفيش توقع للأسبوع اللي بعده.</p>'}</div>
  </div>
  <div class="card" style="margin-top:16px"><h2>نصايح</h2><div class="list">${r.suggestions.map((s) => `<div class="callout">${esc(s)}</div>`).join("")}</div></div>`;
}

/* ----------------------------------------------------------------- shell (GlowUp) */
async function render() {
  const route = (location.hash || "#dashboard").slice(1);
  const name = screens[route] ? route : "dashboard";
  document.querySelectorAll(".subnav a[data-hash]").forEach((a) => {
    if (a.dataset.hash === name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  if (state.gardenRaf) { cancelAnimationFrame(state.gardenRaf); state.gardenRaf = null; }
  const view = $("#view");
  view.innerHTML = '<div class="loading"><span class="spinner"></span>بنحمّل…</div>';
  try { await screens[name](view); }
  catch (e) { view.innerHTML = `<div class="callout bad">${esc(e.message)}</div>`; }
}

async function loadHealth() {
  try {
    const h = await api("/health"); state.health = h;
    const m = h.models;
    $("#modelState").innerHTML = `<span><i class="dot ${m.habit_adherence.ready ? "ok" : "no"}"></i>موديل العادات ${m.habit_adherence.ready ? "جاهز" : "مش متاح"}</span><span><i class="dot ${m.productivity.ready ? "ok" : "no"}"></i>موديل الإنتاجية ${m.productivity.ready ? "جاهز" : "مش متاح"}</span>`;
  } catch (e) { $("#modelState").textContent = ""; }
}

// GlowUp: prefill steps / exercise minutes from Nutrition & Fitness when the user logs there too
// GlowUp link: when the user also has Nutrition & Fitness, steps / water / workout are entered there once.
// Steps and water become read-only here (with a link to where they are edited); workout minutes are filled in.
async function prefillFromFitness(form, fillValues = true) {
  const dateInput = form.querySelector("[name=log_date]");
  const fields = { steps: form.querySelector("[name=steps]"), water_cups: form.querySelector("[name=water_cups]"), exercise_minutes: form.querySelector("[name=exercise_minutes]") };
  const fill = async () => {
    try {
      const p = await api("/prefill?date=" + encodeURIComponent(dateInput.value));
      ["steps", "water_cups"].forEach((k) => { fields[k].readOnly = false; fields[k].closest("label").classList.remove("linked"); });
      if (!p.linked) {
        if (p.phone_steps != null && (fillValues || !fields.steps.value)) {
          fields.steps.value = p.phone_steps;
          $("#prefillNote").textContent = "الخطوات جاية من حساس الموبايل، وتقدر تعدلها. لو سجلت نفس التاريخ تاني بيتحدث.";
        }
        return;
      }
      const from = [];
      if (p.steps != null) { fields.steps.value = p.steps; fields.steps.readOnly = true; fields.steps.closest("label").classList.add("linked"); from.push("الخطوات"); }
      fields.water_cups.value = p.water_cups || 0; fields.water_cups.readOnly = true; fields.water_cups.closest("label").classList.add("linked"); from.push("المية");
      if (p.exercise_minutes != null && (fillValues || Number(fields.exercise_minutes.value) < p.exercise_minutes)) { fields.exercise_minutes.value = p.exercise_minutes; from.push("دقايق التمرين"); }
      $("#prefillNote").innerHTML = `${esc(from.join(" و"))} جايين من <a href="/nutrition/">قسم التغذية واللياقة</a> عشان متسجلهمش مرتين. لو عايز تعدلهم، عدّلهم من هناك.`;
    } catch (e) { /* optional */ }
  };
  dateInput.addEventListener("change", fill);
  fill();
}

window.addEventListener("hashchange", render);
(async function init() {
  await loadHealth();
  render();
})();
