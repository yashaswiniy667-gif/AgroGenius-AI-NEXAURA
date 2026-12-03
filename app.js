/* AgroGenius AI - app shell: router, shared helpers, charts, history, farm profile. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const inr = (x) => (x < 0 ? "-" : "") + "₹" + Math.abs(Math.round(x || 0)).toLocaleString("en-IN");
  const ORDER = ["dashboard", "disease", "crop", "weather", "soil", "market", "profit", "assistant", "marketplace", "history"];
  const NAV = {
    dashboard: { icon: "🏠", en: "Dashboard", kn: "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್", hi: "डैशबोर्ड", sub: "Farm overview and profit summary" },
    disease: { icon: "🍃", en: "Disease Detection", kn: "ರೋಗ ಪತ್ತೆ", hi: "रोग पहचान", sub: "AI leaf image analysis" },
    crop: { icon: "🌱", en: "Crop Recommendation", kn: "ಬೆಳೆ ಶಿಫಾರಸು", hi: "फसल सिफारिश", sub: "Best crop for your land" },
    weather: { icon: "⛅", en: "Weather Forecast", kn: "ಹವಾಮಾನ ಮುನ್ಸೂಚನೆ", hi: "मौसम पूर्वानुमान", sub: "Rainfall and weather alerts" },
    soil: { icon: "🧪", en: "Soil Lab Analyzer", kn: "ಮಣ್ಣು ಪರೀಕ್ಷಾ ವಿಶ್ಲೇಷಣೆ", hi: "मिट्टी जाँच विश्लेषण", sub: "Upload your lab report" },
    market: { icon: "📈", en: "Market Intelligence", kn: "ಮಾರುಕಟ್ಟೆ ಮಾಹಿತಿ", hi: "बाज़ार जानकारी", sub: "Mandi prices and predictions" },
    profit: { icon: "🧮", en: "Profit Calculator", kn: "ಲಾಭ ಕ್ಯಾಲ್ಕುಲೇಟರ್", hi: "मुनाफ़ा कैलकुलेटर", sub: "Investment and net profit" },
    assistant: { icon: "🤖", en: "AI Farming Assistant", kn: "ಎಐ ಕೃಷಿ ಸಹಾಯಕ", hi: "एआई खेती सहायक", sub: "Multilingual farming chatbot" },
    marketplace: { icon: "🤝", en: "Farmer Marketplace", kn: "ರೈತ ಮಾರುಕಟ್ಟೆ", hi: "किसान बाज़ार", sub: "Connect with buyers" },
    history: { icon: "🗂️", en: "Reports & History", kn: "ವರದಿ ಮತ್ತು ಇತಿಹಾಸ", hi: "रिपोर्ट और इतिहास", sub: "Past predictions and farm reports" },
  };
  const S18 = { // shell strings
    myfarm: { en: "My farm", kn: "ನನ್ನ ಹೊಲ", hi: "मेरा खेत" }, acres: { en: "acres", kn: "ಎಕರೆ", hi: "एकड़" },
    save: { en: "Save", kn: "ಉಳಿಸಿ", hi: "सहेजें" }, cancel: { en: "Cancel", kn: "ರದ್ದು", hi: "रद्द करें" },
    district: { en: "District", kn: "ಜಿಲ್ಲೆ", hi: "ज़िला" }, crop: { en: "Main crop", kn: "ಮುಖ್ಯ ಬೆಳೆ", hi: "मुख्य फसल" },
    area: { en: "Area (acres)", kn: "ವಿಸ್ತೀರ್ಣ (ಎಕರೆ)", hi: "क्षेत्र (एकड़)" }, irr: { en: "Irrigated", kn: "ನೀರಾವರಿ ಇದೆ", hi: "सिंचित" },
  };

  const A = { views: {}, meta: null, current: null, charts: {} };
  window.AGRO = A;
  A.$ = $; A.esc = esc; A.inr = inr; A.NAV = NAV;

  /* ---------- storage (never throws) ---------- */
  const store = {
    get(k, d) { try { const v = localStorage.getItem("agro." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("agro." + k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  };
  A.store = store;
  A.lang = () => store.get("lang", "en");
  A.t = (key) => (S18[key] ? S18[key][A.lang()] || S18[key].en : key);
  A.farm = () => Object.assign({ name: "", district: "Davanagere", crop: "maize", area: 2, irrigated: true }, store.get("farm", {}));
  A.setFarm = (f) => { store.set("farm", f); renderChip(); };

  /* ---------- API ---------- */
  A.api = async function (path, opt = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opt.headers || {});
    const r = await fetch(path, { method: opt.method || "GET", headers, body: opt.body ? JSON.stringify(opt.body) : undefined });
    if (opt.blob && r.ok) return r.blob();
    let data = null;
    try { data = await r.json(); } catch (e) { /* not JSON */ }
    if (!r.ok) {
      const d = (data && data.detail) || {};
      const err = new Error(typeof d === "string" ? d : d.message || "Request failed (" + r.status + ")");
      err.code = d.code || "error"; err.status = r.status;
      throw err;
    }
    return data;
  };
  A.download = (blob, name) => { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); };
  A.toast = (msg) => { const t = $("toast"); t.textContent = msg; t.classList.remove("hide"); clearTimeout(A._tt); A._tt = setTimeout(() => t.classList.add("hide"), 2800); };
  A.cropName = (k) => (A.meta && A.meta.crops[k] ? A.meta.crops[k][A.lang()] || A.meta.crops[k].en : k);
  A.cropOptions = (cur) => Object.keys(A.meta.crops).map((k) => '<option value="' + k + '"' + (k === cur ? " selected" : "") + ">" + esc(A.cropName(k)) + "</option>").join("");
  A.districtOptions = (cur) => A.meta.districts.map((d) => "<option" + (d === cur ? " selected" : "") + ">" + esc(d) + "</option>").join("");
  A.pill = (cls, text) => '<span class="pill ' + cls + '">' + esc(text) + "</span>";
  A.riskColor = (l) => ["green", "amber", "red"][l];
  A.loading = (msg) => '<div class="card"><span class="spin"></span>' + esc(msg || "Loading…") + "</div>";
  A.errBox = (e) => '<div class="note err"><b>' + esc(e.message || e) + "</b></div>";

  /* ---------- history (browser-local; no login needed) ---------- */
  A.history = {
    list() { return store.get("history", []); },
    add(item) {
      const h = A.history.list();
      h.unshift(Object.assign({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), ts: new Date().toISOString() }, item));
      store.set("history", h.slice(0, 80));
    },
    remove(id) { store.set("history", A.history.list().filter((x) => x.id !== id)); },
    clear() { store.set("history", []); },
  };
  A.compactAnalysis = (a) => { const c = JSON.parse(JSON.stringify(a)); if (c.price) { delete c.price; } if (c.weather) { c.weather = { source: c.weather.source }; } return c; };

  /* ---------- canvas charts (no external library, work offline) ---------- */
  function setup(cv) {
    const dpr = window.devicePixelRatio || 1, W = cv.clientWidth || 600, H = cv.clientHeight || 260;
    cv.width = W * dpr; cv.height = H * dpr;
    const g = cv.getContext("2d"); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
    return { g, W, H, ink: getComputedStyle(document.body).color };
  }
  A.charts.line = function (cv, o) {
    if (!cv) return;
    const { g, W, H, ink } = setup(cv), pad = { l: 54, r: 12, t: 14, b: 26 };
    const n = o.labels.length;
    const all = [].concat(...o.series.map((s) => s.data.filter((v) => v != null)), o.band ? o.band.lo : [], o.band ? o.band.hi : []);
    let mn = Math.min(...all), mx = Math.max(...all); const sp = (mx - mn) || 1; mn -= sp * 0.06; mx += sp * 0.06;
    const X = (i) => pad.l + (W - pad.l - pad.r) * i / Math.max(1, n - 1), Y = (v) => pad.t + (H - pad.t - pad.b) * (1 - (v - mn) / (mx - mn));
    g.font = "11px sans-serif"; g.lineWidth = 1;
    for (let k = 0; k <= 4; k++) { const v = mn + (mx - mn) * k / 4, y = Y(v); g.strokeStyle = "rgba(128,128,128,.25)"; g.beginPath(); g.moveTo(pad.l, y); g.lineTo(W - pad.r, y); g.stroke(); g.fillStyle = ink; g.fillText((o.yFmt || Math.round)(v), 4, y + 4); }
    const step = Math.max(1, Math.ceil(n / 8));
    o.labels.forEach((l, i) => { if (i % step === 0) { g.fillStyle = ink; g.fillText(l, Math.max(0, X(i) - 14), H - 8); } });
    if (o.band) { g.beginPath(); o.band.hi.forEach((v, i) => g[i ? "lineTo" : "moveTo"](X(o.band.from + i), Y(v))); for (let i = o.band.lo.length - 1; i >= 0; i--) g.lineTo(X(o.band.from + i), Y(o.band.lo[i])); g.closePath(); g.fillStyle = "rgba(76,154,42,.22)"; g.fill(); }
    o.series.forEach((s) => { g.beginPath(); let started = false; s.data.forEach((v, i) => { if (v == null) return; g[started ? "lineTo" : "moveTo"](X(i), Y(v)); started = true; }); g.strokeStyle = s.color; g.lineWidth = s.w || 2.2; g.setLineDash(s.dash || []); g.stroke(); g.setLineDash([]); });
    (o.markers || []).forEach((m, k) => { if (m.index < 0 || m.index >= n) return; const x = X(m.index); g.strokeStyle = m.color; g.setLineDash([5, 4]); g.beginPath(); g.moveTo(x, pad.t); g.lineTo(x, H - pad.b); g.stroke(); g.setLineDash([]); g.fillStyle = m.color; g.fillText(m.label, Math.min(x + 4, W - 72), pad.t + 12 + k * 14); });
    if (o.legend) o.legend.forEach((l, i) => { g.fillStyle = l.color; g.fillText("■ " + l.name, pad.l + 8 + i * 120, pad.t + 10); });
  };
  A.charts.bars = function (cv, o) {
    if (!cv) return;
    const { g, W, H, ink } = setup(cv), pad = { l: 54, r: 12, t: 16, b: 28 }, n = o.labels.length, m = o.series.length;
    const all = [].concat(...o.series.map((s) => s.data)); let mx = Math.max(1, ...all), mn = Math.min(0, ...all);
    const Y = (v) => pad.t + (H - pad.t - pad.b) * (1 - (v - mn) / (mx - mn || 1)), gw = (W - pad.l - pad.r) / n;
    g.font = "11px sans-serif";
    for (let k = 0; k <= 4; k++) { const v = mn + (mx - mn) * k / 4, y = Y(v); g.strokeStyle = "rgba(128,128,128,.25)"; g.beginPath(); g.moveTo(pad.l, y); g.lineTo(W - pad.r, y); g.stroke(); g.fillStyle = ink; g.fillText((o.yFmt || Math.round)(v), 4, y + 4); }
    const bw = Math.min(26, gw * 0.8 / m);
    o.labels.forEach((l, i) => {
      o.series.forEach((s, j) => { const x = pad.l + gw * i + (gw - bw * m) / 2 + j * bw, v = s.data[i]; g.fillStyle = s.color; g.fillRect(x, Math.min(Y(v), Y(0)), bw - 2, Math.abs(Y(v) - Y(0))); });
      g.fillStyle = ink; g.fillText(String(l).slice(0, 11), pad.l + gw * i + 2, H - 10);
    });
    if (o.legend !== false && m > 1) o.series.forEach((s, i) => { g.fillStyle = s.color; g.fillText("■ " + s.name, pad.l + 8 + i * 110, pad.t - 3); });
  };
  A.priceChart = function (cv, d, harvestWeek, bestWeek) {
    const hist = d.hist.slice(-26), hn = hist.length, fl = d.mid.length;
    const labels = hist.map((_, i) => (i === 0 ? "26w ago" : i === hn - 1 ? "now" : "")).concat(d.mid.slice(1).map((_, i) => ((i + 1) % 6 === 0 ? "+" + (i + 1) + "w" : "")));
    const mid = new Array(hn - 1).fill(null).concat(d.mid), lo = d.lo, hi = d.hi;
    const marks = []; if (harvestWeek != null) marks.push({ index: hn - 1 + harvestWeek, label: "harvest", color: "#1565c0" });
    if (bestWeek != null && bestWeek !== harvestWeek) marks.push({ index: hn - 1 + bestWeek, label: "best sell", color: "#ef8f00" });
    A.charts.line(cv, { labels, series: [{ data: hist.concat(new Array(fl - 1).fill(null)), color: "#888", name: "history" }, { data: mid, color: "#2e7d32", w: 2.6, name: "forecast" }],
      band: { from: hn - 1, lo, hi }, markers: marks, yFmt: (v) => "₹" + Math.round(v) });
  };

  /* ---------- router / shell ---------- */
  A.register = (name, v) => { A.views[name] = v; };
  A.go = (name) => { location.hash = "#/" + name; };
  function renderNav() {
    const l = A.lang();
    $("nav").innerHTML = ORDER.map((k) => '<button data-v="' + k + '" class="' + (A.current === k ? "active" : "") + '" title="' + esc(NAV[k].sub) + '"><span class="ic">' + NAV[k].icon + "</span>" + esc(NAV[k][l] || NAV[k].en) + "</button>").join("");
    $("nav").querySelectorAll("button").forEach((b) => (b.onclick = () => { A.go(b.dataset.v); $("side").classList.remove("open"); }));
    $("pageTitle").textContent = A.current ? NAV[A.current][l] || NAV[A.current].en : "";
  }
  function renderChip() {
    const f = A.farm();
    $("farmChip").textContent = "📍 " + f.district + " · " + A.cropName(f.crop) + " · " + f.area + " " + A.t("acres");
  }
  async function route() {
    const name = (location.hash.replace(/^#\/?/, "") || "dashboard").split("?")[0];
    const v = A.views[name] ? name : "dashboard";
    A.current = v; renderNav(); renderChip();
    const el = $("view");
    el.innerHTML = A.loading();
    window.scrollTo({ top: 0 });
    try { await A.views[v].mount(el); } catch (e) { el.innerHTML = '<div class="card">' + A.errBox(e) + "</div>"; console.error(e); }
  }
  A.refresh = route;
  function farmDialog() {
    const f = A.farm(), dlg = $("farmDlg");
    dlg.innerHTML = '<form method="dialog" class="f"><h2 style="margin:0;color:var(--g)">📍 ' + esc(A.t("myfarm")) + '</h2><label>' + esc(A.t("district")) + '</label><select id="fdD">' + A.districtOptions(f.district) +
      '</select><label>' + esc(A.t("crop")) + '</label><select id="fdC">' + A.cropOptions(f.crop) + '</select><label>' + esc(A.t("area")) + '</label><input id="fdA" type="number" min="0.1" max="1000" step="0.1" value="' + esc(f.area) +
      '"><label><input type="checkbox" id="fdI"' + (f.irrigated ? " checked" : "") + ' style="width:auto"> ' + esc(A.t("irr")) + '</label><div style="display:flex;gap:8px;margin-top:16px"><button class="btn" value="ok" id="fdS">' + esc(A.t("save")) +
      '</button><button class="btn alt" value="cancel">' + esc(A.t("cancel")) + "</button></div></form>";
    dlg.showModal();
    $("fdS").onclick = () => {
      A.setFarm({ name: f.name, district: $("fdD").value, crop: $("fdC").value, area: Math.max(0.1, parseFloat($("fdA").value) || 1), irrigated: $("fdI").checked });
      setTimeout(route, 0);
    };
  }
  A.start = async function () {
    try { A.user = await A.api("/api/auth/me"); } catch (e) { if (e.status === 401) { location.href = "/login"; return; } }
    $("logout").onclick = async () => { try { await A.api("/api/auth/logout", { method: "POST" }); } catch (e) {} location.href = "/"; };
    if (A.user) $("logout").title = A.user.email;
    try { A.meta = await A.api("/api/meta"); } catch (e) { $("view").innerHTML = '<div class="card">' + A.errBox("Could not reach the AgroGenius server. " + e.message) + "</div>"; return; }
    $("lang").value = A.lang();
    $("lang").onchange = () => { store.set("lang", $("lang").value); route(); };
    $("burger").onclick = () => $("side").classList.toggle("open");
    $("farmChip").onclick = farmDialog;
    window.addEventListener("hashchange", route);
    window.addEventListener("resize", () => { clearTimeout(A._rt); A._rt = setTimeout(() => A.current && A.views[A.current].redraw && A.views[A.current].redraw(), 150); });
    route();
  };
})();
