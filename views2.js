/* Views 2: Market Intelligence, Profit Calculator, AI Assistant, Farmer Marketplace, Reports & History */
(function () {
  "use strict";
  const A = window.AGRO, $ = A.$, esc = A.esc, inr = A.inr;
  const post = (path, body, headers) => A.api(path, { method: "POST", body, headers });
  const arrow = (p) => (p >= 3 ? '<span style="color:#2e7d32">▲</span>' : p <= -3 ? '<span style="color:#c62828">▼</span>' : "▬");
  const pct = (p) => (p > 0 ? "+" : "") + p + "%";

  /* ================= Market Intelligence ================= */
  let mk = null, mkFlash = null;
  function drawMk() { if (mk && $("mkCv")) A.priceChart($("mkCv"), mk.detail, mk.harvest, mk.best); }
  A.register("market", {
    redraw: drawMk,
    async mount(el) {
      const f = A.farm(); let sel = f.crop;
      el.innerHTML = '<div class="grid g2" style="grid-template-columns:minmax(340px,5fr) 7fr"><div class="card"><h2>📊 All crops</h2><div id="mkTbl">' + A.loading("") + '</div></div><div id="mkDet">' + A.loading("") + '</div></div><div class="card" id="mkImp"></div>';
      const showDetail = async () => {
        $("mkDet").innerHTML = A.loading("Loading " + A.cropName(sel) + "…");
        try {
          const d = await A.api("/api/intel/" + sel), s = d.stats, sl = d.sell;
          const harvest = sl.action === "hold" ? sl.best_week - sl.wait_weeks : sl.best_week;
          mk = { detail: d, harvest, best: sl.best_week };
          const adv = sl.action === "hold" ? "Hold for about <b>" + sl.wait_weeks + " week(s)</b> after harvest - expected gain about <b>₹" + Math.round(sl.gain_per_quintal) + " per quintal</b> after storage loss." : "<b>Sell at harvest.</b> No clearly better price is expected within this crop's storage window.";
          $("mkDet").innerHTML = '<div class="card"><h2>' + esc(d.name[A.lang()] || d.name.en) + ' <span class="sub">price outlook · ' + A.pill(d.source === "synthetic" ? "amber" : "green", d.source === "synthetic" ? "synthetic series" : "real mandi data") + '</span></h2><canvas class="cv" id="mkCv"></canvas><div class="sub">Grey = last 26 weeks · green = forecast with 80% range · blue line = expected harvest · orange = best selling week</div></div>' +
            '<div class="grid g4"><div class="card kpi"><h3>Price now</h3><div class="big">' + inr(s.now) + '</div><div class="sub">per quintal · ' + pct(s.chg_4w_pct) + ' vs 4 wks ago</div></div><div class="card kpi"><h3>Next 4 weeks</h3><div class="big">' + arrow(s.fc_4w_pct) + " " + pct(s.fc_4w_pct) + '</div><div class="sub">12 weeks: ' + pct(s.fc_12w_pct) + '</div></div><div class="card kpi"><h3>52-week range</h3><div class="big" style="font-size:19px">' + inr(s.low_52w) + " - " + inr(s.high_52w) + '</div><div class="sub">average ' + inr(s.avg_52w) + " · now at " + s.percentile_52w + 'th percentile</div></div><div class="card kpi"><h3>Volatility</h3><div class="big">' + esc(s.volatility) + '</div><div class="sub">how much the price swings</div></div></div>' +
            '<div class="card"><h3>Selling advice (at expected harvest)</h3>' + adv + '<div class="sub" style="margin-top:6px">' + esc(d.msp_note) + "</div></div>";
          drawMk();
        } catch (e) { $("mkDet").innerHTML = A.errBox(e); }
      };
      try {
        const ov = await A.api("/api/intel/overview");
        $("mkTbl").innerHTML = '<table class="tbl"><tr><th>Crop</th><th class="n">₹/q</th><th class="n">4 wk</th><th>Trend</th><th>Swing</th></tr>' + ov.rows.map((r) => '<tr class="click' + (r.crop === sel ? " sel" : "") + '" data-c="' + r.crop + '"><td>' + esc(r.name[A.lang()] || r.name.en) + '</td><td class="n">' + inr(r.price) + '</td><td class="n">' + pct(r.fc_4w_pct) + "</td><td>" + arrow(r.fc_4w_pct) + "</td><td>" + esc(r.volatility) + "</td></tr>").join("") + '</table><div class="sub">' + esc(ov.note) + "</div>";
        $("mkTbl").querySelectorAll("tr.click").forEach((tr) => (tr.onclick = () => { sel = tr.dataset.c; $("mkTbl").querySelectorAll("tr").forEach((x) => x.classList.toggle("sel", x === tr)); showDetail(); }));
      } catch (e) { $("mkTbl").innerHTML = A.errBox(e); }
      showDetail();
      $("mkImp").innerHTML = '<h2>📥 Use real mandi prices</h2><div class="sub">Download price history from Agmarknet (agmarknet.gov.in / data.gov.in) as CSV with the columns <b>date</b> and <b>modal_price</b> (₹ per quintal), at least 5 months and 30 rows. The forecast then uses real data. Stored on this server only.</div><div class="f"><div class="row"><div><label>Crop</label><select id="imC">' + A.cropOptions(sel) + '</select></div><div><label>CSV file</label><input type="file" id="imF" accept=".csv,text/csv"></div></div></div><button class="btn sm" id="imGo" style="margin-top:10px">Import prices</button><div id="imOut"></div>';
      if (mkFlash) { $("imOut").innerHTML = mkFlash; mkFlash = null; }
      $("imGo").onclick = () => {
        const file = $("imF").files[0]; if (!file) { $("imOut").innerHTML = '<div class="note warn">Choose a CSV file first.</div>'; return; }
        const rd = new FileReader();
        rd.onload = async () => {
          try { const r = await post("/api/intel/import", { crop: $("imC").value, csv_text: String(rd.result) }); mkFlash = '<div class="note">✅ Imported <b>' + r.rows + "</b> rows (" + esc(r.first) + " to " + esc(r.last) + ")" + (r.dropped_outliers ? ", ignored " + r.dropped_outliers + " implausible rows" : "") + ". Forecasts for " + esc(A.cropName($("imC").value)) + " now use your real data.</div>"; A.refresh(); }
          catch (e) { $("imOut").innerHTML = A.errBox(e); }
        };
        rd.readAsText(file);
      };
    },
  });

  /* ================= Profit Calculator ================= */
  const COSTS = [["seed", "Seed / seedlings"], ["fertilizer", "Fertiliser & manure"], ["pesticide", "Pesticides"], ["labour", "Labour"], ["irrigation", "Irrigation / power"], ["machinery", "Machinery / transport"], ["other", "Other"]];
  A.register("profit", {
    async mount(el) {
      const f = A.farm(); let timer = null, last = null, defaults = null;
      el.innerHTML = '<div class="side2"><div class="card f"><h2>🧮 Investment &amp; profit</h2><label>Crop</label><select id="pcCrop">' + A.cropOptions(f.crop) + '</select><div class="row"><div><label>District</label><select id="pcDist">' + A.districtOptions(f.district) + '</select></div><div><label>Area (acres)</label><input id="pcArea" type="number" min="0.1" step="0.1" value="' + esc(f.area) + '"></div></div>' +
        '<button class="btn alt sm" id="pcLoad" style="margin-top:10px">↻ Load model estimates</button><div id="pcHelp" class="sub"></div><h3 style="margin-top:14px">Cost per acre (₹)</h3>' + COSTS.map(([k, l]) => "<label>" + l + '</label><input type="number" min="0" data-c="' + k + '" class="pc">').join("") +
        '<h3 style="margin-top:14px">Harvest</h3><label>Expected yield (quintal per acre)</label><input type="number" min="0" step="0.1" id="pcY" class="pc"><div id="pcYh" class="sub"></div><label>Selling price (₹ per quintal)</label><input type="number" min="0" id="pcP" class="pc"><div id="pcPh" class="sub"></div><label>Other income (₹, e.g. by-products)</label><input type="number" min="0" id="pcO" class="pc" value="0">' +
        '<h3 style="margin-top:14px">Loan (optional)</h3><div class="row"><div><label>Amount ₹</label><input type="number" min="0" id="pcL" class="pc" value="0"></div><div><label>Rate %/yr</label><input type="number" min="0" step="0.1" id="pcR" class="pc" value="7"></div><div><label>Months</label><input type="number" min="0" id="pcM" class="pc" value="6"></div></div></div><div id="pcOut">' + A.loading("Loading estimates…") + "</div></div>";
      const val = (id) => parseFloat($(id).value) || 0;
      const body = () => ({ area: val("pcArea"), costs_per_acre: Object.fromEntries([...el.querySelectorAll("[data-c]")].map((x) => [x.dataset.c, parseFloat(x.value) || 0])), yield_per_acre: val("pcY"), price_per_q: val("pcP"), other_income: val("pcO"), loan_amount: val("pcL"), loan_rate: val("pcR"), loan_months: val("pcM") });
      const calc = async () => {
        try {
          const r = await post("/api/profit/calc", body()); last = r;
          const c = r.net_profit >= 0 ? "#2e7d32" : "#c62828", maxc = Math.max(1, ...Object.values(r.cost_lines));
          const cell = (v) => '<td class="n" style="background:' + (v >= 0 ? "rgba(46,125,50," + Math.min(0.45, v / (Math.abs(r.net_profit) * 2 + 1) * 0.5 + 0.08) + ")" : "rgba(198,40,40,.28)") + '">' + inr(v) + "</td>";
          $("pcOut").innerHTML = '<div class="grid g3"><div class="card kpi"><h3>Net profit</h3><div class="big" style="color:' + c + '">' + inr(r.net_profit) + '</div><div class="sub">' + inr(r.profit_per_acre) + ' per acre · ROI ' + r.roi_pct + '%</div></div><div class="card kpi"><h3>Total investment</h3><div class="big">' + inr(r.total_cost) + '</div><div class="sub">cost ' + inr(r.investment) + " + finance " + inr(r.finance_cost) + '</div></div><div class="card kpi"><h3>Revenue</h3><div class="big">' + inr(r.revenue) + '</div><div class="sub">' + r.quantity_q + ' quintals · margin ' + r.margin_pct + '%</div></div></div>' +
            '<div class="note ' + (r.net_profit < 0 ? "err" : r.roi_pct < 15 ? "warn" : "") + '"><b>' + esc(r.verdict) + '</b></div><div class="grid g2"><div class="card kpi"><h3>Break-even price</h3><div class="big">' + (r.break_even_price == null ? "-" : inr(r.break_even_price)) + '</div><div class="sub">per quintal - below this you lose money</div></div><div class="card kpi"><h3>Break-even yield</h3><div class="big">' + (r.break_even_yield == null ? "-" : r.break_even_yield + " q") + '</div><div class="sub">per acre at your selling price</div></div></div>' +
            '<div class="card"><h3>Where the money goes</h3>' + Object.entries(r.cost_lines).map(([k, v]) => '<div style="display:flex;gap:8px;align-items:center;font-size:13px;margin:4px 0"><span style="width:120px">' + esc((COSTS.find((x) => x[0] === k) || [0, k])[1]) + '</span><div class="bar" style="flex:1;margin:0"><i style="width:' + v / maxc * 100 + '%;background:var(--mg)"></i></div><b>' + inr(v) + "</b></div>").join("") + '</div><div class="card"><h3>What if price or yield change? (net profit)</h3><div style="overflow-x:auto"><table class="tbl"><tr><th>Yield ↓ / Price →</th>' + r.price_axis.map((p) => '<th class="n">' + pct(p) + "</th>").join("") + "</tr>" + r.sensitivity.map((row) => "<tr><td><b>" + pct(row.yield_change) + "</b></td>" + row.profit.map(cell).join("") + "</tr>").join("") + '</table></div></div><div class="card"><button class="btn alt sm" id="pcSave">💾 Save this calculation</button></div>';
          $("pcSave").onclick = () => { A.history.add({ type: "profit", title: "Profit calculation - " + A.cropName($("pcCrop").value), summary: "Net " + inr(r.net_profit) + ", ROI " + r.roi_pct + "% on " + val("pcArea") + " acres", data: { inputs: body(), result: r }, farm: { crop: $("pcCrop").value, district: $("pcDist").value, area: val("pcArea") } }); A.toast("Saved to Reports & History"); };
        } catch (e) { $("pcOut").innerHTML = A.errBox(e); }
      };
      const later = () => { clearTimeout(timer); timer = setTimeout(calc, 350); };
      const load = async () => {
        $("pcOut").innerHTML = A.loading("Loading estimates…");
        try {
          const d = await A.api("/api/profit/defaults?crop=" + $("pcCrop").value + "&district=" + encodeURIComponent($("pcDist").value) + "&area=" + val("pcArea") + "&irrigated=" + (f.irrigated ? 1 : 0)); defaults = d;
          el.querySelectorAll("[data-c]").forEach((x) => (x.value = d.costs_per_acre[x.dataset.c]));
          $("pcY").value = d.yield_per_acre.p50; $("pcP").value = d.price.at_harvest;
          $("pcYh").innerHTML = "Model range: " + [["p10", "low"], ["p50", "expected"], ["p90", "high"]].map(([k, l]) => '<a href="#" data-y="' + d.yield_per_acre[k] + '">' + d.yield_per_acre[k] + " (" + l + ")</a>").join(" · ");
          $("pcPh").innerHTML = "Price now " + inr(d.price.now) + ", at harvest " + inr(d.price.at_harvest) + " (range " + inr(d.price.lo) + "-" + inr(d.price.hi) + ") · " + d.price.source;
          $("pcHelp").innerHTML = esc(d.notes[0]);
          el.querySelectorAll("[data-y]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); $("pcY").value = a.dataset.y; later(); }));
          calc();
        } catch (e) { $("pcOut").innerHTML = A.errBox(e); }
      };
      el.querySelectorAll(".pc").forEach((x) => (x.oninput = later));
      $("pcLoad").onclick = load; $("pcCrop").onchange = load; $("pcDist").onchange = load; $("pcArea").onchange = later;
      load();
    },
  });

  /* ================= AI Farming Assistant ================= */
  const CHIPS = {
    en: ["Will it rain this week?", "When should I spray?", "What is the price of tomato?", "Which crop should I grow?", "Tell me about PM-KISAN and crop insurance"],
    kn: ["ಈ ವಾರ ಮಳೆ ಬರುತ್ತದೆಯೇ?", "ಟೊಮೇಟೊ ಬೆಲೆ ಎಷ್ಟು?", "ಯಾವ ಬೆಳೆ ಬೆಳೆಯಲಿ?", "ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು ಯಾವುವು?"],
    hi: ["इस हफ़्ते बारिश होगी?", "टमाटर का भाव क्या है?", "कौन सी फसल उगाएं?", "सरकारी योजनाएँ बताइए"],
  };
  const VOICE = { en: "en-IN", kn: "kn-IN", hi: "hi-IN" };
  let chatLog = [];
  A.register("assistant", {
    mount(el) {
      const f = A.farm(), lang = A.lang(), SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      el.innerHTML = '<div class="card chat"><div class="msgs" id="asMsgs"></div><div class="chips" id="asChips"></div><div class="inbar"><input class="inp" id="asIn" placeholder="' + (lang === "kn" ? "ನಿಮ್ಮ ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ…" : lang === "hi" ? "अपना सवाल लिखें…" : "Ask about weather, prices, crops, disease, soil, schemes…") + '" maxlength="400">' + (SR ? '<button class="btn alt" id="asMic" title="Speak">🎤</button>' : "") + '<button class="btn" id="asSend">Send</button></div><div class="sub" style="margin-top:6px">Answers use your farm (' + esc(f.district) + ", " + esc(A.cropName(f.crop)) + ") and live weather/price data. General guidance only - confirm pesticide and fertiliser decisions with your KVK / agriculture officer.</div></div>";
      const box = $("asMsgs");
      const bubble = (m) => {
        const d = document.createElement("div"); d.className = "msg " + (m.who === "me" ? "me" : "bot"); d.textContent = m.text;
        if (m.who === "bot" && !m.typing) {
          const acts = document.createElement("div"); acts.className = "acts";
          (m.actions || []).forEach((a) => { const b = document.createElement("button"); b.className = "btn alt sm"; b.textContent = a.label; b.onclick = () => A.go(a.view); acts.appendChild(b); });
          if ("speechSynthesis" in window) { const s = document.createElement("button"); s.className = "btn alt sm"; s.textContent = "🔊"; s.title = "Read aloud"; s.onclick = () => { speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(m.text); u.lang = VOICE[lang]; speechSynthesis.speak(u); }; acts.appendChild(s); }
          d.appendChild(acts);
        }
        box.appendChild(d); box.scrollTop = box.scrollHeight;
      };
      chatLog.forEach(bubble);
      if (!chatLog.length) { const g = { who: "bot", text: { en: "Hello! Ask me anything about your farm - weather, spraying time, prices, when to sell, which crop to grow, disease, soil, irrigation, profit or government schemes.", kn: "ನಮಸ್ಕಾರ! ಹವಾಮಾನ, ಬೆಲೆ, ಬೆಳೆ, ರೋಗ, ಮಣ್ಣು, ಯೋಜನೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ.", hi: "नमस्ते! मौसम, भाव, फसल, रोग, मिट्टी या योजनाओं के बारे में पूछें।" }[lang] }; chatLog.push(g); bubble(g); }
      $("asChips").innerHTML = CHIPS[lang].map((c) => "<button>" + esc(c) + "</button>").join("");
      const send = async (text) => {
        text = (text || "").trim(); if (!text) return;
        $("asIn").value = ""; const me = { who: "me", text }; chatLog.push(me); bubble(me);
        const typing = { who: "bot", text: "…", typing: true }; bubble(typing); const node = box.lastChild;
        try {
          const r = await post("/api/assistant", { message: text, lang, district: f.district, crop: f.crop, area: f.area });
          node.remove(); const m = { who: "bot", text: r.reply, actions: r.actions }; chatLog.push(m); bubble(m);
        } catch (e) { node.remove(); const m = { who: "bot", text: "Sorry - " + e.message }; chatLog.push(m); bubble(m); }
        chatLog = chatLog.slice(-40);
      };
      $("asSend").onclick = () => send($("asIn").value);
      $("asIn").onkeydown = (e) => { if (e.key === "Enter") send($("asIn").value); };
      $("asChips").querySelectorAll("button").forEach((b) => (b.onclick = () => send(b.textContent)));
      if (SR) {
        $("asMic").onclick = () => { const r = new SR(); r.lang = VOICE[lang]; r.onresult = (ev) => { $("asIn").value = ev.results[0][0].transcript; send($("asIn").value); }; r.onerror = () => A.toast("Could not hear you - try again or type."); r.start(); A.toast("Listening…"); };
      }
    },
  });

  /* ================= Farmer Marketplace ================= */
  const myList = () => A.store.get("mylistings", []);
  A.register("marketplace", {
    mount(el) {
      const f = A.farm(); let tab = "browse";
      const shell = () => {
        el.innerHTML = '<div class="note warn"><b>Stay safe:</b> meet or verify buyers/sellers before any deal, never pay in advance, and keep payments traceable. Phone numbers are never shown publicly - interested people send an inquiry and the owner calls back. Listings marked DEMO are examples.</div><div class="tabs">' +
          [["browse", "🔎 Browse"], ["post", "➕ Post a listing"], ["mine", "📋 My listings"]].map(([k, l]) => '<button data-t="' + k + '" class="' + (tab === k ? "on" : "") + '">' + l + "</button>").join("") + '</div><div id="mpBody"></div>';
        el.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => { tab = b.dataset.t; shell(); }));
        ({ browse, post: postForm, mine })[tab]();
      };
      async function browse() {
        $("mpBody").innerHTML = '<div class="card f"><div class="row"><div><label>I want to see</label><select id="mpK"><option value="">Everything</option><option value="sell">Produce for sale</option><option value="buy">Buyers looking to buy</option></select></div><div><label>Crop</label><select id="mpC"><option value="">All crops</option>' + A.cropOptions("") + '</select></div><div><label>District</label><select id="mpD"><option value="">All districts</option>' + A.districtOptions("") + '</select></div></div></div><div id="mpL">' + A.loading("") + "</div>";
        const load = async () => {
          try {
            const q = new URLSearchParams({ kind: $("mpK").value, crop: $("mpC").value, district: $("mpD").value });
            const r = await A.api("/api/mkt/listings?" + q.toString());
            $("mpL").innerHTML = r.listings.length ? '<div class="grid g3">' + r.listings.map((l) => {
              const vs = l.vs_ref_pct, good = l.kind === "sell" ? vs <= 5 : vs >= -5;
              return '<div class="lst"><div class="hd">' + A.pill(l.kind === "sell" ? "green" : "blue", l.kind === "sell" ? "FOR SALE" : "WANTED") + (l.demo ? A.pill("grey", "DEMO") : "") + "<b>" + esc(l.crop_name[A.lang()] || l.crop_name.en) + '</b></div><div style="font-size:20px;font-weight:700">' + inr(l.price_per_q) + ' <span class="sub">/ quintal</span></div><div class="sub">' + l.quantity_q + " quintals · " + esc(l.district) + (l.village ? ", " + esc(l.village) : "") + "</div>" +
                (l.ref_price ? '<div class="sub">Market reference ' + inr(l.ref_price) + " (" + (vs > 0 ? "+" : "") + vs + '%) <span style="color:' + (good ? "#2e7d32" : "#ef8f00") + '">' + (good ? "● fair" : "● check price") + "</span></div>" : "") + (l.notes ? '<div style="margin:6px 0;font-size:14px">' + esc(l.notes) + "</div>" : "") + '<div class="sub">by ' + esc(l.display_name) + '</div><div id="inq' + l.id + '"><button class="btn alt sm" data-i="' + l.id + '" style="margin-top:8px">✉ Send inquiry</button></div></div>';
            }).join("") + "</div>" : '<div class="card"><div class="sub">No listings match. Try other filters or post your own.</div></div>';
            el.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => inquiryForm(b.dataset.i)));
          } catch (e) { $("mpL").innerHTML = A.errBox(e); }
        };
        ["mpK", "mpC", "mpD"].forEach((id) => ($(id).onchange = load)); load();
      }
      function inquiryForm(id) {
        $("inq" + id).innerHTML = '<div class="f"><label>Your name</label><input id="iqN' + id + '" maxlength="60"><label>Mobile number (shown only to the owner)</label><input id="iqP' + id + '" maxlength="14" inputmode="tel"><label>Message</label><textarea id="iqM' + id + '" rows="2" maxlength="300"></textarea><button class="btn sm" id="iqS' + id + '" style="margin-top:8px">Send</button><div id="iqR' + id + '"></div></div>';
        $("iqS" + id).onclick = async () => {
          try { const r = await post("/api/mkt/listings/" + id + "/inquire", { name: $("iqN" + id).value, phone: $("iqP" + id).value, message: $("iqM" + id).value }); $("iqR" + id).innerHTML = '<div class="note">' + esc(r.note) + "</div>"; $("iqS" + id).disabled = true; }
          catch (e) { $("iqR" + id).innerHTML = A.errBox(e); }
        };
      }
      function postForm() {
        $("mpBody").innerHTML = '<div class="card f" style="max-width:640px"><h2>Post a listing</h2><div class="row"><div><label>I want to</label><select id="pkK"><option value="sell">Sell my produce</option><option value="buy">Buy produce</option></select></div><div><label>Crop</label><select id="pkC">' + A.cropOptions(f.crop) + '</select></div></div><div class="row"><div><label>Quantity (quintals)</label><input id="pkQ" type="number" min="0.1" step="0.1" value="10"></div><div><label>Price (₹ per quintal)</label><input id="pkP" type="number" min="1" value=""></div></div><div class="row"><div><label>District</label><select id="pkD">' + A.districtOptions(f.district) + '</select></div><div><label>Village (optional)</label><input id="pkV" maxlength="60"></div></div><label>Your name (shown on the listing)</label><input id="pkN" maxlength="60" value="' + esc(f.name || "") + '"><label>Details (grade, packing, pickup…)</label><textarea id="pkT" rows="3" maxlength="300"></textarea><button class="btn w" id="pkGo">Publish listing (valid 30 days)</button><div id="pkR"></div></div>';
        $("pkGo").onclick = async () => {
          try {
            const r = await post("/api/mkt/listings", { kind: $("pkK").value, crop: $("pkC").value, quantity_q: parseFloat($("pkQ").value), price_per_q: parseFloat($("pkP").value), district: $("pkD").value, village: $("pkV").value, notes: $("pkT").value, display_name: $("pkN").value });
            const L = myList(); L.unshift({ id: r.listing.id, token: r.owner_token, label: r.listing.crop_name.en + " · " + r.listing.quantity_q + " q · " + r.listing.district, kind: r.listing.kind }); A.store.set("mylistings", L);
            $("pkR").innerHTML = '<div class="note">✅ Published. Open <b>My listings</b> to read inquiries. This device holds the key to manage the listing - don\'t clear browser data if you want to keep access.</div>';
          } catch (e) { $("pkR").innerHTML = A.errBox(e); }
        };
      }
      async function mine() {
        const L = myList();
        $("mpBody").innerHTML = L.length ? '<div id="myL">' + A.loading("") + "</div>" : '<div class="card"><div class="sub">You have not posted anything from this device yet.</div></div>';
        if (!L.length) return;
        const parts = await Promise.all(L.map(async (l) => {
          try { const r = await A.api("/api/mkt/listings/" + l.id + "/inquiries", { headers: { "X-Owner-Token": l.token } }); return { l, inq: r.inquiries }; } catch (e) { return { l, gone: true }; }
        }));
        $("myL").innerHTML = parts.map(({ l, inq, gone }) => '<div class="card"><div class="hd" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' + A.pill(l.kind === "sell" ? "green" : "blue", l.kind === "sell" ? "FOR SALE" : "WANTED") + "<b>" + esc(l.label) + "</b>" + (gone ? A.pill("grey", "expired / removed") : "") + '</div>' +
          (gone ? "" : (inq.length ? '<table class="tbl"><tr><th>Name</th><th>Phone</th><th>Message</th></tr>' + inq.map((q) => "<tr><td>" + esc(q.name) + '</td><td><a href="tel:' + esc(q.phone) + '">' + esc(q.phone) + "</a></td><td>" + esc(q.message) + "</td></tr>").join("") + "</table>" : '<div class="sub">No inquiries yet.</div>')) +
          '<button class="btn danger sm" data-d="' + l.id + '" style="margin-top:8px">Remove listing</button></div>').join("");
        el.querySelectorAll("[data-d]").forEach((b) => (b.onclick = async () => {
          const l = L.find((x) => x.id === b.dataset.d);
          try { await A.api("/api/mkt/listings/" + l.id, { method: "DELETE", headers: { "X-Owner-Token": l.token } }); } catch (e) { /* already gone */ }
          A.store.set("mylistings", myList().filter((x) => x.id !== l.id)); mine();
        }));
      }
      shell();
    },
  });

  /* ================= Reports & History ================= */
  const TYPE = { disease: ["🍃", "Disease check"], crop: ["🌱", "Crop recommendation"], profit: ["🧮", "Profit calculation"], soil: ["🧪", "Soil report"], analysis: ["🏠", "Farm snapshot"] };
  A.register("history", {
    mount(el) {
      let flt = "";
      const draw = () => {
        const all = A.history.list(), list = all.filter((x) => !flt || x.type === flt);
        el.innerHTML = '<div class="card"><h2>🗂️ Reports &amp; history</h2><div class="sub">Saved in this browser only (no login). Soil reports are kept on the server under a private key held by this browser until deleted or 30 days pass.</div><div class="tabs" style="margin-top:10px"><button data-f="" class="' + (flt === "" ? "on" : "") + '">All (' + all.length + ")</button>" + Object.keys(TYPE).map((k) => '<button data-f="' + k + '" class="' + (flt === k ? "on" : "") + '">' + TYPE[k][0] + " " + TYPE[k][1] + "</button>").join("") + "</div>" +
          (list.length ? list.map((x) => '<div class="lst" style="margin-bottom:10px"><div class="hd"><b>' + (TYPE[x.type] ? TYPE[x.type][0] : "📄") + " " + esc(x.title) + '</b><span class="sub">' + esc(new Date(x.ts).toLocaleString()) + '</span></div><div style="font-size:14px">' + esc(x.summary || "") + '</div><div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">' +
            (x.type === "disease" || x.type === "analysis" ? '<button class="btn alt sm" data-p="' + x.id + '">⬇ PDF report</button>' : "") + (x.type === "soil" ? '<button class="btn alt sm" data-s="' + x.id + '">⬇ Soil report PDF</button>' : "") + (x.type === "profit" ? '<button class="btn alt sm" data-v="' + x.id + '">View numbers</button>' : "") + '<button class="btn danger sm" data-x="' + x.id + '">Delete</button></div><div id="hv' + x.id + '"></div></div>').join("") : '<div class="note">Nothing here yet. Run a leaf check, a soil analysis or a profit calculation and it will appear.</div>') +
          (all.length ? '<div style="margin-top:10px;display:flex;gap:8px"><button class="btn alt sm" id="hExp">Export all (JSON)</button><button class="btn danger sm" id="hClr">Clear all</button></div>' : "") + "</div>";
        el.querySelectorAll("[data-f]").forEach((b) => (b.onclick = () => { flt = b.dataset.f; draw(); }));
        el.querySelectorAll("[data-x]").forEach((b) => (b.onclick = () => { A.history.remove(b.dataset.x); draw(); }));
        el.querySelectorAll("[data-p]").forEach((b) => (b.onclick = async () => { const x = all.find((i) => i.id === b.dataset.p); try { A.download(await A.api("/api/farmreport", { method: "POST", body: { analysis: x.data, farm: x.farm || A.farm() }, blob: true }), "AgroGenius_Farm_Report.pdf"); } catch (e) { A.toast(e.message); } }));
        el.querySelectorAll("[data-s]").forEach((b) => (b.onclick = async () => { const x = all.find((i) => i.id === b.dataset.s); try { A.download(await A.api("/api/soil/" + x.soil.id + "/report.pdf", { blob: true, headers: { "X-Report-Token": x.soil.token } }), "AgroGenius_Soil_Report.pdf"); } catch (e) { A.toast("This soil report is no longer on the server (deleted or expired)."); } }));
        el.querySelectorAll("[data-v]").forEach((b) => (b.onclick = () => { const x = all.find((i) => i.id === b.dataset.v), r = x.data.result; $("hv" + x.id).innerHTML = '<table class="tbl" style="margin-top:8px"><tr><td>Investment</td><td class="n">' + inr(r.total_cost) + '</td></tr><tr><td>Revenue</td><td class="n">' + inr(r.revenue) + '</td></tr><tr><td>Net profit</td><td class="n">' + inr(r.net_profit) + '</td></tr><tr><td>Break-even price</td><td class="n">' + inr(r.break_even_price) + "</td></tr></table>"; }));
        if ($("hExp")) $("hExp").onclick = () => A.download(new Blob([JSON.stringify(all, null, 2)], { type: "application/json" }), "agrogenius_history.json");
        if ($("hClr")) $("hClr").onclick = () => { if (confirm("Delete all saved history from this browser?")) { A.history.clear(); draw(); } };
      };
      draw();
    },
  });
})();
