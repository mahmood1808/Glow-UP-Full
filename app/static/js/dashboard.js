/* Dashboard: weight trend, "progress over time" chart (range + metric tabs), habit / task check-off. */
(() => {
  const css = el => getComputedStyle(el || document.body);
  const v = (st, name) => st.getPropertyValue(name).trim();
  const fmt = n => Number(n).toLocaleString("en-US", { maximumFractionDigits: 1 });

  const baseOptions = (st, unit, opts = {}) => ({
    responsive: true, maintainAspectRatio: false, animation: { duration: 450 }, locale: "en-US",
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: { display: false },
      tooltip: { rtl: true, displayColors: false, callbacks: { label: c => c.parsed.y == null ? "" : ` ${c.dataset.label}: ${fmt(c.parsed.y)} ${unit || ""}` } }
    },
    scales: {
      x: { reverse: true, grid: { display: false }, border: { display: false }, ticks: { maxTicksLimit: opts.xTicks || 7, color: v(st, "--muted"), font: { size: 11 } } },
      y: { position: "right", beginAtZero: !!opts.zero, grid: { color: v(st, "--line") }, border: { display: false },
           ticks: { maxTicksLimit: 4, color: v(st, "--muted"), font: { size: 11 }, callback: x => fmt(x) } }
    }
  });

  // small weight trend
  const trends = () => document.querySelectorAll("canvas[data-trend]").forEach(canvas => {
    const spec = JSON.parse(canvas.dataset.trend), st = css(canvas.closest(".card"));
    const tint = v(st, "--tint");
    const datasets = [{ label: "الوزن", data: spec.values, borderColor: tint, borderWidth: 2, tension: .35, fill: true,
      backgroundColor: ctx => { const { chartArea: a, ctx: c } = ctx.chart; if (!a) return "transparent";
        const g = c.createLinearGradient(0, a.top, 0, a.bottom); g.addColorStop(0, tint + "40"); g.addColorStop(1, "transparent"); return g; },
      pointRadius: ctx => ctx.dataIndex === spec.values.length - 1 ? 5 : 0, pointBackgroundColor: tint, pointBorderColor: v(st, "--surface"), pointBorderWidth: 2, pointHoverRadius: 5 }];
    if (spec.goal) datasets.push({ label: "الهدف", data: spec.labels.map(() => spec.goal), borderColor: v(st, "--muted"), borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0, pointHoverRadius: 0 });
    Chart.getChart(canvas)?.destroy();
    GlowUp.chart(canvas, { type: "line", data: { labels: spec.labels, datasets }, options: baseOptions(st, spec.unit, { xTicks: 5 }) });
  });

  // progress over time
  const canvas = document.getElementById("progressChart");
  const card = canvas && canvas.closest(".card");
  const state = { metric: canvas && canvas.dataset.metric, range: "week", tint: null };

  const tintOf = () => {
    const tab = card.querySelector(`[data-metric="${state.metric}"]`);
    return css(tab || card);
  };

  async function draw() {
    if (!canvas) return;
    const empty = card.querySelector(".chart-empty");
    let data;
    try { data = await GlowUp.api(`/api/v1/series?metric=${encodeURIComponent(state.metric)}&range=${state.range}`); }
    catch (e) { empty.textContent = e.message || "مقدرناش نحمّل البيانات"; empty.hidden = false; return; }
    const st = tintOf(), tint = v(st, "--tint");
    const has = data.values.some(x => x != null);
    empty.textContent = "مفيش تسجيلات في الفترة دي لسه."; empty.hidden = has;
    const datasets = [data.kind === "line"
      ? { label: data.label, data: data.values, borderColor: tint, borderWidth: 2, tension: .3, spanGaps: true, pointRadius: 3, pointBackgroundColor: tint, pointHoverRadius: 6 }
      : { label: data.label, data: data.values, backgroundColor: tint, borderRadius: 4, borderSkipped: "start", maxBarThickness: 22, borderColor: v(st, "--surface"), borderWidth: { left: 2, right: 2 } }];
    if (data.target) datasets.push({ type: "line", label: "الهدف", data: data.labels.map(() => data.target), borderColor: v(st, "--muted"), borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0, pointHoverRadius: 0 });
    Chart.getChart(canvas)?.destroy();
    GlowUp.chart(canvas, { type: data.kind === "line" ? "line" : "bar", data: { labels: data.labels, datasets },
      options: baseOptions(st, data.unit, { zero: data.kind !== "line", xTicks: state.range === "month" ? 8 : 7 }) });
  }

  if (card) {
    card.querySelectorAll("input[name=range]").forEach(r => r.addEventListener("change", () => { state.range = r.value; draw(); }));
    card.querySelectorAll("[data-metric]").forEach(b => b.tagName === "BUTTON" && b.addEventListener("click", () => {
      card.querySelectorAll("button[data-metric]").forEach(x => x.setAttribute("aria-selected", x === b ? "true" : "false"));
      state.metric = b.dataset.metric; draw();
    }));
  }

  const pop = el => { if (matchMedia("(prefers-reduced-motion: reduce)").matches) return; el.classList.remove("pop"); void el.offsetWidth; el.classList.add("pop"); };

  // manual habits (lifestyle): one tap = done / not done for today
  document.querySelectorAll("button.tile[data-habit]").forEach(tile => tile.addEventListener("click", async () => {
    const done = tile.getAttribute("aria-pressed") !== "true";
    tile.disabled = true;
    try {
      await GlowUp.api(`/lifestyle/api/habits/${tile.dataset.habit}/log`, { method: "POST", body: { completed: done, log_date: tile.dataset.date } });
      tile.setAttribute("aria-pressed", String(done));
      tile.classList.toggle("done", done); tile.classList.toggle("open", !done); tile.classList.remove("missed");
      tile.querySelector(".ts").textContent = done ? "اتعملت" : "دوس لو عملتها";
      if (done) { pop(tile); GlowUp.toast("برافو، اتعلّمت"); }
    } catch (e) { GlowUp.toast(e.message || "مقدرناش نحفظ", "error"); }
    tile.disabled = false;
  }));

  // water: each tap adds a cup to today's trackers (long-press / right-click removes one)
  document.querySelectorAll("button.tile[data-water]").forEach(tile => {
    const goal = Number(tile.dataset.goal) || 8;
    const save = async next => {
      next = Math.max(0, Math.min(20, next));
      const prev = Number(tile.dataset.water);
      tile.dataset.water = next;
      const paint = n => {
        tile.querySelector(".ts").textContent = `${n} من ${goal} كوبايات`;
        tile.querySelector(".fill").style.setProperty("--p", Math.min(100, n / goal * 100) + "%");
        tile.classList.toggle("done", n >= goal); tile.classList.toggle("open", n < goal);
      };
      paint(next); if (next > prev) pop(tile);
      try {
        await GlowUp.api("/lifestyle/api/trackers/sync", { method: "POST", body: { water_cups: next } });
        if (next === goal && prev < goal) GlowUp.toast("كمّلت 8 كوبايات النهارده");
      } catch (e) { tile.dataset.water = prev; paint(prev); GlowUp.toast(e.message || "مقدرناش نحفظ", "error"); }
    };
    tile.addEventListener("click", () => save(Number(tile.dataset.water) + 1));
    tile.addEventListener("contextmenu", e => { e.preventDefault(); save(Number(tile.dataset.water) - 1); });
  });

  // complete a task from today's plan
  document.querySelectorAll("button.cbox[data-task]").forEach(box => box.addEventListener("click", async () => {
    box.disabled = true;
    try {
      await GlowUp.api(`/lifestyle/api/tasks/${box.dataset.task}/complete`, { method: "POST" });
      const li = box.closest("li"); li.classList.add("done");
      const span = document.createElement("span"); span.className = "cbox";
      span.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-tick"/></svg>';
      box.replaceWith(span);
      GlowUp.toast("تمام، المهمة خلصت");
    } catch (e) { GlowUp.toast(e.message || "مقدرناش نحفظ", "error"); box.disabled = false; }
  }));

  // hero: rotate through the enabled sections' photos, pause on hover / focus / hidden tab, pointer parallax
  const hero = document.querySelector("[data-hero]");
  if (hero) {
    const slides = [...hero.querySelectorAll(".slide")], dots = [...hero.querySelectorAll("[data-go]")];
    const sub = hero.querySelector(".hero-sub");
    let idx = 0, timer = null;
    const show = n => {
      if (!slides.length) return;
      idx = (n + slides.length) % slides.length;
      slides.forEach((s, i) => { const on = i === idx; s.classList.toggle("on", on); s.tabIndex = on ? 0 : -1; s.setAttribute("aria-hidden", String(!on)); });
      dots.forEach((d, i) => d.setAttribute("aria-selected", String(i === idx)));
      hero.className = hero.className.replace(/\bt-\S+/g, "").trim() + " t-" + slides[idx].dataset.tint;
      if (sub) { sub.classList.add("swap"); setTimeout(() => { sub.textContent = slides[idx].dataset.caption; sub.classList.remove("swap"); }, 300); }
    };
    const play = () => { stop(); if (slides.length > 1 && !GlowUp.still()) timer = setInterval(() => show(idx + 1), 6500); };
    const stop = () => clearInterval(timer);
    dots.forEach(d => d.addEventListener("click", () => { show(Number(d.dataset.go)); play(); }));
    hero.addEventListener("mouseenter", stop); hero.addEventListener("mouseleave", play);
    hero.addEventListener("focusin", stop); hero.addEventListener("focusout", play);
    document.addEventListener("visibilitychange", () => document.hidden ? stop() : play());
    let sx = null;   // swipe on phones
    hero.addEventListener("touchstart", e => { sx = e.touches[0].clientX; }, { passive: true });
    hero.addEventListener("touchend", e => { if (sx == null) return; const dx = e.changedTouches[0].clientX - sx; if (Math.abs(dx) > 40) { show(idx + (dx < 0 ? -1 : 1)); play(); } sx = null; });
    hero.addEventListener("pointermove", e => {
      if (e.pointerType !== "mouse" || GlowUp.still()) return;
      const r = hero.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      hero.style.setProperty("--px", (x * -18).toFixed(1) + "px"); hero.style.setProperty("--py", (y * -12).toFixed(1) + "px");
    });
    hero.addEventListener("pointerleave", () => { hero.style.setProperty("--px", "0px"); hero.style.setProperty("--py", "0px"); });
    play();
  }

  const all = () => { trends(); draw(); };
  all();
  document.addEventListener("themechange", () => setTimeout(all, 40));
})();
