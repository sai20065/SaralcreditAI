"use strict";
(function () {
  var FEE = window.UNLOCK_FEE || 500;
  var FILES = window.FILES || [];
  var TRADES = [
    { k: "all", l: "All trades" },
    { k: "tailoring", l: "Tailoring" },
    { k: "kirana", l: "Kirana" },
    { k: "food", l: "Food" },
    { k: "manuf", l: "Manufacturing" },
    { k: "services", l: "Services" }
  ];
  var TICKETS = [
    { k: "all", l: "Any ticket" },
    { k: "<1L", l: "< ₹1L" },
    { k: "1-10L", l: "₹1L–₹10L" }
  ];
  var state = { trade: "all", ticket: "all", district: "Bengaluru", q: "", sort: false };

  // ---- per-viewer convenience store (safe) ----
  function load(key, def) {
    try { var v = localStorage.getItem(key); return v ? JSON.parse(v) : def; }
    catch (e) { return def; }
  }
  function save(key, val) { try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {} }
  var unlocked = load("scai_unlocked", {});   // {id:true} — browser cache of server grants
  var statuses = load("scai_status", {});      // {id:"sanctioned"|"progress"|"rejected"}

  // A stable per-lender id so the server-side unlock ledger can attribute grants.
  var BANK_ID = load("scai_bank_id", null);
  if (!BANK_ID) {
    BANK_ID = "bank-" + (Math.random().toString(36).slice(2, 10));
    save("scai_bank_id", BANK_ID);
  }

  var $ = function (s) { return document.querySelector(s); };
  function rupee(n) { return "₹" + Number(n).toLocaleString("en-IN"); }
  function icon(name) { return '<i data-lucide="' + name + '"></i>'; }
  function draw() { if (window.lucide) lucide.createIcons(); }

  // ---- filter chips ----
  function chips(el, list, sel, onPick) {
    el.innerHTML = list.map(function (o) {
      return '<button class="chip" data-k="' + o.k + '" aria-pressed="' + (o.k === sel ? "true" : "false") + '">' + o.l + "</button>";
    }).join("");
    el.querySelectorAll(".chip").forEach(function (b) {
      b.addEventListener("click", function () { onPick(b.getAttribute("data-k")); });
    });
  }

  function matches(f) {
    if (state.district !== "all" && f.district !== state.district) return false;
    if (state.trade !== "all" && f.tradeKey !== state.trade) return false;
    if (state.ticket !== "all" && f.ticket !== state.ticket) return false;
    if (state.q) {
      var hay = (f.trade + " " + f.owner + " " + f.area + " " + f.schemes.join(" ")).toLowerCase();
      if (hay.indexOf(state.q.toLowerCase()) === -1) return false;
    }
    return true;
  }

  // the business photo the owner uploaded, or a plain trade placeholder
  var TRADE_ICON = { tailoring: "scissors", kirana: "store", food: "utensils", manuf: "factory", services: "wrench" };
  function ownerImage(f) {
    var img = f.images || {};
    var pic = img.photo
      ? '<img class="fc-photo" src="' + img.photo + '" alt="Photo of ' + escapeHtml(f.owner) + '" loading="lazy">'
      : '<div class="fc-photo fc-none">' + icon(TRADE_ICON[f.tradeKey] || "building-2") + "<span>No photo</span></div>";
    var logo = img.logo ? '<img class="fc-logo" src="' + img.logo + '" alt="">' : '<span class="fc-logo fc-initial">' + escapeHtml((f.owner || "?").charAt(0)) + "</span>";
    return '<div class="fc-media">' + pic + logo + '<div class="fc-owner">' + escapeHtml(f.owner) + "</div></div>";
  }

  // an account owner's figures and numbers are only sent to a lender who has unlocked the file
  function loadFull(id) {
    return fetch("/bankapi/file/" + encodeURIComponent(id) + "?bank_id=" + encodeURIComponent(BANK_ID))
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (res) {
        res.file.full = true;
        FILES = FILES.map(function (x) { return x.id === id ? res.file : x; });
      });
  }

  function loadListings() {
    fetch("/bankapi/listings")
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (res) {
        var mine = res.files || [];
        if (!mine.length) return;
        var ids = mine.map(function (f) { return f.id; });
        FILES = mine.concat(FILES.filter(function (f) { return ids.indexOf(f.id) === -1; }));
        render();
      })
      .catch(function () {});
  }

  function trustRow(f) {
    if (f.account)
      return '<div class="trust"><span class="dot ind"></span>Trust: <b>&nbsp;Indicative</b>&nbsp;&middot; from the owner and their books, not yet verified</div>';
    if (f.trust === "verified")
      return '<div class="trust"><span class="dot"></span>Trust: <b>&nbsp;Verified</b>&nbsp;&middot; all sources reconciled</div>';
    return '<div class="trust"><span class="dot ind"></span>Trust: <b>&nbsp;Indicative</b>&nbsp;&middot; thin bureau file</div>';
  }

  function demandRow(f) {
    var d = f.demand;
    if (!d || !d.label) return "";
    var pos = d.label === "growing" || d.label === "steady" || d.label === "seasonal";
    var ico = d.label === "growing" ? "trending-up" : d.label === "declining" ? "trending-down" : d.label === "volatile" ? "activity" : "minus";
    var cap = d.label.charAt(0).toUpperCase() + d.label.slice(1);
    var mkt = d.market ? ' &middot; <span class="dm-mkt">' + escapeHtml(d.market) + (d.source ? " (" + d.source + ")" : "") + "</span>" : "";
    return '<div class="demand ' + (pos ? "pos" : "warn") + '" title="Market-demand context for valuation — not a credit score">' +
      icon(ico) + "Demand: <b>&nbsp;" + cap + "</b>" + mkt + "</div>";
  }

  function card(f, m) {
    var isOpen = !!unlocked[f.id];
    var st = statuses[f.id];
    var vbadges = f.sources.map(function (s) {
      return '<span class="vb ' + (s.tag === "ind" ? "pend" : "") + '">' + icon(s.tag === "ind" ? "clock" : "check") + s.name.split(" (")[0] + "</span>";
    }).join("");
    var btn;
    if (isOpen) {
      var lbl = st === "sanctioned" ? "Sanctioned" : st === "rejected" ? "Rejected" : st === "progress" ? "In progress" : "Unlocked — view file";
      btn = '<button class="unlock done" data-open="' + f.id + '">' + icon("folder-open") + lbl + "</button>";
    } else {
      btn = '<button class="unlock" data-unlock="' + f.id + '">' + icon("unlock") + "Unlock</button>";
    }
    var matchbar = "";
    if (m) {
      matchbar = '<div class="matchbar' + (m.best ? " best" : "") + '" title="File completeness &amp; verification — NOT a credit score or default probability">' +
        '<span class="match-p">' + (m.best ? icon("sparkles") : "") + m.match_pct + "% file-match</span>" +
        '<span class="match-r">' + (m.reasons || []).slice(0, 3).join(" · ") + "</span></div>";
    }
    return '<article class="filecard">' + ownerImage(f) + matchbar +
      '<div class="fhead"><div><h3 class="ftrade">' + f.trade + '</h3>' +
      '<p class="floc">' + icon("map-pin") + f.area + ", " + f.district + " · " + f.id + "</p></div>" +
      '<div class="need"><div class="n">' + rupee(f.need) + '</div><div class="l">' + f.needLabel + "</div></div></div>" +
      '<div class="badges">' + vbadges + "</div>" +
      trustRow(f) + demandRow(f) +
      '<div class="frow"><span class="expiry">' + icon("timer") + " consent " + f.expiryDays + "d left</span>" + btn + "</div>" +
      "</article>";
  }

  function paint(list, matchMap) {
    var grid = $("#grid");
    if (!list.length) {
      grid.innerHTML = '<div class="empty">No consented files match these filters in this district.</div>';
    } else {
      var note = matchMap ? '<div class="sortnote">' + icon("info") + "“File-match” ranks <b>verification completeness</b>, not creditworthiness — the credit decision stays yours.</div>" : "";
      grid.innerHTML = note + list.map(function (f) { return card(f, matchMap && matchMap[f.id]); }).join("");
      grid.querySelectorAll("[data-unlock]").forEach(function (b) {
        b.addEventListener("click", function () { doUnlock(b.getAttribute("data-unlock")); });
      });
      grid.querySelectorAll("[data-open]").forEach(function (b) {
        b.addEventListener("click", function () { openPortfolio(b.getAttribute("data-open")); });
      });
    }
    $("#count").textContent = list.length + (list.length === 1 ? " file" : " files");
    updateMeter();
    draw();
  }

  function render() {
    var list = FILES.filter(matches);
    if (!state.sort || !list.length) { paint(list, null); return; }
    // Matchmaker: ask the bank graph to rank the filtered files, strongest first.
    fetch("/bankapi/rank", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ files: list, criteria: { district: state.district, trade: state.trade, ticket: state.ticket } })
    })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (res) {
        var ranked = res.ranked || [];
        var map = {}, order = {};
        ranked.forEach(function (m, i) { map[m.id] = m; order[m.id] = i; });
        var sorted = list.slice().sort(function (a, b) {
          return (order[a.id] === undefined ? 99 : order[a.id]) - (order[b.id] === undefined ? 99 : order[b.id]);
        });
        paint(sorted, map);
      })
      .catch(function () { paint(list, null); });
  }

  function updateMeter() {
    var n = Object.keys(unlocked).length;
    $("#unlockCount").textContent = n;
    $("#spend").textContent = rupee(n * FEE);
  }

  function doUnlock(id) {
    // Server-authoritative: the unlock is recorded on the server (which can refuse
    // if the owner has revoked consent) before the browser treats it as unlocked.
    fetch("/bankapi/unlock", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bank_id: BANK_ID, file_id: id, fee: FEE }) })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (!res || !res.ok) {
          alert(res && res.reason ? res.reason : "This file could not be unlocked.");
          return;
        }
        unlocked[id] = true; save("scai_unlocked", unlocked);
        render(); openPortfolio(id);
      })
      .catch(function () {
        var f = FILES.filter(function (x) { return x.id === id; })[0];
        if (f && f.account) { alert("Could not reach the server, so nothing was unlocked."); return; }
        // Offline fallback keeps the demo usable; still records intent locally.
        unlocked[id] = true; save("scai_unlocked", unlocked);
        render(); openPortfolio(id);
      });
  }

  // Reconcile the browser cache with the server's unlock ledger on load, so a
  // reopened window or a second device reflects the same grants (server truth).
  function syncUnlocks() {
    fetch("/bankapi/unlocks?bank_id=" + encodeURIComponent(BANK_ID))
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (res) {
        var changed = false;
        (res.unlocks || []).forEach(function (u) { if (!unlocked[u.file_id]) { unlocked[u.file_id] = true; changed = true; } });
        if (changed) { save("scai_unlocked", unlocked); render(); }
      })
      .catch(function () {});
  }

  // ---- sealed-file drawer ----
  function fig(f) {
    var lbl = { comp: "COMPUTED", doc: "FROM DOCUMENT", own: "STATED BY OWNER" };
    return f.figures.map(function (x) {
      return '<div class="figrow"><span class="fk">' + x.k + '</span><span class="fv">' + x.v +
        '<span class="st ' + x.st + '">' + lbl[x.st] + "</span></span></div>";
    }).join("");
  }
  function srcRows(f) {
    return f.sources.map(function (s) {
      return '<div class="src"><div class="sl">' + icon(s.icon) + '<div><div class="nm">' + s.name +
        '</div><div class="mu">' + s.mu + "</div></div></div>" +
        '<span class="tag ' + (s.tag === "ind" ? "ind" : "ver") + '">' + (s.tag === "ind" ? "INDICATIVE" : "VERIFIED") + "</span></div>";
    }).join("");
  }
  function statusBtns(id) {
    var cur = statuses[id] || "";
    var opts = [["progress", "In progress"], ["sanctioned", "Sanctioned"], ["rejected", "Rejected"]];
    return opts.map(function (o) {
      return '<button class="seg" data-st="' + o[0] + '" aria-pressed="' + (cur === o[0] ? "true" : "false") + '">' + o[1] + "</button>";
    }).join("");
  }

  // ---- full-window MSME portfolio (consulting-grade) ----
  var RAIL = [
    ["pf-exec", "Executive summary", "layout-dashboard"],
    ["pf-fin", "Financial analysis", "trending-up"],
    ["pf-risk", "Risk & serviceability", "shield-alert"],
    ["pf-bench", "Peer benchmark", "bar-chart-3"],
    ["pf-owner", "Owner’s analysis", "handshake"],
    ["pf-docs", "Documents & PDFs", "folder-open"],
    ["pf-qa", "Due diligence & Q&A", "messages-square"],
    ["pf-trust", "Trust & proofs", "shield-check"],
    ["pf-decide", "Decision", "gavel"]
  ];

  function tile(t) {
    return '<div class="pf-stat ' + (t.tone || "") + '"><div class="pf-sv">' + t.v + '</div>' +
      '<div class="pf-sk">' + t.k + '</div><div class="pf-ss">' + (t.sub || "") + "</div></div>";
  }
  function bar(pct, label, median, better) {
    pct = Math.max(2, Math.min(99, pct || 0));
    var sfx = (pct % 100 > 10 && pct % 100 < 14) ? "th" : ["th", "st", "nd", "rd"][pct % 10] || "th";
    return '<div class="pf-bar"><div class="pf-bl"><span>' + label + '</span><span class="pf-bp">' + pct + sfx + ' pct</span></div>' +
      '<div class="pf-btrack"><div class="pf-bfill ' + (better ? "good" : "low") + '" style="width:' + pct + '%"></div>' +
      '<div class="pf-bmed" title="peer median"></div></div></div>';
  }
  function gauge(dscr, serviceable) {
    var pct = Math.max(4, Math.min(100, (dscr / 3) * 100));
    var tone = serviceable ? "good" : (serviceable === false ? "low" : "mid");
    return '<div class="pf-gauge"><div class="pf-gv ' + tone + '">' + (dscr || "—") + '</div>' +
      '<div class="pf-gt"><div class="pf-gfill ' + tone + '" style="width:' + pct + '%"></div></div>' +
      '<div class="pf-gl">DSCR on the new ask · serviceable at ≥ 1.25</div></div>';
  }

  function pfExec(p) {
    var e = p.executive_summary || {};
    return '<section class="pf-sec" id="pf-exec"><h3>' + icon("layout-dashboard") + "Executive summary</h3>" +
      '<div class="pf-verdictbar ' + (p.trust && p.trust.grade === "fully_assured" ? "ver" : "ind") + '">' +
        icon("badge-check") + "<b>" + (e.verdict || "") + "</b><span>" + (e.trust || "") + "</span></div>" +
      '<div class="pf-tiles">' + (e.tiles || []).map(tile).join("") + "</div></section>";
  }
  function pfFin(p) {
    var f = p.financials || {}, a = p.affordability || {};
    var own = !!(currentFile && currentFile.account), none = own && !f.avg_monthly_inflow, D = "\u2014";
    var rows = [
      ["Average monthly inflow", none ? D : rupee(f.avg_monthly_inflow || 0), none ? "no books yet" : (own ? "owner\u2019s books, not verified" : "Account Aggregator")],
      ["Annualised inflow", none ? D : rupee(f.annual_inflow || 0), "12 \u00d7 monthly"],
      ["Operating margin", none ? D : (f.operating_margin_pct || 0) + "%", own ? "owner\u2019s books, not verified" : "from consented books"],
      ["Existing debt service", none ? D : rupee(f.existing_emi || 0) + "/mo", own ? "not known without a bank statement" : "on the bank statement"],
      ["Monthly surplus", none ? D : rupee(f.monthly_surplus || 0), "after existing EMI"],
      ["Indicative EMI on ask", rupee(a.proposed_emi || 0), "36-month, indicative"],
      ["Ask \u00f7 annual inflow", (f.ask_to_annual_inflow != null ? f.ask_to_annual_inflow : D), "leverage of the ask"]
    ];
    return '<section class="pf-sec" id="pf-fin"><h3>' + icon("trending-up") + "Financial analysis</h3>" +
      '<div class="pf-split"><div class="pf-rows">' + rows.map(function (r) {
        return '<div class="pf-row"><span class="pf-rk">' + r[0] + '</span><span class="pf-rv">' + r[1] +
          '<span class="pf-rs">' + r[2] + "</span></span></div>";
      }).join("") + "</div>" + gauge(a.dscr, a.serviceable) + "</div></section>";
  }
  function pfRisk(p) {
    var r = p.risk || {};
    var str = (r.strengths || []).map(function (x) { return "<li>" + escapeHtml(x) + "</li>"; }).join("");
    var w = (r.watch || []).map(function (x) { return "<li>" + escapeHtml(x) + "</li>"; }).join("");
    return '<section class="pf-sec" id="pf-risk"><h3>' + icon("shield-alert") + "Risk & serviceability</h3>" +
      '<div class="pf-rhead">' + escapeHtml(r.headline || "") + "</div>" +
      '<div class="pf-risk2"><div class="pf-good"><div class="pf-lab">Strengths</div><ul>' + (str || "<li>—</li>") + "</ul></div>" +
      '<div class="pf-watch"><div class="pf-lab warn">Watch before sanction</div><ul>' + (w || "<li>None flagged</li>") + "</ul></div></div></section>";
  }
  function pfBench(p) {
    var b = p.benchmark || {}, q = b.quadrant || {};
    var bars = (b.metrics || []).map(function (m) { return bar(m.percentile, m.name, m.peer_median, m.better); }).join("");
    var callouts = (b.callouts || []).map(function (c) { return "<li>" + escapeHtml(c) + "</li>"; }).join("");
    return '<section class="pf-sec" id="pf-bench"><h3>' + icon("bar-chart-3") + "Peer benchmark</h3>" +
      '<p class="qsub">' + escapeHtml(b.basis || "") + "</p>" +
      '<div class="pf-split"><div class="pf-bars">' + bars + "</div>" +
      '<div class="pf-quad ' + (q.label || "").toLowerCase() + '"><div class="pf-qdot" style="left:' + (q.scale || 50) + '%;bottom:' + (q.health || 50) + '%"></div>' +
        '<span class="pf-qx">Scale →</span><span class="pf-qy">Health →</span>' +
        '<div class="pf-qlabel">' + (q.label || "") + "</div></div></div>" +
      (callouts ? '<ul class="pf-callouts">' + callouts + "</ul>" : "") + "</section>";
  }
  function pfOwner(p) {
    var o = p.owner_analysis;
    if (!o) return '<section class="pf-sec" id="pf-owner"><h3>' + icon("handshake") + "Owner’s analysis</h3>" +
      '<p class="qsub">This file is not linked to the owner’s live finance agent; the read above stands on the sealed file alone.</p></section>';
    var recs = (o.recommendations || []).map(function (r) {
      return '<li><b>' + escapeHtml(r.title || "") + "</b>" + (r.reason ? " — " + escapeHtml(r.reason) : "") + "</li>";
    }).join("");
    return '<section class="pf-sec" id="pf-owner"><h3>' + icon("handshake") + "Owner’s analysis · co-ordinated</h3>" +
      '<div class="pf-link">' + icon("link") + escapeHtml(o.note || "") + "</div>" +
      (o.headline ? '<div class="pf-rhead">' + escapeHtml(o.headline) + "</div>" : "") +
      (recs ? '<div class="pf-lab">What the owner’s agent recommends</div><ul>' + recs + "</ul>" : "") + "</section>";
  }
  function pfDocs(p) {
    var docs = (p.documents || []).map(function (d) {
      var ready = d.status === "ready";
      var action = d.download
        ? '<a class="pf-dl" href="#" data-dl="' + d.download + '" data-name="' + d.title + '">' + icon("download") + "Download</a>"
        : '<span class="pf-ds ' + (ready ? "rdy" : "av") + '">' + (ready ? "Ready" : "On request") + "</span>";
      return '<div class="pf-doc">' + icon(d.icon || "file-text") +
        '<div class="pf-db"><div class="pf-dt">' + d.title + '</div><div class="pf-dd">' + d.desc + "</div></div>" + action + "</div>";
    }).join("");
    return '<section class="pf-sec" id="pf-docs"><h3>' + icon("folder-open") + "Documents & financial PDFs</h3>" +
      '<p class="qsub">Everything in one place — the owner’s documents plus consulting-grade PDFs generated from the sealed file.</p>' +
      '<div class="pf-docs">' + docs + "</div></section>";
  }

  function openPortfolio(id) {
    var f = FILES.filter(function (x) { return x.id === id; })[0];
    if (!f) return;
    if (f.account && !f.full) {
      loadFull(id).then(function () { openPortfolio(id); }).catch(function () { alert("This file is no longer available."); });
      return;
    }
    currentFile = f;              // give the lending-analyst chat this file's context
    var el = $("#portfolio");
    el.innerHTML =
      '<div class="pf-wrap"><header class="pf-top">' +
        '<button class="btn ghost pf-back" id="pfBack">' + icon("arrow-left") + "Marketplace</button>" +
        (f.images && f.images.photo ? '<img class="pf-photo" src="' + f.images.photo + '" alt="">' : "") +
        '<div class="pf-title"><h2>' + f.trade + " · " + f.owner + "</h2>" +
        '<p>' + icon("map-pin") + f.area + ", " + f.district + " · " + f.id + " · needs <b>" + rupee(f.need) + "</b> for " + f.needLabel + "</p></div>" +
        '<button class="iconbtn" id="pfClose" aria-label="Close">' + icon("x") + "</button></header>" +
      '<div class="pf-body"><nav class="pf-rail" aria-label="Sections">' +
        RAIL.map(function (r) { return '<a href="#" data-go="' + r[0] + '">' + icon(r[2]) + "<span>" + r[1] + "</span></a>"; }).join("") +
      "</nav><div class="+'"pf-main" id="pfMain">'+
        '<div class="pf-loading">' + icon("loader") + " Assembling the portfolio…</div>" +
        '<section class="pf-sec" id="pf-qa"><h3>' + icon("messages-square") + "Due diligence & Q&A</h3>" +
          '<div id="qSect"></div><div id="askSect"></div></section>' +
        '<section class="pf-sec" id="pf-trust"><h3>' + icon("shield-check") + 'Trust &amp; proofs</h3><div id="assureSect"></div></section>' +
        '<section class="pf-sec" id="pf-decide"><h3>' + icon("gavel") + "Decision</h3>" +
          '<div class="pf-actions"><button class="btn primary" id="contact">' + icon("phone") + "Contact owner</button></div>" +
          '<div class="status"><div class="lab">Report the outcome (required to keep marketplace access):</div>' +
          '<div class="segbtns" id="statusBtns">' + statusBtns(id) + "</div></div>" +
          '<p class="fineprint">You unlocked this file for ' + rupee(FEE) + '. SaralcreditAI certifies the <b>process</b> — every figure was captured from the source shown and sealed unaltered. Underwriting and the credit decision remain yours. No data was sold; the owner consented to share this file with you.</p>' +
        "</section></div></div></div>";
    el.hidden = false; document.body.style.overflow = "hidden"; el.scrollTop = 0;
    $("#pfBack").addEventListener("click", closePortfolio);
    $("#pfClose").addEventListener("click", closePortfolio);
    $("#contact").addEventListener("click", function () {
      alert("Demo: the owner is notified in-app that your bank wants to connect. No real contact is made.");
    });
    el.querySelectorAll("[data-go]").forEach(function (a) {
      a.addEventListener("click", function (ev) {
        ev.preventDefault();
        var t = document.getElementById(a.getAttribute("data-go"));
        if (t) t.scrollIntoView({ behavior: "smooth", block: "start" });
        el.querySelectorAll(".pf-rail a").forEach(function (x) { x.classList.toggle("on", x === a); });
      });
    });
    $("#statusBtns").querySelectorAll("[data-st]").forEach(function (b) {
      b.addEventListener("click", function () {
        statuses[id] = b.getAttribute("data-st"); save("scai_status", statuses);
        $("#statusBtns").querySelectorAll(".seg").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        render();
      });
    });
    // Portfolio content (single call) + reused Q&A / trust loaders
    fetch("/bankapi/portfolio", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (p) {
        var head = pfExec(p) + pfFin(p) + pfRisk(p) + pfBench(p) + pfOwner(p) + pfDocs(p);
        var qa = document.getElementById("pf-qa");
        qa.insertAdjacentHTML("beforebegin", head);
        var ld = document.querySelector(".pf-loading"); if (ld) ld.remove();
        // trust from the portfolio payload (no second fetch)
        var aEl = document.getElementById("assureSect");
        if (aEl && p.trust) { aEl.innerHTML = renderAssure(p.trust); bindVerify(aEl, p.trust); }
        // document downloads
        document.querySelectorAll("[data-dl]").forEach(function (a) {
          a.addEventListener("click", function (ev) {
            ev.preventDefault();
            a.textContent = "Preparing…";
            fetch(a.getAttribute("data-dl")).then(function (r) { return r.json(); })
              .then(function (d) { if (d && d.url) window.open(d.url, "_blank"); a.innerHTML = icon("download") + "Download"; draw(); })
              .catch(function () { a.innerHTML = icon("download") + "Download"; });
          });
        });
        draw();
      })
      .catch(function () { var ld = document.querySelector(".pf-loading"); if (ld) ld.textContent = "Could not load the portfolio."; });
    loadQuestions(f);
    loadAsk(f);
    draw();
  }

  // #6 — ask the owner directly. Anything the file does not already answer goes
  // here; the owner sees it in their window and answers, closing the loop.
  function renderThread(file_id, msgs) {
    var s = '<h3>Ask the owner</h3>' +
      '<p class="qsub">The file already answers the standard questions above. For anything specific, ask the owner — they see it in their window and reply here.</p>';
    s += '<div class="askthread">' + (msgs.length ? msgs.map(function (m) {
      return '<div class="askq"><div class="askq-q">' + icon("help-circle") + "<span>" + escapeHtml(m.question) + "</span></div>" +
        (m.answer
          ? '<div class="askq-a">' + icon("corner-down-right") + "<span>" + escapeHtml(m.answer) + "</span></div>"
          : '<div class="askq-wait">' + icon("clock") + "Waiting for the owner…</div>") + "</div>";
    }).join("") : '<div class="askempty">No questions yet.</div>') + "</div>";
    s += '<div class="askbox"><textarea id="askText" rows="2" placeholder="e.g. Can you share the last 2 months of UPI settlement statements?"></textarea>' +
      '<button class="btn primary" id="askSend">' + icon("send") + "Send to owner</button></div>";
    return s;
  }
  function loadAsk(f) {
    var el = document.getElementById("askSect");
    if (!el) return;
    fetch("/marketapi/thread/" + encodeURIComponent(f.id))
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (res) {
        el.innerHTML = renderThread(f.id, res.messages || []); draw();
        var btn = el.querySelector("#askSend"), ta = el.querySelector("#askText");
        if (btn && ta) btn.addEventListener("click", function () {
          var q = ta.value.trim(); if (!q) return;
          btn.disabled = true;
          fetch("/bankapi/ask", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ file_id: f.id, bank_id: BANK_ID, question: q }) })
            .then(function (r) { return r.json(); })
            .then(function () { loadAsk(f); })
            .catch(function () { btn.disabled = false; });
        });
      })
      .catch(function () { el.innerHTML = ""; });
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // Data room: the consolidated transfer package — every document in one place.
  function renderPack(p) {
    var s = '<h3>Complete file &middot; everything in one place</h3>';
    s += '<div class="pack">' +
      '<div class="pack-top"><div class="pack-count"><b>' + p.ready + '</b>/' + p.total + ' ready</div>' +
      '<div class="pack-note">' + (p.note || "") + "</div></div>";
    s += '<div class="docs">' + (p.documents || []).map(function (d) {
      var ok = d.status === "ready";
      return '<div class="doc ' + (ok ? "rdy" : "av") + '">' + icon(d.icon || "file-text") +
        '<div class="doc-b"><div class="doc-t">' + d.title + '</div><div class="doc-d">' + d.desc + "</div></div>" +
        '<span class="doc-s">' + (ok ? icon("check") + "Ready" : "Available") + "</span></div>";
    }).join("") + "</div>";
    s += '<div class="xfer"><div class="xfer-h">Transfer this file, your way</div>' +
      (p.transfer || []).map(function (t) {
        return '<button class="xfer-b" data-x="' + t.id + '" title="' + t.desc + '">' + t.label + "</button>";
      }).join("") + "</div>";
    s += "</div>";
    return s;
  }
  function loadPack(f) {
    var el = document.getElementById("packSect");
    if (!el) return;
    el.innerHTML = '<h3>Complete file</h3><p style="color:var(--ink2);font-size:13px;margin:0">Assembling…</p>';
    fetch("/bankapi/pack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (p) {
        el.innerHTML = renderPack(p); draw();
        el.querySelectorAll("[data-x]").forEach(function (b) {
          b.addEventListener("click", function () {
            alert("Demo: the consented file would transfer as the “" + b.textContent + "” bundle — profile, dossier, DPR, application, books, GST, bank-statement summary and bills, already sealed. No real transfer is made.");
          });
        });
      })
      .catch(function () { el.innerHTML = ""; });
  }

  // Lender's due-diligence questions, answered from the file's own data.
  function renderQuestions(q) {
    var s = '<h3>Questions a lender asks &middot; answered from the file</h3>';
    s += '<p class="qsub">' + q.answered + " of " + q.total + " answered from consented data &mdash; no need to re-interview the owner.</p>";
    s += (q.groups || []).map(function (g) {
      return '<div class="qg"><div class="qg-h">' + g.title + "</div>" +
        g.items.map(function (it) {
          var open = it.status !== "answered";
          return '<div class="qa' + (open ? " open" : "") + '"><div class="qq">' + it.q + "</div>" +
            '<div class="qav">' + it.a + '<span class="qsrc">' + it.source + "</span></div></div>";
        }).join("") + "</div>";
    }).join("");
    return s;
  }
  function loadQuestions(f) {
    var el = document.getElementById("qSect");
    if (!el) return;
    el.innerHTML = '<h3>Questions a lender asks</h3><p style="color:var(--ink2);font-size:13px;margin:0">Preparing…</p>';
    fetch("/bankapi/questions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (q) { el.innerHTML = renderQuestions(q); draw(); })
      .catch(function () { el.innerHTML = ""; });
  }

  // Trust layer: Certificate of Assurance + the proof table for every claim.
  function renderAssure(a) {
    var c = a.certificate;
    var gradeCls = a.grade === "fully_assured" ? "ver" : a.grade === "assured_with_caveats" ? "ind" : "bad";
    var s = "<h3>SaralcreditAI Certificate of Assurance</h3>";
    if (c) {
      s += '<div class="cert ' + gradeCls + '">' +
        '<div class="cert-h">' + icon("shield-check") + "<span>" + c.grade_label + "</span></div>" +
        '<div class="cert-meta"><span><b>' + c.id + "</b></span><span>Issued " + c.issued_at.slice(0, 10) +
        " · expires in " + (c.expires_in_days || "—") + "d</span></div>" +
        '<div class="cert-hash">' + c.content_hash + "</div>" +
        '<div class="cert-checks">' + c.checks_passed.map(function (x) { return '<span class="okpill">' + icon("check") + x + "</span>"; }).join("") + "</div>" +
        (c.caveats && c.caveats.length ? '<div class="cert-cav">Caveats: ' + c.caveats.join("; ") + "</div>" : "") +
        (c.signature
          ? '<div class="cert-sig" id="certSig" data-keyid="' + c.signature.key_id + '">' +
              icon("badge-check") + '<span>Ed25519-signed · key ' + c.signature.key_id + '</span>' +
              '<button type="button" class="cert-verify" id="certVerifyBtn">Verify signature</button>' +
            '</div>'
          : '<div class="cert-sig unsigned">' + icon("shield-alert") + "<span>Unsigned on this host</span></div>") +
        '<div class="cert-disc">' + (c.disclaimer && c.disclaimer.en ? c.disclaimer.en : "") + "</div>" +
        '<div class="cert-foot">' + c.issuer + "</div></div>";
    } else {
      s += '<div class="cert bad"><div class="cert-h">' + icon("alert-triangle") + "<span>" + a.grade_label + "</span></div>" +
        "<p style='margin:8px 0 0;font-size:13px'>This file is not certified yet.</p></div>";
    }
    s += '<h3 style="margin-top:22px">Proofs for every claim</h3>' +
      '<table class="proof"><tr><th>Claim</th><th>Source</th><th>Verified</th></tr>' +
      a.proof_table.map(function (r) {
        var st = r.status === "match" ? '<span class="pok">✓</span>' : '<span class="pbad">✕</span>';
        return "<tr><td>" + r.claim + "</td><td>" + r.source + "</td><td>" + st + " " + r.verified_as + "</td></tr>";
      }).join("") + "</table>";
    return s;
  }
  function loadAssurance(f) {
    var el = document.getElementById("assureSect");
    if (!el) return;
    el.innerHTML = '<h3>SaralcreditAI Certificate of Assurance</h3><p style="color:var(--ink2);font-size:13px;margin:0">Verifying…</p>';
    fetch("/bankapi/assurance", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (a) { el.innerHTML = renderAssure(a); bindVerify(el, a); draw(); })
      .catch(function () { el.innerHTML = ""; });
  }
  // Offline-style signature check: POST the certificate back for Ed25519 verification.
  function bindVerify(el, a) {
    var btn = el.querySelector("#certVerifyBtn");
    if (!btn || !a || !a.certificate) return;
    btn.addEventListener("click", function () {
      var row = el.querySelector("#certSig");
      btn.disabled = true; btn.textContent = "Verifying…";
      fetch("/certapi/verify", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ certificate: a.certificate, key_id: row ? row.getAttribute("data-keyid") : null }) })
        .then(function (r) { return r.json(); })
        .then(function (v) {
          if (row) {
            row.classList.toggle("ok", !!v.ok);
            row.classList.toggle("fail", !v.ok);
            row.innerHTML = (v.ok ? icon("badge-check") : icon("shield-alert")) +
              "<span>" + (v.ok ? "Signature valid · issued by SaralcreditAI · key " + v.key_id
                                : "Verification failed: " + (v.reason || "invalid")) + "</span>";
          }
        })
        .catch(function () { btn.disabled = false; btn.textContent = "Verify signature"; });
    });
  }

  // Bank-graph agent: fetch the lender's note from the server; the drawer stays
  // complete if the call fails (offline demo), so this is purely additive.
  function renderNote(n) {
    var cls = n.lendable ? "ver" : "ind";
    var s = "<h3>Lender’s note · market agent</h3>";
    s += '<div class="lnote ' + cls + '"><div class="lh">' + icon(n.lendable ? "circle-check" : "alert-triangle") + (n.headline || "") + "</div>";
    if (n.demand && n.demand.label) {
      var dcap = n.demand.label.charAt(0).toUpperCase() + n.demand.label.slice(1);
      s += '<div class="lk">Market demand (context, not a sanction)</div><ul><li>' +
        escapeHtml(dcap) + (n.demand.market ? " &middot; " + escapeHtml(n.demand.market) + (n.demand.source ? " (" + escapeHtml(n.demand.source) + ")" : "") : "") +
        "</li></ul>";
    }
    if (n.strengths && n.strengths.length)
      s += '<div class="lk">Strengths</div><ul>' + n.strengths.map(function (x) { return "<li>" + x + "</li>"; }).join("") + "</ul>";
    if (n.watch_items && n.watch_items.length)
      s += '<div class="lk warn">Watch before sanction</div><ul>' + n.watch_items.map(function (x) { return "<li>" + x + "</li>"; }).join("") + "</ul>";
    s += "</div>";
    return s;
  }
  function loadNote(f) {
    var el = document.getElementById("lnoteSect");
    if (!el) return;
    el.innerHTML = '<h3>Lender’s note · market agent</h3><p style="color:var(--ink2);font-size:13px;margin:0">Preparing…</p>';
    fetch("/bankapi/note", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (n) { el.innerHTML = renderNote(n); draw(); })
      .catch(function () { el.innerHTML = ""; });
  }

  function closePortfolio() {
    var el = $("#portfolio"); if (el) { el.hidden = true; el.innerHTML = ""; }
    currentFile = null;
    document.body.style.overflow = "";
  }

  // ---- lending-analyst chat (deterministic; backed by /bankapi/assistant) ----
  var currentFile = null;
  var chatHistory = [];   // {role:"user|bot", text}

  function chatEsc(s) {
    return String(s).replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; });
  }
  function chatBubble(role, text) {
    var cls = role === "user" ? "cp-msg user" : "cp-msg bot";
    return '<div class="' + cls + '">' + chatEsc(text).replace(/\n/g, "<br>") + "</div>";
  }
  function chatRenderChips(chips) {
    var box = $("#cpChips"); if (!box) return;
    box.innerHTML = (chips || []).map(function (c) {
      return '<button class="cp-chip" type="button">' + chatEsc(c) + "</button>";
    }).join("");
    box.querySelectorAll(".cp-chip").forEach(function (b) {
      b.addEventListener("click", function () { chatAsk(b.textContent); });
    });
  }
  function chatPaint() {
    var body = $("#cpBody"); if (!body) return;
    body.innerHTML = chatHistory.map(function (m) { return chatBubble(m.role, m.text); }).join("");
    body.scrollTop = body.scrollHeight;
  }
  function chatOpen() {
    var p = $("#chatPanel"); if (!p) return;
    p.hidden = false;
    if (!chatHistory.length) {
      var hint = currentFile
        ? "Hi — I'm your lending analyst. Ask me anything about " + chatEsc(currentFile.trade) + " (" + chatEsc(currentFile.id) + ")."
        : "Hi — I'm your lending analyst. Open an MSME file for file-specific answers, or ask how the marketplace works.";
      chatHistory.push({ role: "bot", text: hint });
      chatPaint();
      chatRenderChips(currentFile
        ? ["Can they repay the new loan?", "What are the risks?", "How do they compare to peers?", "What documents are included?"]
        : ["How does unlocking a file work?", "What does 'file-match' mean?", "Is the file-match a credit score?", "What does the certificate prove?"]);
    }
    var t = $("#cpText"); if (t) t.focus();
  }
  function chatClose() { var p = $("#chatPanel"); if (p) p.hidden = true; }
  function chatAsk(q) {
    q = (q || "").trim(); if (!q) return;
    chatHistory.push({ role: "user", text: q });
    chatHistory.push({ role: "bot", text: "…" });
    chatPaint(); chatRenderChips([]);
    var payload = { question: q };
    if (currentFile) payload.file = currentFile;
    fetch("/bankapi/assistant", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
      .then(function (d) {
        chatHistory[chatHistory.length - 1] = { role: "bot", text: d.answer || "Sorry, I couldn't answer that." };
        chatPaint(); chatRenderChips(d.chips);
      })
      .catch(function () {
        chatHistory[chatHistory.length - 1] = { role: "bot", text: "I couldn't reach the analyst just now. Please try again." };
        chatPaint();
      });
  }
  function initChat() {
    var fab = $("#chatFab"); if (fab) fab.addEventListener("click", chatOpen);
    var cl = $("#cpClose"); if (cl) cl.addEventListener("click", chatClose);
    var form = $("#cpForm");
    if (form) form.addEventListener("submit", function (e) {
      e.preventDefault();
      var t = $("#cpText"); var v = t ? t.value : "";
      if (t) t.value = "";
      chatAsk(v);
    });
  }

  // ---- theme ----
  function initTheme() {
    var t = load("scai_theme", null);
    if (t) document.documentElement.setAttribute("data-theme", t);
    $("#themeBtn").addEventListener("click", function () {
      var cur = document.documentElement.getAttribute("data-theme");
      var dark = cur ? cur === "dark" : window.matchMedia("(prefers-color-scheme:dark)").matches;
      var next = dark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next); save("scai_theme", next);
    });
  }

  // ---- wire up ----
  function pickTrade(k) { state.trade = k; chips($("#tradeChips"), TRADES, k, pickTrade); render(); }
  function pickTicket(k) { state.ticket = k; chips($("#ticketChips"), TICKETS, k, pickTicket); render(); }
  chips($("#tradeChips"), TRADES, state.trade, pickTrade);
  chips($("#ticketChips"), TICKETS, state.ticket, pickTicket);
  $("#district").addEventListener("change", function () { state.district = this.value; render(); });
  $("#q").addEventListener("input", function () { state.q = this.value; render(); });
  $("#sortMatch").addEventListener("click", function () {
    state.sort = !state.sort; this.setAttribute("aria-pressed", state.sort ? "true" : "false"); render();
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") { chatClose(); closePortfolio(); } });
  initTheme();
  initChat();
  render();
  loadListings();
  syncUnlocks();
})();
