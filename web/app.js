"use strict";
// All untrusted text is inserted with textContent / setAttribute on known attributes only. Never innerHTML.
(function () {
  var PAGE = 40, DAY = 864e5;
  var $ = function (id) { return document.getElementById(id); };
  var store = {
    get: function (k, d) { try { var v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
    set: function (k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage blocked: keep working in memory */ } }
  };
  var state = { listings: [], archive: null, status: null, tab: "internships", shown: PAGE, generated: null };
  var marks = store.get("or.marks", {});          // id -> {saved, applied}
  var filters = store.get("or.filters", {});
  var F = ["search", "company", "location", "level", "new", "closing", "saved", "hideapplied", "closed"];

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function ago(iso) {
    if (!iso) return "never";
    var s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 90) return "just now";
    if (s < 5400) return Math.round(s / 60) + " min ago";
    if (s < 129600) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " days ago";
  }
  function days(iso) { return (new Date(iso).getTime() - Date.now()) / DAY; }
  function isNew(l) { return !l.baseline && l.first_seen && Date.now() - new Date(l.first_seen).getTime() < 2 * DAY; }
  function closingSoon(l) { if (!l.deadline) return false; var d = days(l.deadline); return d >= 0 && d <= 7; }
  function city(l) { return (l.location || "").split(",")[0].trim(); }
  function fmtDate(iso) { var d = new Date(iso); return isNaN(d) ? "" : d.toISOString().slice(0, 10); }

  function readFilters() {
    F.forEach(function (k) {
      var n = $("f-" + k); if (!n) return;
      var v = filters[k];
      if (n.type === "checkbox") n.checked = !!v; else n.value = v || "";
    });
  }
  function collectFilters() {
    F.forEach(function (k) { var n = $("f-" + k); filters[k] = n.type === "checkbox" ? n.checked : n.value; });
    store.set("or.filters", filters);
  }
  function activeTags() { return filters.tags || []; }

  function pool() {
    var want = state.tab === "internships" ? "internship" : state.tab === "programs" ? "program" : "job";
    var all = state.listings.concat(filters.closed && state.archive ? state.archive : []);
    return all.filter(function (l) { return !l.duplicate_of && (l.type === want || (want === "job" && l.type === "post")); });
  }
  function matches(l) {
    var f = filters;
    if (f.company && l.company !== f.company) return false;
    if (f.location && city(l) !== f.location) return false;
    if (f.level && l.level !== f.level) return false;
    if (f.new && !isNew(l)) return false;
    if (f.closing && !closingSoon(l)) return false;
    var m = marks[l.id] || {};
    if (f.saved && !m.saved) return false;
    if (f.hideapplied && m.applied) return false;
    var tags = activeTags();
    for (var i = 0; i < tags.length; i++) if ((l.tags || []).indexOf(tags[i]) < 0) return false;
    if (f.search) {
      var hay = (l.title + " " + l.company + " " + l.location + " " + (l.tags || []).join(" ") + " " + l.requirements + " " + l.description).toLowerCase();
      var q = f.search.toLowerCase().split(/\s+/);
      for (var j = 0; j < q.length; j++) if (q[j] && hay.indexOf(q[j]) < 0) return false;
    }
    return true;
  }

  function fillSelect(id, values, current) {
    var sel = $(id), first = sel.firstElementChild;
    while (sel.lastChild !== first) sel.removeChild(sel.lastChild);
    values.forEach(function (v) { var o = el("option", "", v); o.value = v; sel.appendChild(o); });
    sel.value = values.indexOf(current) >= 0 ? current : "";
  }
  function refreshOptions() {
    var p = pool(), comp = {}, loc = {}, tags = {};
    p.forEach(function (l) { comp[l.company] = 1; if (city(l)) loc[city(l)] = 1; (l.tags || []).forEach(function (t) { tags[t] = 1; }); });
    fillSelect("f-company", Object.keys(comp).sort(), filters.company);
    fillSelect("f-location", Object.keys(loc).sort(), filters.location);
    var box = $("f-tags"); box.textContent = "";
    var PRIORITY = [["ai-ml", "AI/ML"], ["fullstack", "Full-stack"], ["backend", "Backend"], ["python", "Python"], ["cpp", "C++"], ["open-source", "Open source"]];
    var names = {}, order = [];
    PRIORITY.forEach(function (p) { names[p[0]] = p[1]; order.push(p[0]); });  // owner priorities first, always shown
    Object.keys(tags).sort().forEach(function (t) { if (!names[t]) { names[t] = t; order.push(t); } });
    order.forEach(function (t) {
      var b = el("button", PRIORITY.some(function (p) { return p[0] === t; }) ? "priority" : "", names[t]); b.type = "button";
      b.setAttribute("aria-pressed", activeTags().indexOf(t) >= 0 ? "true" : "false");
      b.addEventListener("click", function () {
        var a = activeTags().slice(), i = a.indexOf(t);
        if (i >= 0) a.splice(i, 1); else a.push(t);
        filters.tags = a; store.set("or.filters", filters); state.shown = PAGE; render(); refreshOptions();
      });
      box.appendChild(b);
    });
  }

  function badge(text, cls) { return el("span", "badge " + (cls || ""), text); }
  function card(l) {
    var art = el("article", "card"), head = el("div", "card-head");
    var btn = el("button", "toggle"); btn.type = "button"; btn.setAttribute("aria-expanded", "false");
    btn.appendChild(el("div", "title", l.title));
    var meta = [l.company, l.location + (l.is_remote ? " (remote)" : "")];
    if (l.posted) meta.push("Posted " + fmtDate(l.posted));
    if (l.deadline) meta.push("Deadline " + fmtDate(l.deadline));
    btn.appendChild(el("div", "meta", meta.filter(Boolean).join(" · ")));
    var b = el("div", "badges");
    if (isNew(l)) b.appendChild(badge("NEW", "new"));
    if (closingSoon(l)) b.appendChild(badge("Closing soon", "warn"));
    if (l.status === "stale") b.appendChild(badge("Source stale", "warn"));
    if (l.status === "closed") b.appendChild(badge("Closed", "bad"));
    if (l.type === "post") b.appendChild(badge("post"));
    if (l.program_status) b.appendChild(badge(l.program_status === "unknown" ? "status: check site" : l.program_status === "closed" ? "closed, next edition not announced" : l.program_status, l.program_status === "open" || l.program_status === "upcoming" ? "new" : l.program_status === "closed" ? "bad" : "warn"));
    if (l.level) b.appendChild(badge(l.level));
    if (l.is_remote) b.appendChild(badge("Remote"));
    b.appendChild(badge(l.source === "himalayas" ? "via Himalayas" : l.source));
    if (l.stipend) b.appendChild(badge(l.stipend));
    btn.appendChild(b);
    var mk = el("div", "marks");
    [["saved", "Save"], ["applied", "Applied"]].forEach(function (p) {
      var x = el("button", "", p[1]); x.type = "button";
      x.setAttribute("aria-pressed", (marks[l.id] || {})[p[0]] ? "true" : "false");
      x.addEventListener("click", function () {
        var m = marks[l.id] || (marks[l.id] = {}); m[p[0]] = !m[p[0]];
        if (!m.saved && !m.applied) delete marks[l.id];
        store.set("or.marks", marks); x.setAttribute("aria-pressed", m[p[0]] ? "true" : "false");
        if (filters.saved || filters.hideapplied) render();
      });
      mk.appendChild(x);
    });
    head.appendChild(btn); head.appendChild(mk); art.appendChild(head);
    var det = null;
    btn.addEventListener("click", function () {
      var open = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      if (open) { det.hidden = true; return; }
      if (!det) {
        det = el("div", "detail");
        if (l.requirements) { det.appendChild(el("h3", "", "Requirements")); det.appendChild(el("pre", "", l.requirements)); }
        if (l.description) { det.appendChild(el("h3", "", "Description")); det.appendChild(el("pre", "", l.description)); }
        if (l.alt_sources && l.alt_sources.length) {
          var also = el("p", "muted small", "Also listed on: ");
          l.alt_sources.forEach(function (a, i) {
            if (!/^https?:\/\//.test(a.url)) return;
            if (i) also.appendChild(document.createTextNode(", "));
            var al = el("a", "", a.source); al.setAttribute("href", a.url); al.setAttribute("target", "_blank"); al.setAttribute("rel", "noopener"); also.appendChild(al);
          });
          det.appendChild(also);
        }
        if (!l.requirements && !l.description) det.appendChild(el("p", "muted", "Open for details on the original posting."));
        var a = el("a", "apply", "Apply on original posting");
        a.setAttribute("href", /^https?:\/\//.test(l.url) ? l.url : "#"); a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener");
        det.appendChild(a); art.appendChild(det);
      }
      det.hidden = false;
    });
    return art;
  }

  function render() {
    if (state.tab === "sources") return;
    var list = $("list"); list.textContent = "";
    var rows = pool().filter(matches);
    var byDate = function (a, b) { return (b.posted || b.first_seen || "").localeCompare(a.posted || a.first_seen || ""); };
    var rank = { open: 0, upcoming: 0, unknown: 1, closed: 2 };
    var isCurated = function (l) { return l.source !== "unstop"; };
    if (state.tab === "programs") {
      rows.sort(function (a, b) {
        var ca = isCurated(a) ? 0 : 1, cb = isCurated(b) ? 0 : 1;
        if (ca !== cb) return ca - cb;
        var ra = a.program_status in rank ? rank[a.program_status] : 0, rb = b.program_status in rank ? rank[b.program_status] : 0;
        return ra !== rb ? ra - rb : byDate(a, b);
      });
    } else rows.sort(byDate);
    $("result-count").textContent = rows.length ? rows.length + " listing" + (rows.length === 1 ? "" : "s") : "";
    if (!rows.length) {
      list.appendChild(el("p", "muted", state.listings.length || state.generated ? "No listings match these filters." : "No listings yet."));
    }
    var frag = document.createDocumentFragment();
    var heads = state.tab === "programs";
    var firstUnstop = heads ? rows.findIndex(function (l) { return !isCurated(l); }) : -1;
    rows.slice(0, state.shown).forEach(function (l, i) {
      if (heads && i === firstUnstop) frag.appendChild(el("h2", "section-head", "More from Unstop"));
      frag.appendChild(card(l));
    });
    list.appendChild(frag);
    $("more").hidden = rows.length <= state.shown;
  }

  function renderSources() {
    var box = $("sources"); box.textContent = "";
    var st = state.status;
    if (!st) { box.appendChild(el("p", "muted", "No source status yet.")); return; }
    box.appendChild(el("h2", "", "Sources (" + st.sources.length + ")"));
    box.appendChild(el("p", "muted small", "A failing source keeps its previous listings, marked stale. Sources that did not verify are listed at the bottom."));
    var wrap = el("div", "tablewrap"), t = el("table"), hr = el("tr");
    ["Source", "Status", "Last success", "Fetched", "Kept", "Notes / error"].forEach(function (h) { hr.appendChild(el("th", "", h)); });
    var th = el("thead"); th.appendChild(hr); t.appendChild(th);
    var tb = el("tbody");
    st.sources.forEach(function (s) {
      var tr = el("tr"); tr.appendChild(el("td", "", s.key));
      tr.appendChild(el("td", "st-" + s.status, s.status.replace("_", " ")));
      tr.appendChild(el("td", "", ago(s.last_success)));
      tr.appendChild(el("td", "", s.raw_count === undefined ? "-" : String(s.raw_count)));
      tr.appendChild(el("td", "", String(s.kept || 0)));
      tr.appendChild(el("td", "", [s.error || "", s.details_pending ? "details pending: " + s.details_pending : "", s.note || ""].filter(Boolean).join(" · ")));
      tb.appendChild(tr);
    });
    t.appendChild(tb); wrap.appendChild(t); box.appendChild(wrap);
    if (st.dropped && st.dropped.length) {
      box.appendChild(el("h2", "", "Dropped (" + st.dropped.length + ")"));
      var ul = el("ul");
      st.dropped.forEach(function (d) { ul.appendChild(el("li", "", d.key + ": " + d.reason)); });
      box.appendChild(ul);
    }
  }

  function showTab(name) {
    state.tab = name; state.shown = PAGE;
    Array.prototype.forEach.call(document.querySelectorAll(".tabs button"), function (b) { b.setAttribute("aria-selected", b.dataset.tab === name ? "true" : "false"); b.tabIndex = b.dataset.tab === name ? 0 : -1; });
    var hasPrograms = state.listings.some(function (l) { return l.type === "program"; });
    var listing = name === "internships" || name === "jobs" || (name === "programs" && hasPrograms);
    $("filters").hidden = !listing; $("list").hidden = !listing; $("result-count").hidden = !listing;
    $("more").hidden = true; $("programs").hidden = name !== "programs" || hasPrograms; $("sources").hidden = name !== "sources";
    if (name === "sources") renderSources();
    if (listing) { refreshOptions(); render(); }
    store.set("or.tab", name);
  }

  function summary() {
    var n = { internship: 0, job: 0, program: 0 };
    state.listings.forEach(function (l) { if (l.duplicate_of) return; var t = l.type === "post" ? "job" : l.type; if (n[t] !== undefined) n[t]++; });
    $("n-internships").textContent = n.internship; $("n-jobs").textContent = n.job;
    var st = state.status, bad = st ? st.sources.filter(function (s) { return s.status === "failed" || s.status === "suspect"; }).length : 0;
    $("summary").textContent = "Updated " + ago(state.generated) + " · " + n.internship + " internships · " + n.job + " jobs" + (n.program ? " · " + n.program + " programs" : "") +
      (st ? " · " + st.sources.length + " sources" + (bad ? " (" + bad + " failing)" : "") : "");
  }

  function load(path) {
    return fetch(path, { cache: "no-cache" }).then(function (r) { if (!r.ok) throw new Error(path + ": HTTP " + r.status); return r.json(); });
  }
  function init() {
    readFilters();
    Array.prototype.forEach.call(document.querySelectorAll(".tabs button"), function (b) { b.addEventListener("click", function () { showTab(b.dataset.tab); });
      b.addEventListener("keydown", function (e) {  // arrow keys move between tabs (WAI-ARIA tabs pattern)
        var tabs = Array.prototype.slice.call(document.querySelectorAll(".tabs button")), i = tabs.indexOf(b), n = -1;
        if (e.key === "ArrowRight") n = (i + 1) % tabs.length; else if (e.key === "ArrowLeft") n = (i + tabs.length - 1) % tabs.length;
        else if (e.key === "Home") n = 0; else if (e.key === "End") n = tabs.length - 1;
        if (n >= 0) { e.preventDefault(); tabs[n].focus(); showTab(tabs[n].dataset.tab); }
      });
    });
    F.forEach(function (k) {
      var n = $("f-" + k);
      n.addEventListener(n.type === "search" ? "input" : "change", function () {
        collectFilters(); state.shown = PAGE;
        if (k === "closed" && n.checked && !state.archive) {
          load("data/archive.json").then(function (d) { state.archive = d.listings; render(); }).catch(function () { state.archive = []; render(); });
        }
        render();
      });
    });
    $("f-reset").addEventListener("click", function () { filters = {}; store.set("or.filters", filters); readFilters(); refreshOptions(); state.shown = PAGE; render(); });
    $("more").addEventListener("click", function () { state.shown += PAGE; render(); });
    Promise.all([load("data/listings.json").catch(function () { return null; }), load("data/status.json").catch(function () { return null; })]).then(function (r) {
      if (r[0]) { state.listings = r[0].listings; state.generated = r[0].generated; }
      state.status = r[1];
      if (!r[0]) $("summary").textContent = "No listings yet.";
      else summary();
      if (filters.closed) load("data/archive.json").then(function (d) { state.archive = d.listings; render(); }).catch(function () { state.archive = []; });
      var t = store.get("or.tab", "internships");
      showTab(["internships", "jobs", "programs", "sources"].indexOf(t) >= 0 ? t : "internships");
    });
  }
  init();
})();
