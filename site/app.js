(() => {
  "use strict";
  const LIVE_DATA = "https://raw.githubusercontent.com/kyto-agent/dealproof/main/site/data/deals.json";
  const LOCAL_DATA = "data/deals.json";
  const MONEY_RE = /(?:(?:US|U|C|A|S|HK|NZ)\$|[$€£₹¥]|Rs\.?)\s?\d[\d,.]*(?:\s?[- ]?\s?(?:billion|bn|million|mn|trillion|b|crore|cr|lakh))?/gi;
  const STATUS = {
    completed: { label: "Completed", cls: "completed" },
    announced: { label: "Announced", cls: "announced" },
    approved: { label: "Approval", cls: "approved" },
    bid: { label: "Bid / offer", cls: "bid" },
    rejected: { label: "Rejected bid", cls: "rejected" },
  };
  const FILTER_TITLES = {
    all: "Latest verified deals", announced: "Announced deals", completed: "Completed deals",
    approved: "Approvals & clearances", bids: "Bids & rejections", official: "Official-backed deals",
  };
  const state = { data: null, filter: "all", query: "", source: "", deferredPrompt: null, refreshing: false };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => { try { const x = new URL(u, location.href); return (x.protocol === "http:" || x.protocol === "https:") ? x.href : "#"; } catch { return "#"; } };
  const fmtNum = (n) => Number(n || 0).toLocaleString();

  function relTime(iso) {
    const t = Date.parse(iso);
    if (!Number.isFinite(t)) return "";
    const diff = Date.now() - t;
    if (diff < 0) return "just now";
    const m = Math.floor(diff / 60000);
    if (m < 1) return "just now";
    if (m < 60) return `${m}m ago`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h}h ago`;
    return `${Math.floor(h / 24)}d ago`;
  }
  function fmtDate(iso, withTime = false) {
    const d = new Date(iso);
    if (isNaN(d)) return "date unknown";
    try {
      return d.toLocaleDateString(undefined, withTime
        ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
        : { day: "numeric", month: "short" });
    } catch { return d.toISOString().slice(0, 10); }
  }
  function highlightMoney(text) {
    const src = String(text || "");
    const re = new RegExp(MONEY_RE.source, "gi");
    let out = "", last = 0, m;
    while ((m = re.exec(src))) {
      if (!m[0]) { re.lastIndex++; continue; }
      out += esc(src.slice(last, m.index)) + `<mark class="money">${esc(m[0])}</mark>`;
      last = m.index + m[0].length;
    }
    return out + esc(src.slice(last));
  }
  function matchesQuery(deal, q) {
    if (!q) return true;
    const hay = [deal.title, deal.verification, deal.kind, deal.status, deal.primary_source,
      ...(deal.figures || []), ...(deal.sources || []).flatMap((s) => [s.name, s.domain, s.title, s.label])]
      .join(" ").toLowerCase();
    return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
  }
  function matchesFilter(deal, f) {
    if (f === "all") return true;
    if (f === "bids") return deal.status === "bid" || deal.status === "rejected";
    if (f === "official") return Number(deal.official_count || 0) > 0;
    return deal.status === f;
  }
  function visibleDeals() {
    const deals = (state.data && Array.isArray(state.data.deals)) ? state.data.deals : [];
    return deals.filter((d) => matchesFilter(d, state.filter) && matchesQuery(d, state.query))
      .sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
  }

  function renderCard(deal, i) {
    const st = STATUS[deal.status] || { label: deal.status || "Update", cls: "announced" };
    const sources = Array.isArray(deal.sources) ? deal.sources : [];
    const figs = Array.isArray(deal.figures) ? deal.figures : [];
    const conflict = Boolean(deal.figure_conflict);
    const pills = sources.map((s) => {
      const tier = s.tier === "official" ? "official" : "news";
      return `<a class="source-pill ${tier}" href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener noreferrer" title="${esc(s.title || s.name)}">
        <span class="source-dot"></span><span>${esc(s.name)}</span><span class="source-label">${esc(s.label || (tier === "official" ? "Official" : "News"))}</span></a>`;
    }).join("");
    const headlineRows = sources.map((s) => {
      const tier = s.tier === "official" ? "official" : "news";
      return `<li class="${tier}"><span class="h-dot"></span><div><a href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener noreferrer">${esc(s.title || s.name)}</a>
        <span class="h-meta">${esc(s.name)} · ${esc(s.label || tier)} · ${esc(fmtDate(s.published, true))}</span></div></li>`;
    }).join("");
    const figChips = figs.length
      ? `<span class="meta-chip figure" title="Figures are quoted verbatim from source headlines">${esc(figs.slice(0, 3).join(" · "))}${figs.length > 3 ? ` +${figs.length - 3}` : ""}</span>`
      : "";
    const conflictBox = conflict
      ? `<div class="conflict-note"><span aria-hidden="true">▲</span><div><b>Sources cite different figures</b>${esc(figs.join(" · ") || "Check each source")}. Nothing is averaged, converted or guessed here. Open the sources for exact terms.</div></div>`
      : "";
    const verifyIcon = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.8 4.6 5.7v5.1c0 4.4 3 7.5 7.4 9.5 4.4-2 7.4-5.1 7.4-9.5V5.7L12 2.8Z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="m8.6 11.8 2.2 2.2 4.5-4.7" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    return `<article class="deal-card" style="--i:${Math.min(i, 8)}" data-id="${esc(deal.id)}">
      <div class="card-top">
        <span class="status-chip status-${esc(st.cls)}"><i></i>${esc(st.label)}</span>
        <span class="verify-stamp" title="Verification: ${esc(deal.verification || "")}">${verifyIcon}${esc(deal.verification || "Verified")}</span>
        <time class="deal-date" datetime="${esc(deal.date || "")}" title="${esc(fmtDate(deal.date, true))}">${esc(relTime(deal.date))} · ${esc(fmtDate(deal.date))}</time>
      </div>
      <h2 class="deal-title"><a href="${esc(safeUrl(deal.primary_url))}" target="_blank" rel="noopener noreferrer">${highlightMoney(deal.title)}<span class="arrow" aria-hidden="true">↗</span></a></h2>
      <div class="deal-meta">
        ${figChips}
        ${deal.has_sec ? `<span class="meta-chip sec">SEC filing</span>` : ""}
        <span class="meta-chip kind">${esc(deal.kind || "Deal")}</span>
        ${Number(deal.official_count || 0) > 0 && Number(deal.news_count || 0) > 0 ? `<span class="meta-chip">${esc(deal.official_count)} official · ${esc(deal.news_count)} news</span>` : `<span class="meta-chip">${esc(deal.news_count || sources.length)} credible outlets</span>`}
      </div>
      ${conflictBox}
      <div class="receipts">
        <div class="receipts-head"><span>Receipts</span><span class="receipt-count">${sources.length} source${sources.length === 1 ? "" : "s"}</span></div>
        <div class="source-row">${pills}</div>
        <details class="headlines">
          <summary>Compare source headlines (${sources.length})</summary>
          <ul class="headline-list">${headlineRows}</ul>
        </details>
      </div>
    </article>`;
  }

  function render() {
    const data = state.data;
    if (!data) return;
    const all = Array.isArray(data.deals) ? data.deals : [];
    const qFiltered = all.filter((d) => matchesQuery(d, state.query));
    const count = (f) => qFiltered.filter((d) => matchesFilter(d, f)).length;
    const counts = { all: qFiltered.length, announced: count("announced"), completed: count("completed"), approved: count("approved"), bids: count("bids"), official: count("official") };
    const ids = { all: ["countAll", "mCountAll"], announced: ["countAnnounced"], completed: ["countCompleted"], approved: ["countApproved"], bids: ["countBids"], official: ["countOfficial"] };
    Object.entries(ids).forEach(([k, arr]) => arr.forEach((id) => { const el = document.getElementById(id); if (el) el.textContent = counts[k]; }));
    const shown = visibleDeals();
    $("#feedTitle").textContent = FILTER_TITLES[state.filter] || "Latest verified deals";
    $("#resultCount").textContent = `${shown.length} deal${shown.length === 1 ? "" : "s"}`;
    const list = $("#dealsList");
    if (shown.length) {
      list.innerHTML = shown.map(renderCard).join("");
    } else {
      list.innerHTML = `<div class="feed-empty"><h3>${all.length ? "No matching deals" : "No verified deals yet"}</h3>
        <p>${all.length ? "Try a different company name or clear the active filter. Only deals passing the two-source rule are listed." : "The collector refreshes every 30 minutes. No deal is shown until multiple credible sources agree or an official filing is matched with news."}</p>
        ${all.length ? `<button type="button" class="chrome-btn" id="emptyClear">Clear filters</button>` : ""}</div>`;
      const ec = $("#emptyClear");
      if (ec) ec.addEventListener("click", () => { setFilter("all"); setQuery(""); });
    }
    // stats
    const s = data.stats || {};
    const dealsCount = s.deals != null ? s.deals : all.length;
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set("statDeals", fmtNum(dealsCount)); set("mStatDeals", fmtNum(dealsCount));
    set("statSources", fmtNum(s.source_links != null ? s.source_links : all.reduce((n, d) => n + (d.sources || []).length, 0)));
    set("mStatSources", fmtNum(s.source_links != null ? s.source_links : all.reduce((n, d) => n + (d.sources || []).length, 0)));
    set("statOutlets", fmtNum(s.outlets != null ? s.outlets : new Set(all.flatMap((d) => (d.sources || []).map((x) => x.domain))).size));
    set("mStatOutlets", fmtNum(s.outlets != null ? s.outlets : new Set(all.flatMap((d) => (d.sources || []).map((x) => x.domain))).size));
    set("statOfficial", fmtNum(s.official_deals != null ? s.official_deals : all.filter((d) => d.official_count > 0).length));
    set("statsWindow", `Last ${data.window_days || 7} days`);
    set("statsChecked", `${fmtNum(s.leads_checked || 0)} leads checked`);
    const updated = data.generated_at || "";
    const ageMin = (Date.now() - Date.parse(updated)) / 60000;
    const rel = relTime(updated);
    const stale = ageMin > 150;
    const pill = $("#livePill");
    pill.classList.toggle("stale", stale);
    pill.classList.toggle("offline", state.source === "offline");
    if (!navigator.onLine) {
      pill.classList.add("offline");
      set("liveText", "Offline · saved snapshot");
    } else if (state.source === "offline") {
      set("liveText", `Saved snapshot · ${rel}`);
    } else {
      pill.classList.remove("offline");
      set("liveText", stale ? `Last sweep ${rel}` : `Live · sweep ${rel}`);
    }
    set("lastUpdated", updated ? `Updated ${fmtDate(updated, true)}` : "update time unknown");
    const ms = $("#methodStats");
    if (ms) {
      ms.innerHTML = [
        `Last sweep: ${fmtDate(updated, true)}`, `Window: last ${data.window_days || 7} days`,
        `${fmtNum(dealsCount)} verified deals`, `${fmtNum(s.source_links || 0)} source links`,
        `${fmtNum(s.outlets || 0)} outlets`, `${fmtNum(s.leads_checked || 0)} leads checked`,
        `${fmtNum(s.relevance_filtered || 0)} M&A leads filtered`, "Refresh: every 30 min via GitHub Actions",
        "No generative model in the collector"
      ].map((x) => `<span>${esc(x)}</span>`).join("");
    }
    // filter active states
    $$("#filterList .filter-btn").forEach((b) => b.classList.toggle("active", b.dataset.filter === state.filter));
    $$("#mobileChips .m-chip").forEach((b) => b.classList.toggle("active", b.dataset.filter === state.filter));
    $$(".bottom-nav .bn-item").forEach((b) => b.classList.toggle("active", b.dataset.filter && b.dataset.filter === state.filter));
    syncSearchInputs();
  }

  function setFilter(f) {
    state.filter = f;
    render();
    if (window.innerWidth <= 960) {
      const feed = $(".feed-head");
      if (feed) { const y = feed.getBoundingClientRect().top + window.scrollY - 125; if (window.scrollY > y) window.scrollTo({ top: y, behavior: "smooth" }); }
    }
  }
  function setQuery(q) {
    state.query = q.trim();
    render();
  }
  function syncSearchInputs() {
    [["searchInput", "searchClear"], ["mobileSearchInput", "mobileSearchClear"]].forEach(([inpId, clrId]) => {
      const inp = document.getElementById(inpId), clr = document.getElementById(clrId);
      if (inp && inp.value !== state.query) inp.value = state.query;
      if (clr) clr.hidden = !state.query;
    });
  }

  async function fetchJSON(url, ms = 10000) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), ms);
    try {
      const r = await fetch(url, { cache: "no-store", signal: ctrl.signal, headers: { Accept: "application/json" } });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const d = await r.json();
      if (!d || !Array.isArray(d.deals)) throw new Error("Bad payload");
      return d;
    } finally { clearTimeout(timer); }
  }

  function warn(text) {
    const el = $("#dataWarning");
    if (!text) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false; el.textContent = text;
  }

  async function loadData(manual = false) {
    const btn = $("#refreshBtn");
    if (manual) {
      btn.classList.add("spinning");
      try {
        const live = await fetchJSON(LIVE_DATA + "?t=" + Date.now(), 12000);
        state.data = live; state.source = "live";
        warn("");
        render();
        toast("Feed refreshed from live source");
      } catch (e) {
        if (state.data) { toast("Live refresh failed. Showing the saved snapshot."); warn("Live feed unreachable right now. Showing the last saved snapshot from this device."); }
        else { await loadInitial(); }
      } finally { btn.classList.remove("spinning"); }
      return;
    }
    await loadInitial();
  }

  async function loadInitial() {
    const fresh = (u) => u + "?t=" + Date.now();
    const [localRes, liveRes] = await Promise.allSettled([fetchJSON(fresh(LOCAL_DATA), 8000), fetchJSON(fresh(LIVE_DATA), 9000)]);
    if (liveRes.status === "fulfilled") {
      state.data = liveRes.value; state.source = "live"; warn("");
    } else if (localRes.status === "fulfilled") {
      state.data = localRes.value; state.source = "local";
      warn(navigator.onLine ? "Live data source is unreachable right now. Showing the bundled snapshot." : "You are offline. Showing the saved snapshot.");
    } else if (!state.data) {
      state.source = "offline";
      $("#dealsList").innerHTML = `<div class="feed-empty"><h3>Couldn’t load the feed</h3><p>Check your connection, then tap refresh. The last verified snapshot is still available if this app has been opened before.</p></div>`;
      set("liveText", "Offline · no snapshot");
      warn("Could not load the deal feed. Check your connection and tap refresh.");
      return;
    }
    render();
  }

  let toastTimer = null;
  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg; el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 2800);
  }

  function openDialog(id) {
    const d = document.getElementById(id);
    if (!d) return;
    if (id === "installDialog" && state.deferredPrompt) {
      const b = $("#nativeInstallBtn"); if (b) b.hidden = false;
    }
    if (typeof d.showModal === "function") { if (!d.open) d.showModal(); }
    else d.setAttribute("open", "");
  }
  function closeDialogs() {
    $$("dialog[open]").forEach((d) => { if (typeof d.close === "function") d.close(); else d.removeAttribute("open"); });
  }

  function wire() {
    // search
    [["searchInput", "searchClear"], ["mobileSearchInput", "mobileSearchClear"]].forEach(([inpId, clrId]) => {
      const inp = document.getElementById(inpId), clr = document.getElementById(clrId);
      if (!inp) return;
      inp.addEventListener("input", () => { state.query = inp.value.trim(); render(); });
      if (clr) clr.addEventListener("click", () => { state.query = ""; render(); inp.focus(); });
    });
    // filters (sidebar + mobile chips + bottom nav)
    document.addEventListener("click", (e) => {
      const fbtn = e.target.closest("[data-filter]");
      if (fbtn) { setFilter(fbtn.dataset.filter); return; }
      const opener = e.target.closest("[data-open]");
      if (opener) { openDialog(opener.dataset.open); return; }
      const closer = e.target.closest("[data-close-dialog]");
      if (closer) { closeDialogs(); return; }
    });
    $$("dialog").forEach((d) => {
      d.addEventListener("click", (e) => { if (e.target === d) closeDialogs(); });
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDialogs(); });
    // refresh
    const rb = $("#refreshBtn");
    if (rb) rb.addEventListener("click", () => loadData(true));
    // install
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault(); state.deferredPrompt = e;
      const b = $("#nativeInstallBtn"); if (b) b.hidden = false;
      const note = $("#installNote"); if (note) note.textContent = "This device supports one-tap install. Tap Install now to add DealProof to your home screen.";
    });
    window.addEventListener("appinstalled", () => {
      state.deferredPrompt = null; closeDialogs(); toast("DealProof installed");
    });
    const nativeBtn = $("#nativeInstallBtn");
    if (nativeBtn) nativeBtn.addEventListener("click", async () => {
      if (!state.deferredPrompt) return;
      state.deferredPrompt.prompt();
      try { await state.deferredPrompt.userChoice; } catch {}
      state.deferredPrompt = null; closeDialogs();
    });
    // connectivity
    window.addEventListener("online", () => { loadData(true); });
    window.addEventListener("offline", () => { if (state.data) { state.source = "offline"; render(); } });
    // service worker (ignore on sandboxed hosts where registration is blocked)
    if ("serviceWorker" in navigator && location.protocol === "https:") {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("sw.js").catch(() => {});
      });
    }
    // subtle periodic relative-time refresh
    setInterval(() => { if (state.data) render(); }, 60000);
  }

  document.addEventListener("DOMContentLoaded", () => {
    wire();
    loadData(false);
  });
})();
