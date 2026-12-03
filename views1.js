/* Views 1: Dashboard, Disease Detection, Crop Recommendation, Weather Forecast */
(function () {
  "use strict";
  const A = window.AGRO, $ = A.$, esc = A.esc, inr = A.inr;
  const post = (path, body) => A.api(path, { method: "POST", body });
  const wxIcon = (d) => (d.rain >= 10 ? "🌧️" : d.rain >= 2 ? "🌦️" : d.tmax >= 34 ? "☀️" : "⛅");
  const dayLbl = (s) => new Date(s + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric" });
  const farmBody = (f, extra) => Object.assign({ crop: f.crop, city: f.district, area_acres: f.area, soil_n: 0.5, soil_ph: 6.7, irrigated: f.irrigated, lang: A.lang() }, extra || {});
  const sev = (x) => (x > 0.3 ? "#c62828" : x > 0.1 ? "#ef8f00" : "#2e7d32");

  function alertsHtml(list, max) {
    if (!list || !list.length) return '<div class="note">No weather alerts for the next 14 days.</div>';
    return list.slice(0, max || 99).map((a) => '<div class="alert ' + a.level + '"><b>' + esc(a.title) + "</b>" + (a.date ? ' <span class="sub">' + esc(dayLbl(a.date)) + "</span>" : "") + "<br>" + esc(a.text) + "</div>").join("");
  }
  function resizeImage(file, cb) {
    const img = new Image();
    img.onload = () => { const s = Math.min(1, 512 / Math.max(img.width, img.height)), c = document.createElement("canvas"); c.width = img.width * s; c.height = img.height * s; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); cb(c.toDataURL("image/jpeg", 0.85)); };
    img.onerror = () => A.toast("Could not open that image.");
    img.src = URL.createObjectURL(file);
  }

  /* ================= Dashboard ================= */
  A.register("dashboard", {
    async mount(el) {
      const f = A.farm();
      el.innerHTML = '<div class="card"><h2>Welcome 🌾</h2><div class="sub">Overview for <b>' + esc(A.cropName(f.crop)) + "</b> on <b>" + f.area + " acres</b> in <b>" + esc(f.district) + '</b> (change this with the farm chip at the top). Numbers are model estimates for decision support.</div></div>' +
        '<div class="grid g4" id="kpis">' + [1, 2, 3, 4].map(() => '<div class="card kpi">' + A.loading("") + "</div>").join("") + "</div>" +
        '<div class="grid g2"><div class="card" id="dWx">' + A.loading("Weather…") + '</div><div class="card" id="dMk">' + A.loading("Market…") + "</div></div>" +
        '<div class="grid g2"><div class="card" id="dRec">' + A.loading("Recommendation…") + '</div><div class="card"><h3>Quick actions</h3><div style="display:flex;gap:8px;flex-wrap:wrap" id="dAct"></div><h3 style="margin-top:16px">Recent reports</h3><div id="dHist"></div></div></div>';
      $("dAct").innerHTML = [["disease", "🍃 Check a leaf"], ["weather", "⛅ Weather alerts"], ["soil", "🧪 Upload soil report"], ["market", "📈 Check prices"], ["profit", "🧮 Calculate profit"], ["assistant", "🤖 Ask assistant"]].map(([v, l]) => '<button class="btn alt sm" data-go="' + v + '">' + l + "</button>").join("");
      el.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => A.go(b.dataset.go)));
      const h = A.history.list().slice(0, 5);
      $("dHist").innerHTML = h.length ? h.map((x) => '<div style="margin:6px 0;font-size:14px"><b>' + esc(x.title) + '</b><div class="sub">' + esc(new Date(x.ts).toLocaleString()) + " · " + esc(x.summary || "") + "</div></div>").join("") : '<div class="sub">Nothing saved yet - your disease checks, soil reports and calculations will appear here.</div>';
      const [an, wx, ov, rec] = await Promise.allSettled([post("/api/analyze", farmBody(f)), A.api("/api/weather/" + encodeURIComponent(f.district)), A.api("/api/intel/overview"), post("/api/recommend", farmBody(f))]);
      const fail = (e) => '<div class="sub">' + esc(e.reason && e.reason.message) + "</div>";
      if (an.status === "fulfilled") {
        const a = an.value, R = a.profit.recommended;
        $("kpis").innerHTML =
          '<div class="card kpi"><h3>Expected profit</h3><div class="big">' + inr(R.p50) + '</div><div class="sub">likely ' + inr(R.p10) + " to " + inr(R.p90) + "</div></div>" +
          '<div class="card kpi"><h3>Crop-loss risk</h3><div class="big" style="color:' + ["#2e7d32", "#ef8f00", "#c62828"][a.risk.level] + '">' + esc(a.risk.level_text) + " · " + Math.round(a.risk.probability * 100) + '%</div><div class="bar"><i style="width:' + a.risk.probability * 100 + "%;background:" + ["#2e7d32", "#ef8f00", "#c62828"][a.risk.level] + '"></i></div></div>' +
          '<div class="card kpi"><h3>Expected yield</h3><div class="big">' + a.yield_forecast.p50.toFixed(1) + '</div><div class="sub">quintal/acre (' + a.yield_forecast.p10.toFixed(1) + " - " + a.yield_forecast.p90.toFixed(1) + ")</div></div>" +
          '<div class="card kpi"><h3>Selling advice</h3><div style="font-size:15px;font-weight:600">' + esc(a.sell.text) + '</div><button class="btn alt sm" id="dSave" style="margin-top:8px">Save snapshot</button></div>';
        $("dSave").onclick = () => { A.history.add({ type: "analysis", title: "Farm snapshot - " + a.crop_name, summary: a.summary, data: A.compactAnalysis(a), farm: f }); A.toast("Saved to Reports & History"); };
      } else $("kpis").innerHTML = '<div class="card" style="grid-column:1/-1">' + fail(an) + "</div>";
      if (wx.status === "fulfilled") {
        const w = wx.value;
        $("dWx").innerHTML = "<h2>⛅ Next 7 days</h2>" + '<div class="days">' + w.days.slice(0, 7).map((d) => '<div class="day"><b>' + esc(dayLbl(d.date)) + '</b><div class="ic">' + wxIcon(d) + "</div>" + Math.round(d.tmax) + "° / " + Math.round(d.tmin) + '°<div class="sub">' + d.rain + " mm</div></div>").join("") + "</div>" +
          '<h3 style="margin-top:12px">Alerts</h3>' + alertsHtml(w.alerts, 3) + '<div class="sub">Source: ' + esc(w.source) + '</div><button class="btn alt sm" data-go="weather">Full forecast →</button>';
      } else $("dWx").innerHTML = "<h2>⛅ Weather</h2>" + fail(wx);
      if (ov.status === "fulfilled") {
        const rows = ov.value.rows, mine = rows.find((r) => r.crop === f.crop), up = rows.slice(0, 3), dn = rows.slice(-3).reverse();
        const line = (r) => "<tr><td>" + esc(r.name[A.lang()] || r.name.en) + '</td><td class="n">' + inr(r.price) + '</td><td class="n" style="color:' + (r.fc_4w_pct >= 0 ? "#2e7d32" : "#c62828") + '">' + (r.fc_4w_pct > 0 ? "+" : "") + r.fc_4w_pct + "%</td></tr>";
        $("dMk").innerHTML = "<h2>📈 Market</h2>" + (mine ? '<div class="note"><b>' + esc(A.cropName(f.crop)) + ":</b> " + inr(mine.price) + " per quintal now, expected " + (mine.fc_4w_pct > 0 ? "+" : "") + mine.fc_4w_pct + "% in 4 weeks</div>" : "") +
          '<table class="tbl"><tr><th>Likely to rise</th><th class="n">Price/q</th><th class="n">4 wk</th></tr>' + up.map(line).join("") + '<tr><th>Likely to fall</th><th></th><th></th></tr>' + dn.map(line).join("") + '</table><div class="sub">' + esc(ov.value.note) + '</div><button class="btn alt sm" data-go="market">Market intelligence →</button>';
      } else $("dMk").innerHTML = "<h2>📈 Market</h2>" + fail(ov);
      if (rec.status === "fulfilled") {
        $("dRec").innerHTML = "<h2>🌱 Best crops for your land now</h2>" + '<table class="tbl"><tr><th>Crop</th><th class="n">Median profit</th><th>Risk</th></tr>' + rec.value.rows.slice(0, 4).map((r, i) => "<tr><td>" + (i === 0 ? "🏆 " : "") + esc(r.name) + '</td><td class="n">' + inr(r.p50) + "</td><td>" + A.pill(r.risk < 0.2 ? "green" : r.risk < 0.4 ? "amber" : "red", Math.round(r.risk * 100) + "%") + "</td></tr>").join("") + '</table><div class="sub">Quick estimate assuming average soil. For a precise answer use your soil lab report.</div><button class="btn alt sm" data-go="crop">Crop recommendation →</button> <button class="btn alt sm" data-go="soil">Use soil report →</button>';
      } else $("dRec").innerHTML = "<h2>🌱 Crops</h2>" + fail(rec);
      el.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => A.go(b.dataset.go)));
    },
  });

  /* ================= Disease Detection ================= */
  A.register("disease", {
    mount(el) {
      const f = A.farm(); let IMG = null;
      el.innerHTML = '<div class="side2"><div class="card f"><h2>🍃 Check a leaf</h2><div class="sub">Upload or take a clear, close photo of one affected leaf in good light.</div>' +
        '<label>Crop</label><select id="dsCrop">' + A.cropOptions(f.crop) + '</select><label>Leaf photo</label><div class="drop" id="dsDrop"><div>📷 Tap to take or choose a photo</div><img id="dsPrev" class="hide" alt=""><input type="file" id="dsFile" accept="image/*" capture="environment" class="hide"></div>' +
        '<div class="sub" style="margin-top:8px">Using: ' + esc(f.district) + ", " + f.area + " acres, " + (f.irrigated ? "irrigated" : "rain-fed") + '</div><button class="btn w" id="dsGo">Analyse leaf</button></div><div id="dsOut"><div class="card"><div class="sub">Results appear here: disease name, severity, what to do, and whether treating it pays off.</div></div></div></div>';
      $("dsDrop").onclick = () => $("dsFile").click();
      $("dsFile").onchange = (e) => { const file = e.target.files[0]; if (file) resizeImage(file, (d) => { IMG = d; $("dsPrev").src = d; $("dsPrev").classList.remove("hide"); }); };
      $("dsGo").onclick = async () => {
        if (!IMG) { $("dsOut").innerHTML = '<div class="note warn">Please add a leaf photo first.</div>'; return; }
        const crop = $("dsCrop").value; $("dsGo").disabled = true; $("dsOut").innerHTML = A.loading("Analysing the leaf…");
        try {
          const a = await post("/api/analyze", farmBody(Object.assign({}, f, { crop }), { image_b64: IMG }));
          const d = a.disease, R = a.profit.recommended;
          let body;
          if (!d || d.error) body = '<div class="note warn">' + (d && d.error === "no_leaf" ? "We could not find a leaf in this photo. Try a closer, well-lit picture on a plain background." : "The image could not be read. Please try another photo.") + "</div>";
          else {
            const cnn = d.mode === "cnn";
            body = '<div class="card"><h3>Result</h3><div style="font-size:22px;font-weight:700">' + esc(d.name) + '</div><div class="bar"><i style="width:' + Math.round(d.severity * 100) + "%;background:" + sev(d.severity) + '"></i></div><div class="sub">' + Math.round(d.severity * 100) + "% of the visible leaf area affected · method: " + (cnn ? "trained CNN model" : "colour analysis (demo - not a diagnosis)") + "</div>" +
              (d.crop_mismatch ? '<div class="note warn">The model recognised a different crop than the one selected - check your selection.</div>' : "") +
              '<div class="note"><b>What to do:</b> ' + esc(d.action) + "</div>" + (cnn ? "" : '<div class="note warn">Without a trained model this tool measures visible damage only. Confirm the cause with your KVK / agriculture officer before spraying.</div>') + "</div>";
            body += '<div class="grid g2"><div class="card"><h3>Does treatment pay off?</h3><div style="font-weight:700;font-size:17px">' + esc(a.profit.treat_text || "") + '</div><table class="tbl"><tr><th></th><th class="n">Median profit</th><th class="n">Worst case</th></tr><tr><td>Without treatment</td><td class="n">' + inr(a.profit.no_treatment.p50) + '</td><td class="n">' + inr(a.profit.no_treatment.p10) + "</td></tr><tr><td>With treatment</td><td class=\"n\">" + inr(a.profit.with_treatment.p50) + '</td><td class="n">' + inr(a.profit.with_treatment.p10) + '</td></tr></table></div><div class="card"><h3>Crop-loss risk</h3><div style="font-size:22px;font-weight:700;color:' + ["#2e7d32", "#ef8f00", "#c62828"][a.risk.level] + '">' + esc(a.risk.level_text) + " · " + Math.round(a.risk.probability * 100) + "%</div><div class=\"sub\">Disease raises this risk; weather also counts.</div></div></div>";
            A.history.add({ type: "disease", title: "Leaf check - " + a.crop_name, summary: d.name + " (" + Math.round(d.severity * 100) + "% severity)", data: A.compactAnalysis(a), farm: Object.assign({}, f, { crop }) });
          }
          $("dsOut").innerHTML = body + '<div class="card"><button class="btn alt sm" id="dsPdf">⬇ Download report (PDF)</button> <span class="sub">Saved to Reports &amp; History</span></div>';
          $("dsPdf").onclick = async () => { try { A.download(await A.api("/api/farmreport", { method: "POST", body: { analysis: a, farm: Object.assign({}, f, { crop }) }, blob: true }), "AgroGenius_Farm_Report.pdf"); } catch (e) { A.toast(e.message); } };
        } catch (e) { $("dsOut").innerHTML = A.errBox(e); }
        $("dsGo").disabled = false;
      };
    },
  });

  /* ================= Crop Recommendation ================= */
  A.register("crop", {
    mount(el) {
      const f = A.farm();
      el.innerHTML = '<div class="side2"><div class="card f"><h2>🌱 Best crop for your land</h2><div class="sub">Quick estimate from your location, weather and basic soil details. Ranked by risk-adjusted profit.</div>' +
        '<label>Soil pH</label><input id="crPh" type="number" step="0.1" min="4" max="9" value="6.7"><label>Soil nitrogen level</label><select id="crN"><option value="0.25">Low</option><option value="0.5" selected>Medium</option><option value="0.8">High</option></select>' +
        '<div class="sub" style="margin-top:8px">Using: ' + esc(f.district) + ", " + f.area + " acres, " + (f.irrigated ? "irrigated" : "rain-fed") + '</div><button class="btn w" id="crGo">Find best crops</button>' +
        '<div class="note" style="margin-top:14px"><b>Have a soil lab report?</b> Upload it for a much more accurate recommendation with 13 crops, climate, season and soil type.<br><button class="btn alt sm" id="crSoil" style="margin-top:8px">Use my soil report →</button></div></div><div id="crOut"></div></div>';
      $("crSoil").onclick = () => A.go("soil");
      const run = async () => {
        $("crGo").disabled = true; $("crOut").innerHTML = A.loading("Comparing crops…");
        try {
          const b = farmBody(f, { soil_ph: parseFloat($("crPh").value) || 6.7, soil_n: parseFloat($("crN").value) });
          const r = await post("/api/recommend", b);
          const rows = r.rows;
          $("crOut").innerHTML = '<div class="card"><h2>Ranking for ' + esc(f.district) + '</h2><table class="tbl"><tr><th>#</th><th>Crop</th><th>Risk</th><th class="n">Median profit</th><th class="n">Worst case</th><th class="n">Chance of loss</th></tr>' +
            rows.map((x, i) => "<tr><td>" + (i + 1) + "</td><td>" + (i === 0 ? "🏆 " : "") + esc(x.name) + "</td><td>" + A.pill(x.risk < 0.2 ? "green" : x.risk < 0.4 ? "amber" : "red", Math.round(x.risk * 100) + "%") + '</td><td class="n">' + inr(x.p50) + '</td><td class="n">' + inr(x.p10) + '</td><td class="n">' + Math.round(x.prob_loss * 100) + "%</td></tr>").join("") + '</table></div><div class="card"><h3>Median profit (₹) for ' + f.area + ' acres</h3><canvas class="cv" id="crCv"></canvas></div><div class="sub">Assumes average soil and standard fertiliser use; costs and prices are indicative. Median = the middle outcome; worst case = 1 in 10 chance of doing worse.</div>';
          A.charts.bars($("crCv"), { labels: rows.map((x) => x.name.split(" (")[0]), series: [{ name: "Median", data: rows.map((x) => Math.round(x.p50)), color: "#2e7d32" }, { name: "Worst case", data: rows.map((x) => Math.round(x.p10)), color: "#ef8f00" }], yFmt: (v) => "₹" + Math.round(v / 1000) + "k" });
          A.history.add({ type: "crop", title: "Crop recommendation - " + f.district, summary: "Top: " + rows.slice(0, 3).map((x) => x.name.split(" (")[0]).join(", "), data: { rows: rows.slice(0, 6) }, farm: f });
        } catch (e) { $("crOut").innerHTML = A.errBox(e); }
        $("crGo").disabled = false;
      };
      $("crGo").onclick = run; run();
    },
  });

  /* ================= Weather Forecast ================= */
  let wxData = null;
  function drawWx() {
    if (!wxData) return;
    const d = wxData.days, lab = d.map((x) => dayLbl(x.date));
    A.charts.line($("wxT"), { labels: lab, series: [{ data: d.map((x) => x.tmax), color: "#c62828", name: "Max °C" }, { data: d.map((x) => x.tmin), color: "#1565c0", name: "Min °C" }], yFmt: (v) => Math.round(v) + "°", legend: [{ name: "Max °C", color: "#c62828" }, { name: "Min °C", color: "#1565c0" }] });
    A.charts.bars($("wxR"), { labels: lab, series: [{ name: "Rain mm", data: d.map((x) => x.rain), color: "#1565c0" }], yFmt: (v) => Math.round(v) + "mm", legend: false });
  }
  A.register("weather", {
    redraw: drawWx,
    async mount(el) {
      const f = A.farm(); let dist = f.district;
      el.innerHTML = '<div class="card f" style="display:flex;gap:12px;align-items:end;flex-wrap:wrap"><div style="min-width:220px"><label>District</label><select id="wxD">' + A.districtOptions(dist) + '</select></div><div class="sub" id="wxSrc"></div></div><div id="wxOut">' + A.loading("Loading forecast…") + "</div>";
      const load = async () => {
        $("wxOut").innerHTML = A.loading("Loading forecast…");
        try {
          const w = await A.api("/api/weather/" + encodeURIComponent(dist)); wxData = w;
          const s = w.summary, live = w.source.indexOf("live") >= 0;
          $("wxSrc").innerHTML = A.pill(live ? "green" : "amber", live ? "Live forecast" : "Simulated (offline)") + " " + esc(w.source);
          $("wxOut").innerHTML = (live ? "" : '<div class="note warn">Live weather could not be loaded, so this is a <b>simulated</b> forecast from typical climate. Connect to the internet for the real forecast.</div>') +
            '<div class="grid g4"><div class="card kpi"><h3>Avg max / min</h3><div class="big">' + s.avg_tmax + "° / " + s.avg_tmin + '°</div></div><div class="card kpi"><h3>Rain in 14 days</h3><div class="big">' + s.total_rain + ' mm</div><div class="sub">' + s.rainy_days + ' rainy days</div></div><div class="card kpi"><h3>Strongest wind</h3><div class="big">' + s.max_wind + ' km/h</div></div><div class="card kpi"><h3>Best spraying day</h3><div style="font-weight:700;font-size:17px">' + (w.spray.date ? esc(dayLbl(w.spray.date)) : "None soon") + '</div><div class="sub">' + esc(w.spray.reason) + "</div></div></div>" +
            '<div class="card"><h2>⚠ Alerts</h2>' + alertsHtml(w.alerts) + '<div class="sub">Alerts use generic thresholds (heat ≥35 °C, heavy rain ≥64.5 mm, wind ≥40 km/h, 7+ dry days, humid spells). They are guidance, not official warnings - follow IMD / district warnings.</div></div>' +
            '<div class="card"><h2>14-day forecast</h2><div class="days">' + w.days.map((d) => '<div class="day"><b>' + esc(dayLbl(d.date)) + '</b><div class="ic">' + wxIcon(d) + "</div>" + Math.round(d.tmax) + "° / " + Math.round(d.tmin) + '°<div class="sub">' + d.rain + " mm · " + d.pop + '%</div><div class="sub">💨 ' + Math.round(d.wind) + " · 💧" + d.rh + "%</div></div>").join("") + '</div></div><div class="grid g2"><div class="card"><h3>Temperature</h3><canvas class="cv" id="wxT"></canvas></div><div class="card"><h3>Rainfall (mm per day)</h3><canvas class="cv" id="wxR"></canvas></div></div>';
          drawWx();
        } catch (e) { $("wxOut").innerHTML = A.errBox(e); }
      };
      $("wxD").onchange = () => { dist = $("wxD").value; load(); };
      load();
    },
  });
})();
