/* AI Soil Lab Report Analyzer - front-end (vanilla JS). Loaded after the main dashboard script. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const inr = (x) => (x < 0 ? "-" : "") + "₹" + Math.abs(Math.round(x)).toLocaleString("en-IN");
  const STEPS = ["Upload report", "Extract data", "Verify values", "Soil health", "Farm & season", "AI recommendation", "Top 5 crops", "Yield & profit", "Download"];
  const SA = { screen: "upload", id: null, token: null, kind: null, filename: null, sha: null, blobUrl: null, meta: null, extraction: null,
               entries: {}, analysis: null, rec: null, loc: { state: "Karnataka", district: "", taluk: "", village: "", area_acres: 2, irrigation: "limited", season: "kharif", soil_type: "", climate: null },
               busy: false, error: null, charts: [] };
  let root, chartReady = null;

  /* ---------------- API ---------------- */
  async function api(path, opt = {}) {
    const headers = { "Content-Type": "application/json" };
    if (SA.token && opt.auth !== false) headers["X-Report-Token"] = SA.token;
    const r = await fetch("/api/soil" + path, { method: opt.method || "GET", headers, body: opt.body ? JSON.stringify(opt.body) : undefined });
    if (opt.blob && r.ok) return r.blob();
    let data = null;
    try { data = await r.json(); } catch (e) { /* not JSON */ }
    if (!r.ok) {
      const d = (data && data.detail) || {};
      const err = new Error(typeof d === "string" ? d : d.message || "Request failed (" + r.status + ")");
      err.code = d.code || "error";
      throw err;
    }
    return data;
  }

  /* ---------------- Chart.js (local copy, then CDN, then simple bars) ---------------- */
  function loadChart() {
    if (chartReady) return chartReady;
    const tryLoad = (src) => new Promise((res) => { const s = document.createElement("script"); s.src = src; s.onload = () => res(!!window.Chart); s.onerror = () => res(false); document.head.appendChild(s); });
    chartReady = window.Chart ? Promise.resolve(true)
      : tryLoad("/static/vendor/chart.umd.js").then((ok) => ok || tryLoad("https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"));
    return chartReady;
  }
  function barChart(holderId, title, labels, datasets, fmt) {
    const holder = $(holderId);
    if (!holder) return;
    const colors = ["#2e7d32", "#1565c0", "#ef8f00"];
    if (window.Chart) {
      holder.innerHTML = '<canvas></canvas>';
      const ch = new Chart(holder.firstChild, { type: "bar",
        data: { labels, datasets: datasets.map((d, i) => ({ label: d.label, data: d.data, backgroundColor: colors[i % 3], borderRadius: 4 })) },
        options: { responsive: true, plugins: { title: { display: true, text: title }, tooltip: { callbacks: { label: (c) => c.dataset.label + ": " + (fmt ? fmt(c.parsed.y) : c.parsed.y) } } },
                   scales: { y: { beginAtZero: true } } } });
      SA.charts.push(ch);
      return;
    }
    const max = Math.max(1, ...datasets.flatMap((d) => d.data.map(Math.abs)));
    holder.innerHTML = "<h3>" + esc(title) + '</h3><div class="fb">' + labels.map((l, i) => '<div style="margin-bottom:8px"><b>' + esc(l) + "</b>" +
      datasets.map((d, j) => '<div class="r"><span>' + esc(d.label) + '</span><div class="sa-bar"><i style="width:' + Math.max(1, Math.abs(d.data[i]) / max * 100) + "%;background:" + colors[j % 3] +
        '"></i></div><em>' + esc(fmt ? fmt(d.data[i]) : d.data[i]) + "</em></div>").join("") + "</div>").join("") + "</div>";
  }

  /* ---------------- view plumbing ---------------- */
  function stepper() {
    const map = { upload: [1, 1], verify: [3, 2], health: [4, 3], location: [5, 4], results: [9, 5] };
    const [cur, done] = map[SA.screen];
    return '<div class="sa-steps">' + STEPS.map((s, i) => {
      const n = i + 1; let cls = "";
      if (SA.screen === "results") cls = "done"; else if (n === cur || (SA.screen === "upload" && SA.busy && n === 2)) cls = "cur"; else if (n < cur) cls = "done";
      return '<span class="' + cls + '">' + n + ". " + s + "</span>";
    }).join("") + "</div>";
  }
  function setBusy(b, msg) { SA.busy = b; SA.busyMsg = msg || ""; render(); }
  function cleanup() { SA.charts.forEach((c) => c.destroy && c.destroy()); SA.charts = []; }
  function render() {
    cleanup();
    const fn = { upload: vUpload, verify: vVerify, health: vHealth, location: vLocation, results: vResults }[SA.screen];
    root.innerHTML = '<div class="sa-card"><h2>🧪 AI Soil Lab Report Analyzer</h2><div class="sa-small">Test your soil in a laboratory, upload your report, and discover which crops suit your land.</div></div>' + stepper() + fn();
    const after = { upload: bindUpload, verify: bindVerify, health: bindHealth, location: bindLocation, results: bindResults }[SA.screen];
    if (after) after();
  }
  function preview() {
    if (!SA.blobUrl) return '<div class="sa-small">No file (values entered manually).</div>';
    return '<div class="sa-prev">' + (SA.kind === "pdf" ? '<iframe src="' + SA.blobUrl + '" title="Uploaded report"></iframe>' : '<img src="' + SA.blobUrl + '" alt="Uploaded report">') + "</div>" +
      (SA.kind === "pdf" ? '<div class="sa-small" style="margin-top:4px"><a href="' + SA.blobUrl + '" target="_blank" rel="noopener">Open the report in a new tab</a> if the preview is blank.</div>' : "");
  }
  function errBox() { return SA.error ? '<div class="sa-err"><b>' + esc(SA.error.message) + "</b>" + (SA.error.manual ? '<div class="sa-row"><button class="sa-btn" id="saManual">Enter values manually</button><button class="sa-btn alt" id="saRetry">Upload a clearer copy</button></div>' : "") + "</div>" : ""; }

  /* ---------------- screen 1/2: upload + extraction ---------------- */
  function vUpload() {
    const ocr = SA.meta && SA.meta.ocr && !SA.meta.ocr.available ? '<div class="sa-warn">OCR is not installed on this server, so <b>scanned reports and photos cannot be read</b> (text-based PDFs still work). You can always enter values manually. <span class="sa-small">(' + esc(SA.meta.ocr.detail) + ")</span></div>" : "";
    return '<div class="sa-card"><h2>Step 1 · Upload your soil laboratory report</h2>' + ocr +
      '<div class="sa-drop" id="saDrop"><div style="font-size:34px">📄</div><div><b>Click to choose</b> or drag &amp; drop your soil test report</div><div class="sa-small">PDF, JPG, JPEG or PNG · up to ' + ((SA.meta && SA.meta.max_mb) || 10) + ' MB · scanned reports are supported</div>' +
      '<input type="file" id="saFile" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" style="display:none"></div>' + errBox() +
      (SA.busy ? '<div class="sa-ok"><span class="sa-spin"></span>' + esc(SA.busyMsg) + "</div>" : "") +
      '<div class="sa-row"><button class="sa-btn alt" id="saManual2"' + (SA.busy ? " disabled" : "") + ">I don't have a report - enter values manually</button></div>" +
      '<div class="sa-small" style="margin-top:10px">🔒 Your report is stored privately under a random ID, protected by a secret key held only in your browser, and you can delete it at any time. We read soil values only - no names or phone numbers are extracted.</div></div>';
  }
  function bindUpload() {
    const drop = $("saDrop"), file = $("saFile");
    drop.onclick = () => !SA.busy && file.click();
    drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); if (!SA.busy && e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]); };
    file.onchange = () => file.files[0] && handleFile(file.files[0]);
    const man = () => startManual();
    $("saManual2").onclick = man;
    if ($("saManual")) $("saManual").onclick = man;
    if ($("saRetry")) $("saRetry").onclick = () => { SA.error = null; render(); };
  }
  function handleFile(f) {
    const ext = (f.name.split(".").pop() || "").toLowerCase();
    const maxMb = (SA.meta && SA.meta.max_mb) || 10;
    if (!["pdf", "jpg", "jpeg", "png"].includes(ext)) { SA.error = { message: "Unsupported file type. Please upload a PDF, JPG, JPEG or PNG." }; return render(); }
    if (f.size > maxMb * 1048576) { SA.error = { message: "File is too large (limit " + maxMb + " MB). Please upload a smaller copy." }; return render(); }
    if (f.size === 0) { SA.error = { message: "The file is empty." }; return render(); }
    SA.error = null; SA.kind = ext === "pdf" ? "pdf" : "img"; SA.filename = f.name;
    if (SA.blobUrl) URL.revokeObjectURL(SA.blobUrl);
    SA.blobUrl = URL.createObjectURL(f);
    const rd = new FileReader();
    rd.onload = async () => {
      setBusy(true, "Reading your report… scanned reports and photos can take 10-30 seconds.");
      try {
        const r = await api("/upload", { method: "POST", auth: false, body: { filename: f.name, content_b64: String(rd.result).split(",")[1] } });
        SA.id = r.report_id; SA.token = r.token; SA.sha = r.sha256; SA.extraction = r.extraction;
        SA.entries = {};
        Object.entries(r.extraction.params).forEach(([k, e]) => { if (e.status === "found" && e.value != null) SA.entries[k] = { value: e.value, unit: e.unit, basis: e.basis }; });
        if (r.extraction.soil_type_hint && !SA.loc.soil_type) SA.loc.soil_type = r.extraction.soil_type_hint;
        SA.busy = false; SA.screen = "verify"; render();
      } catch (e) {
        SA.busy = false; SA.error = { message: e.message, manual: true, code: e.code }; render();
      }
    };
    rd.readAsDataURL(f);
    setBusy(true, "Uploading…");
  }
  async function startManual() {
    try {
      setBusy(true, "Preparing manual entry…");
      const r = await api("/manual", { method: "POST", auth: false });
      SA.id = r.report_id; SA.token = r.token; SA.sha = null; SA.filename = null; SA.extraction = r.extraction; SA.entries = {};
      if (!SA.kind || SA.error) { /* keep any preview the farmer already loaded */ }
      SA.busy = false; SA.error = null; SA.screen = "verify"; render();
    } catch (e) { SA.busy = false; SA.error = { message: e.message }; render(); }
  }

  /* ---------------- screen 3: verify ---------------- */
  function confBadge(e) {
    if (!e || e.status !== "found") return '<span class="pill grey">not found</span>';
    return '<span class="pill ' + { high: "green", medium: "amber", low: "red" }[e.confidence] + '">' + esc(e.confidence) + " confidence</span>";
  }
  function vVerify() {
    const ex = SA.extraction || { params: {} }, P = SA.meta.params;
    const rows = (grp) => Object.entries(P).filter(([, p]) => p.group === grp).map(([k, p]) => {
      const e = ex.params[k], cur = SA.entries[k] || {};
      const unitSel = p.units.length > 1 ? '<select data-k="' + k + '" data-f="unit">' + p.units.map((u) => '<option value="' + esc(u) + '"' + ((cur.unit || p.unit) === u ? " selected" : "") + ">" + esc(u) + "</option>").join("") + "</select>" : '<span class="sa-small">' + esc(p.unit || "(unitless)") + "</span>";
      let basis = "";
      if (k === "p" || k === "k") basis = '<select data-k="' + k + '" data-f="basis"><option value="">as ' + k.toUpperCase() + "</option><option value=\"oxide\"" + (cur.basis === "oxide" ? " selected" : "") + ">as " + (k === "p" ? "P₂O₅" : "K₂O") + "</option></select>";
      if (k === "oc") basis = '<select data-k="oc" data-f="basis"><option value="">as organic carbon</option><option value="om"' + (cur.basis === "om" ? " selected" : "") + ">as organic matter</option></select>";
      const notes = e && e.notes && e.notes.length ? '<div class="sa-small" style="color:var(--amb)">⚠ ' + e.notes.map(esc).join("<br>⚠ ") + "</div>" : "";
      const src = e && e.source ? '<div class="src">Read from: “' + esc(e.source) + "”</div>" : "";
      return '<tr class="' + (e && e.unit_assumed ? "assumed" : "") + '"><td><b>' + esc(p.label) + "</b></td><td><input type=\"number\" step=\"any\" data-k=\"" + k + "\" data-f=\"value\" value=\"" + (cur.value == null ? "" : esc(cur.value)) + '" placeholder="—"></td><td>' + unitSel + (basis ? "<br>" + basis : "") + "</td><td>" + confBadge(e) + notes + src + "</td></tr>";
    }).join("");
    const manual = ex.engine === "manual entry";
    const found = ex.found_count || 0;
    const warns = (ex.warnings || []).map((w) => '<div class="sa-warn">' + esc(w) + "</div>").join("");
    const meth = ex.methods && ex.methods.length ? '<div class="sa-small">Laboratory methods mentioned in the report: ' + ex.methods.map(esc).join(", ") + "</div>" : "";
    return '<div class="sa-two"><div class="sa-sticky"><div class="sa-card"><h3>Your uploaded report</h3>' + preview() + '<div class="sa-small" style="margin-top:6px">Compare each value on the right with this report.</div></div></div>' +
      '<div><div class="sa-card"><h2>Step 2-3 · Check the extracted values</h2>' +
      (manual ? '<div class="sa-ok">Enter the values from your soil test report. Leave blank anything your report does not contain - missing values are never guessed.</div>'
              : '<div class="sa-ok">We found <b>' + found + "</b> parameter(s) using " + esc(ex.engine) + (ex.ocr_used ? " (OCR on a scanned report)" : "") + ". <b>Please verify every value against your report</b>" + (ex.ocr_used ? " - scanned text can contain mistakes such as lost decimal points or misread digits" : "") + ". Orange boxes mean the unit was not printed next to the value.</div>") +
      warns + meth + '<div id="saVerr"></div>' +
      '<h3 style="margin-top:12px">Main soil parameters</h3><table class="sa-tbl"><tr><th>Parameter</th><th>Value</th><th>Unit</th><th>Extraction</th></tr>' + rows("main") + "</table>" +
      '<h3 style="margin-top:14px">Micronutrients &amp; sulphur (optional)</h3><table class="sa-tbl"><tr><th>Parameter</th><th>Value</th><th>Unit</th><th>Extraction</th></tr>' + rows("micro") + "</table>" +
      '<div class="sa-row"><button class="sa-btn" id="saAnalyse"' + (SA.busy ? " disabled" : "") + '>Confirm values &amp; analyse my soil →</button><button class="sa-btn alt" id="saBack">← Upload another report</button></div>' +
      (SA.busy ? '<div class="sa-ok"><span class="sa-spin"></span>Analysing…</div>' : "") + "</div></div></div>";
  }
  function bindVerify() {
    root.querySelectorAll("[data-k]").forEach((el) => {
      el.onchange = el.oninput = () => {
        const k = el.dataset.k, f = el.dataset.f;
        const cur = SA.entries[k] || (SA.entries[k] = { value: "", unit: SA.meta.params[k].unit, basis: "" });
        cur[f] = el.value;
      };
    });
    $("saBack").onclick = () => { SA.screen = "upload"; SA.error = null; render(); };
    $("saAnalyse").onclick = async () => {
      const entries = {};
      Object.entries(SA.entries).forEach(([k, e]) => { if (e.value !== "" && e.value != null) entries[k] = { value: parseFloat(e.value), unit: e.unit || SA.meta.params[k].unit, basis: e.basis || null }; });
      try {
        SA.busy = true; $("saAnalyse").disabled = true;
        SA.analysis = await api("/" + SA.id + "/analyze", { method: "POST", body: { values: entries } });
        SA.busy = false; SA.screen = "health"; render();
      } catch (e) {
        SA.busy = false; $("saAnalyse").disabled = false; $("saVerr").innerHTML = '<div class="sa-err"><b>' + esc(e.message) + "</b></div>";
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    };
  }

  /* ---------------- screen 4: soil health ---------------- */
  function vHealth() {
    const a = SA.analysis, s = a.summary, col = { Good: "green", "Needs attention": "amber", "Needs correction": "red" }[s.rating];
    const rows = a.ratings.map((r) => '<tr><td><b>' + esc(r.label) + "</b></td><td>" + esc(r.value.toFixed(r.value < 10 ? 2 : 0)) + " " + esc(r.unit) + '</td><td><span class="pill ' + r.color + '">' + esc(r.status) + "</span></td><td>" + esc(r.explanation) + '<div class="sa-small">Reference: ' + esc(r.reference) + "</div></td></tr>").join("");
    const inv = Object.entries(a.invalid || {}).map(([k, m]) => '<div class="sa-warn"><b>' + esc(SA.meta.params[k].label) + ":</b> " + esc(m) + " This value was not used.</div>").join("");
    return '<div class="sa-card"><h2>Step 4 · Soil health analysis</h2><div class="sa-ok" style="border-color:var(--' + { green: "mg", amber: "amb", red: "red" }[col] + ')"><b>Overall: ' + esc(s.rating) + "</b> - " + esc(s.message) + " (" + s.desirable + " of " + s.evaluated + " evaluated parameters are in a desirable range.)</div>" + inv +
      '<table class="sa-tbl"><tr><th>Parameter</th><th>Your value</th><th>Status</th><th>Interpretation</th></tr>' + rows + "</table>" +
      '<div class="sa-small" style="margin-top:8px">' + esc(a.method_note) + (a.missing.length ? " Not in your report: " + a.missing.map(esc).join(", ") + "." : "") + "</div>" +
      '<div class="sa-row"><button class="sa-btn" id="saNext">Next: farm location &amp; season →</button><button class="sa-btn alt" id="saEdit">← Edit values</button></div></div>';
  }
  function bindHealth() { $("saNext").onclick = () => { SA.screen = "location"; render(); }; $("saEdit").onclick = () => { SA.screen = "verify"; render(); }; }

  /* ---------------- screen 5: location ---------------- */
  function vLocation() {
    const L = SA.loc, M = SA.meta, kn = L.state === "Karnataka";
    const opt = (obj, cur, blank) => (blank ? '<option value="">' + esc(blank) + "</option>" : "") + Object.entries(obj).map(([k, v]) => '<option value="' + esc(k) + '"' + (cur === k ? " selected" : "") + ">" + esc(v) + "</option>").join("");
    const c = L.climate || {};
    return '<div class="sa-card"><h2>Step 5 · Farm location, irrigation and season</h2><div id="saLerr"></div><div class="sa-form">' +
      '<div><label>State</label><select id="lState">' + M.states.map((s) => '<option' + (L.state === s ? " selected" : "") + ">" + esc(s) + "</option>").join("") + "</select></div>" +
      '<div><label>District</label>' + (kn ? '<select id="lDist"><option value="">Select district</option>' + M.districts.map((d) => '<option' + (L.district === d ? " selected" : "") + ">" + esc(d) + "</option>").join("") + "</select>" : '<input id="lDist" value="' + esc(L.district) + '" placeholder="District name">') + "</div>" +
      '<div><label>Taluk</label><input id="lTaluk" value="' + esc(L.taluk) + '" maxlength="60"></div><div><label>Village</label><input id="lVillage" value="' + esc(L.village) + '" maxlength="80"></div>' +
      '<div><label>Land area (acres)</label><input id="lArea" type="number" min="0.1" max="1000" step="0.1" value="' + esc(L.area_acres) + '"></div>' +
      '<div><label>Irrigation availability</label><select id="lIrr">' + opt(M.irrigation, L.irrigation) + "</select></div>" +
      '<div><label>Intended planting season</label><select id="lSeason">' + opt(M.seasons, L.season) + "</select></div>" +
      '<div><label>Soil type' + (SA.extraction && SA.extraction.soil_type_hint ? " (suggested from your report)" : "") + '</label><select id="lSoil">' + opt(M.soil_types, L.soil_type, "Not sure / unknown") + "</select></div></div>" +
      '<h3 style="margin-top:14px">Seasonal climate used for the recommendation</h3><div class="sa-form"><div><label>Mean temperature (°C)</label><input id="cTemp" type="number" step="0.1" value="' + esc(c.temp != null ? c.temp : "") + '"></div>' +
      '<div><label>Seasonal rainfall (mm)</label><input id="cRain" type="number" step="1" value="' + esc(c.rain != null ? c.rain : "") + '"></div><div><label>Relative humidity (%)</label><input id="cRh" type="number" step="1" value="' + esc(c.rh != null ? c.rh : "") + '"></div></div>' +
      '<div class="sa-small" id="cSrc" style="margin-top:6px">' + esc(c.source || (kn ? "Choose a district and season to load default climate." : "No default climate for this state - please enter the values.")) + "</div>" +
      '<div class="sa-small">Taluk and village are saved with your report but climate is estimated at district level, so please edit the climate values if you know your local rainfall.</div>' +
      '<div class="sa-row"><button class="sa-btn" id="saRun"' + (SA.busy ? " disabled" : "") + '>🤖 Run AI crop recommendation</button><button class="sa-btn alt" id="saBack2">← Back</button></div>' +
      (SA.busy ? '<div class="sa-ok"><span class="sa-spin"></span>Running the Random Forest model and economics…</div>' : "") + "</div>";
  }
  function readLoc() {
    const L = SA.loc;
    L.state = $("lState").value; L.district = $("lDist").value; L.taluk = $("lTaluk").value; L.village = $("lVillage").value;
    L.area_acres = parseFloat($("lArea").value); L.irrigation = $("lIrr").value; L.season = $("lSeason").value; L.soil_type = $("lSoil").value;
    const num = (id) => ($(id).value === "" ? null : parseFloat($(id).value));
    L.climate = Object.assign({}, L.climate, { temp: num("cTemp"), rain: num("cRain"), rh: num("cRh") });
  }
  async function loadClimate() {
    readLoc();
    const L = SA.loc;
    if (L.state !== "Karnataka" || !L.district || !L.season) return;
    try {
      const r = await api("/climate", { method: "POST", body: { state: L.state, district: L.district, season: L.season } });
      if (r.available) { L.climate = r.climate; $("cTemp").value = r.climate.temp; $("cRain").value = r.climate.rain; $("cRh").value = r.climate.rh; $("cSrc").textContent = r.climate.source; }
    } catch (e) { /* manual entry still possible */ }
  }
  function bindLocation() {
    $("lState").onchange = () => { readLoc(); SA.loc.district = ""; SA.loc.climate = null; render(); };
    $("lDist").onchange = loadClimate; $("lSeason").onchange = loadClimate;
    $("saBack2").onclick = () => { readLoc(); SA.screen = "health"; render(); };
    if (!SA.loc.climate && SA.loc.state === "Karnataka" && SA.loc.district) loadClimate();   // pre-selected district: fill climate straight away
    $("saRun").onclick = async () => {
      readLoc();
      const L = SA.loc;
      const miss = !L.state ? "state" : !L.district ? "district" : !(L.area_acres > 0) ? "land area" : null;
      if (miss) { $("saLerr").innerHTML = '<div class="sa-err"><b>Please enter the ' + miss + ".</b></div>"; return; }
      try {
        SA.busy = true; $("saRun").disabled = true;
        SA.rec = await api("/" + SA.id + "/recommend", { method: "POST", body: { state: L.state, district: L.district, taluk: L.taluk, village: L.village, area_acres: L.area_acres, irrigation: L.irrigation, season: L.season, soil_type: L.soil_type || null, climate: L.climate } });
        SA.busy = false; SA.screen = "results"; render(); window.scrollTo({ top: 0 });
        try {
          AGRO.history.add({ type: "soil", title: "Soil report analysis - " + L.district + " (" + L.season + ")", summary: "Top crops: " + SA.rec.top.slice(0, 3).map((x) => x.name.en.split(" (")[0]).join(", ") + " · soil health: " + SA.analysis.summary.rating,
            soil: { id: SA.id, token: SA.token }, data: { top: SA.rec.top.slice(0, 5).map((x) => ({ crop: x.crop, score: x.suitability_score, profit: x.economics.profit })) } });
        } catch (e) { /* history is optional */ }
      } catch (e) { SA.busy = false; $("saRun").disabled = false; $("saLerr").innerHTML = '<div class="sa-err"><b>' + esc(e.message) + "</b></div>"; }
    };
  }

  /* ---------------- screens 6-9: results dashboard ---------------- */
  function bars(items) {
    return '<div class="fb">' + Object.entries(items).map(([k, v]) => '<div class="r"><span title="' + esc(k) + '">' + esc(k) + '</span><div class="sa-bar"><i style="width:' + v + '%"></i></div><b>' + v + "</b></div>").join("") + "</div>";
  }
  function cropCard(t) {
    const e = t.economics, pc = { "Good fit": "green", "Moderate fit": "amber", "Poor fit": "red" }[t.fit_label];
    const q = (x) => x.toFixed(1);
    return '<div class="sa-crop"><div class="hd"><div class="rk">' + t.rank + "</div><h4>" + esc(t.name.en) + ' <span class="sa-small">' + esc(t.name.kn) + " · " + esc(t.name.hi) + '</span></h4><span class="pill ' + pc + '">' + esc(t.fit_label) + "</span></div>" +
      '<div class="sa-grid"><div><div class="sa-kv"><b>Suitability score: ' + t.suitability_score + '/100</b> <span title="' + esc(t.suitability_note) + '">ⓘ</span></div><div class="sa-bar"><i style="width:' + t.suitability_score + '%"></i></div>' +
      '<div class="sa-kv"><b>ML likelihood: ' + (t.ml_probability * 100).toFixed(0) + '%</b> <span title="' + esc(t.ml_note) + '">ⓘ</span> · ML rank #' + t.ml_rank + (t.ml_agrees ? " ✓" : "") + '</div><div class="sa-bar ml"><i style="width:' + Math.min(100, t.ml_probability * 100) + '%"></i></div>' +
      '<div class="sa-small">Two different measures: the suitability score is a transparent agronomic fit; the ML likelihood is the model\'s share of votes among 13 crops.</div></div>' +
      '<div><div class="sa-kv"><b>Soil suitability: ' + (t.soil_suitability.score == null ? "n/a" : t.soil_suitability.score + "/100") + '</b> (' + t.soil_suitability.params_used + " soil factors used)</div>" + bars(t.soil_suitability.items) + "</div>" +
      '<div><div class="sa-kv"><b>Climate suitability: ' + t.climate_suitability.score + "/100</b> · season fit " + Math.round(t.climate_suitability.season_fit) + "</div>" + bars(t.climate_suitability.items) + "</div></div>" +
      '<div class="sa-grid" style="margin-top:10px"><div class="sa-kv"><b>Why recommended</b><ul>' + t.why.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul></div>" +
      '<div class="sa-kv"><b>Expected yield</b><br>' + q(e.yield_p50) + " quintal/acre<br><span class=\"sa-small\">likely " + q(e.yield_p10) + " - " + q(e.yield_p90) + "</span><br><b>Cultivation cost</b> " + inr(e.cost) + "<br><b>Expected revenue</b> " + inr(e.revenue) + '<br><span class="sa-small">at ' + inr(e.price) + "/quintal (" + esc(e.price_source) + ')</span><br><b style="color:' + (e.profit >= 0 ? "var(--g)" : "var(--red)") + '">Estimated profit ' + inr(e.profit) + '</b><br><span class="sa-small">range ' + inr(e.profit_p10) + " to " + inr(e.profit_p90) + "</span></div>" +
      '<div class="sa-kv"><b>Potential risks</b><ul>' + t.risks.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul></div></div></div>";
  }
  function vResults() {
    const r = SA.rec, a = SA.analysis, m = r.model.metrics, s = a.summary;
    const pills = a.ratings.map((x) => '<span class="pill ' + x.color + '" style="margin:2px" title="' + esc(x.explanation) + '">' + esc(x.label.replace(/ \(.*/, "")) + ": " + esc(x.status) + "</span>").join(" ");
    const ext = a.ratings.map((x) => "<tr><td>" + esc(x.label) + "</td><td>" + esc(x.value.toFixed(x.value < 10 ? 2 : 0)) + " " + esc(x.unit) + "</td></tr>").join("");
    const imps = r.improvements.map((i) => '<div class="sa-imp ' + i.priority + '"><b>' + esc(i.category) + " · " + esc(i.title) + '</b> <span class="sa-small">(' + i.priority + " priority)</span><br>" + esc(i.text) + "</div>").join("");
    const climateTxt = r.location_used.climate;
    return '<div class="sa-card"><h2>Results dashboard</h2><div class="sa-row" style="margin:0"><button class="sa-btn" id="saPdf">⬇ Step 9 · Download full soil analysis report (PDF)</button><button class="sa-btn alt" id="saChange">Change location / season</button><button class="sa-btn alt" id="saNew">Analyse another report</button></div><div id="saRerr"></div></div>' +
      '<div class="sa-two"><div class="sa-card"><h3>A · Uploaded soil report</h3>' + preview() + '<div class="sa-small" style="margin-top:6px">' + esc(SA.filename || "Manual entry") + (SA.sha ? " · checksum " + esc(SA.sha.slice(0, 12)) + "…" : "") + '</div><div class="sa-row"><button class="sa-btn danger" id="saDel">🗑 Delete my report</button></div></div>' +
      '<div class="sa-card"><h3>B · Extracted &amp; verified soil parameters</h3><table class="sa-tbl"><tr><th>Parameter</th><th>Value</th></tr>' + ext + "</table></div></div>" +
      '<div class="sa-card"><h3>C · Soil health summary</h3><div class="sa-ok" style="border-color:var(--' + { Good: "mg", "Needs attention": "amb", "Needs correction": "red" }[s.rating] + ')"><b>' + esc(s.rating) + "</b> - " + esc(s.message) + "</div>" + pills + "</div>" +
      '<div class="sa-card"><h3>D · Top five recommended crops</h3>' + (r.evidence.warning ? '<div class="sa-warn">' + esc(r.evidence.warning) + "</div>" : "") + (r.fit_warning ? '<div class="sa-warn">' + esc(r.fit_warning) + "</div>" : "") +
      '<div class="sa-small" style="margin-bottom:4px">Crops are ranked by <b>agronomic suitability</b> (soil + climate + season + ML model), not by profit - compare the estimated profit and risks before deciding.</div><div class="sa-small" style="margin-bottom:8px">Used: ' + esc(r.location.district) + " · " + esc(r.location.season) + " · " + climateTxt.temp + " °C, " + climateTxt.rain + " mm rain, " + climateTxt.rh + "% humidity · " + esc(r.location.irrigation) + " irrigation · " + r.location.area_acres + " acres</div>" + r.top.map(cropCard).join("") + "</div>" +
      '<div class="sa-charts"><div class="sa-card" id="ch1"></div><div class="sa-card" id="ch2"></div><div class="sa-card" id="ch3" style="grid-column:1/-1"></div></div>' +
      '<div class="sa-card"><h3>H · Soil improvement recommendations</h3>' + imps + '<div class="sa-small">General guidance only - exact fertiliser doses depend on crop, soil, yield target and local recommendations.</div></div>' +
      '<div class="sa-card"><h3>How the AI works &amp; its limits</h3><div class="sa-small">' + esc(r.model.definition) + "<br><br><b>Model validation</b> (held-out " + m.n_test + " samples, " + m.n_crops + " crops): top-1 " + (m.top1 * 100).toFixed(0) + "% (chance " + (m.chance_top1 * 100).toFixed(0) + "%), top-5 " + (m.top5 * 100).toFixed(0) + "% (chance " + (m.chance_top5 * 100).toFixed(0) + "%). Data: " + esc(m.data_source) + ".<br><br>" + esc(r.model.data_note) + "<ul>" + r.assumptions.map((x) => "<li>" + esc(x) + "</li>").join("") + "</ul></div></div>";
  }
  async function bindResults() {
    const r = SA.rec, c = r.chart;
    await loadChart();
    barChart("ch1", "E · Crop suitability comparison (rule-based score vs ML likelihood, %)", c.names, [{ label: "Suitability score", data: c.suitability }, { label: "ML likelihood %", data: c.ml }]);
    barChart("ch2", "F · Expected yield (quintal/acre)", c.names, [{ label: "Expected yield", data: c.yield_p50 }, { label: "Low (P10)", data: c.yield_p10 }, { label: "High (P90)", data: c.yield_p90 }]);
    barChart("ch3", "G · Cultivation cost, expected revenue and profit (₹)", c.names, [{ label: "Cost", data: c.cost }, { label: "Revenue", data: c.revenue }, { label: "Profit", data: c.profit }], inr);
    $("saPdf").onclick = async () => {
      const b = $("saPdf"); b.disabled = true;
      try {
        const blob = await api("/" + SA.id + "/report.pdf", { blob: true });
        const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "AgroGenius_Soil_Report.pdf"; document.body.appendChild(a); a.click(); a.remove();
      } catch (e) { $("saRerr").innerHTML = '<div class="sa-err"><b>' + esc(e.message) + "</b></div>"; }
      b.disabled = false;
    };
    $("saChange").onclick = () => { SA.screen = "location"; render(); };
    $("saNew").onclick = reset;
    $("saDel").onclick = async () => {
      if (!confirm("Delete your uploaded report and results from the server? This cannot be undone.")) return;
      try { await api("/" + SA.id, { method: "DELETE" }); reset(); } catch (e) { $("saRerr").innerHTML = '<div class="sa-err"><b>' + esc(e.message) + "</b></div>"; }
    };
  }
  function reset() {
    if (SA.blobUrl) URL.revokeObjectURL(SA.blobUrl);
    Object.assign(SA, { screen: "upload", id: null, token: null, kind: null, filename: null, sha: null, blobUrl: null, extraction: null, entries: {}, analysis: null, rec: null, busy: false, error: null });
    SA.loc.soil_type = ""; render(); window.scrollTo({ top: 0 });
  }

  /* ---------------- mounted by the dashboard shell ---------------- */
  async function mount(container) {
    container.innerHTML = '<div id="soilApp"></div>';
    root = container.firstChild;
    if (!SA.meta) {
      root.innerHTML = '<div class="sa-card"><span class="sa-spin"></span>Loading…</div>';
      try { SA.meta = await api("/meta", { auth: false }); SA.loc.district = (window.AGRO && AGRO.farm().district) || "Davanagere"; }
      catch (e) { root.innerHTML = '<div class="sa-card"><div class="sa-err"><b>The Soil Analyzer is not available on this server.</b> ' + esc(e.message) + "</div></div>"; return; }
    }
    render();
  }
  window.AGRO.register("soil", { mount: mount, redraw: null });
})();
