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
    archive: "Previous verified deals",
  };
  const state = {
    data: null, filter: "all", query: "", country: "all", sector: "all",
    source: "", deferredPrompt: null, facetKey: "",
  };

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

  function isArchived(deal) {
    if (typeof deal.archived === "boolean") return deal.archived;
    const gen = Date.parse(state.data && state.data.generated_at);
    const t = Date.parse(deal.first_seen || deal.date || "");
    return Number.isFinite(gen) && Number.isFinite(t) && gen - t > 8 * 86400000;
  }
  function matchesStatus(deal, f) {
    if (f === "all") return true;
    if (f === "archive") return isArchived(deal);
    if (f === "bids") return deal.status === "bid" || deal.status === "rejected";
    if (f === "official") return Number(deal.official_count || 0) > 0;
    return deal.status === f;
  }
  function matchesFacets(deal) {
    if (state.country !== "all") {
      const cs = Array.isArray(deal.countries) ? deal.countries : [];
      if (!cs.includes(state.country)) return false;
    }
    if (state.sector !== "all") {
      const ss = Array.isArray(deal.sectors) ? deal.sectors : [];
      if (!ss.includes(state.sector)) return false;
    }
    return true;
  }
  function matchesQuery(deal, q) {
    if (!q) return true;
    const a = deal.acquirer || {}, t = deal.target || {}, b = deal.brief || {};
    const hay = [
      deal.title, deal.verification, deal.kind, deal.status, deal.primary_source,
      ...(deal.figures || []), ...(deal.countries || []), ...(deal.sectors || []),
      a.name, a.description, a.country, t.name, t.description, t.country,
      b.overview, b.plain && b.plain.what, b.plain && b.plain.price,
      ...(deal.sources || []).flatMap((s) => [s.name, s.domain, s.title, s.label]),
    ].filter(Boolean).join(" ").toLowerCase();
    return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => hay.includes(w));
  }
  function visibleDeals() {
    const deals = (state.data && Array.isArray(state.data.deals)) ? state.data.deals : [];
    return deals.filter((d) => matchesStatus(d, state.filter) && matchesFacets(d) && matchesQuery(d, state.query))
      .sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
  }

  function populateFacets() {
    const data = state.data;
    if (!data) return;
    const key = `${data.generated_at || ""}|${(data.deals || []).length}`;
    if (state.facetKey === key) return;
    const all = Array.isArray(data.deals) ? data.deals : [];
    const countries = Array.from(new Set(all.flatMap((d) => d.countries || []).filter(Boolean)));
    const sectors = Array.from(new Set(all.flatMap((d) => d.sectors || []).filter(Boolean)));
    const order = (x) => (x.startsWith("Global") || x.startsWith("Other")) ? 1 : 0;
    countries.sort((a, b) => order(a) - order(b) || a.localeCompare(b));
    sectors.sort((a, b) => order(a) - order(b) || a.localeCompare(b));
    $$(".facet-select[data-facet='country']").forEach((sel) => {
      sel.innerHTML = `<option value="all">All countries</option>` + countries.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
      sel.value = countries.includes(state.country) ? state.country : "all";
    });
    $$(".facet-select[data-facet='sector']").forEach((sel) => {
      sel.innerHTML = `<option value="all">All sectors</option>` + sectors.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("");
      sel.value = sectors.includes(state.sector) ? state.sector : "all";
    });
    state.facetKey = key;
  }
  function syncFacets() {
    $$(".facet-select").forEach((sel) => { sel.value = state[sel.dataset.facet] || "all"; });
    const cf = $("#clearFilters");
    if (cf) cf.hidden = !(state.country !== "all" || state.sector !== "all");
  }
  function setFacet(kind, val) {
    state[kind] = val || "all";
    syncFacets();
    render();
  }
  function resetFilters() {
    state.filter = "all";
    state.query = "";
    state.country = "all";
    state.sector = "all";
    syncFacets();
    render();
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
    const geo = (deal.countries || []).filter((c) => c && !c.startsWith("Global")).slice(0, 2);
    const secs = (deal.sectors || []).filter((s) => s && !s.startsWith("Other")).slice(0, 2);
    const geoChips = geo.map((c) => `<span class="meta-chip geo">${esc(c)}</span>`).join("") + secs.map((s) => `<span class="meta-chip sector">${esc(s)}</span>`).join("");
    const archivedChip = isArchived(deal) ? `<span class="meta-chip archive-chip">Previous</span>` : "";
    const hasBrief = Boolean(deal.brief && deal.brief.plain && deal.brief.plain.what);
    return `<article class="deal-card" style="--i:${Math.min(i, 8)}" data-id="${esc(deal.id)}">
      <div class="card-top">
        <span class="status-chip status-${esc(st.cls)}"><i></i>${esc(st.label)}</span>
        ${archivedChip}
        <span class="verify-stamp" title="Verification: ${esc(deal.verification || "")}">${verifyIcon}${esc(deal.verification || "Verified")}</span>
        <time class="deal-date" datetime="${esc(deal.date || "")}" title="${esc(fmtDate(deal.date, true))}">${esc(relTime(deal.date))} · ${esc(fmtDate(deal.date))}</time>
      </div>
      <h2 class="deal-title"><button type="button" class="deal-title-btn" data-open-deal="${esc(deal.id)}" aria-label="Open full breakdown: ${esc(deal.title)}">${highlightMoney(deal.title)}<span class="arrow" aria-hidden="true">→</span></button></h2>
      <div class="deal-meta">
        ${figChips}
        ${deal.has_sec ? `<span class="meta-chip sec">SEC filing</span>` : ""}
        <span class="meta-chip kind">${esc(deal.kind || "Deal")}</span>
        ${geoChips}
        ${Number(deal.official_count || 0) > 0 && Number(deal.news_count || 0) > 0 ? `<span class="meta-chip">${esc(deal.official_count)} official · ${esc(deal.news_count)} news</span>` : `<span class="meta-chip">${esc(deal.news_count || sources.length)} credible outlets</span>`}
      </div>
      ${conflictBox}
      <div class="card-actions">
        <button type="button" class="deal-open-btn" data-open-deal="${esc(deal.id)}">${hasBrief ? "Read full breakdown" : "Open deal"} <span aria-hidden="true">→</span></button>
        <span class="card-action-note">Both sides, numbers, terms, sources and next steps</span>
      </div>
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
    populateFacets();
    const all = Array.isArray(data.deals) ? data.deals : [];
    const base = all.filter((d) => matchesQuery(d, state.query) && matchesFacets(d));
    const count = (f) => base.filter((d) => matchesStatus(d, f)).length;
    const counts = {
      all: base.length, announced: count("announced"), completed: count("completed"),
      approved: count("approved"), bids: count("bids"), official: count("official"), archive: count("archive"),
    };
    const ids = { all: ["countAll", "mCountAll"], announced: ["countAnnounced"], completed: ["countCompleted"], approved: ["countApproved"], bids: ["countBids"], official: ["countOfficial"], archive: ["countArchive"] };
    Object.entries(ids).forEach(([k, arr]) => arr.forEach((id) => { const el = document.getElementById(id); if (el) el.textContent = counts[k]; }));
    const shown = visibleDeals();
    const titleParts = [];
    titleParts.push(FILTER_TITLES[state.filter] || "Latest verified deals");
    if (state.country !== "all") titleParts.push(state.country);
    if (state.sector !== "all") titleParts.push(state.sector);
    $("#feedTitle").textContent = titleParts.join(" · ");
    $("#resultCount").textContent = `${shown.length} deal${shown.length === 1 ? "" : "s"}`;
    const list = $("#dealsList");
    if (shown.length) {
      list.innerHTML = shown.map(renderCard).join("");
    } else {
      list.innerHTML = `<div class="feed-empty"><h3>${all.length ? "No matching deals" : "No verified deals yet"}</h3>
        <p>${all.length ? "Try a different company name or clear the active filters. Only deals passing the two-source rule are listed." : "The collector refreshes every 30 minutes. No deal is shown until multiple credible sources agree or an official filing is matched with news."}</p>
        ${all.length ? `<button type="button" class="chrome-btn" id="emptyClear">Clear all filters</button>` : ""}</div>`;
    }
    const s = data.stats || {};
    const dealsCount = s.deals != null ? s.deals : all.length;
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    set("statDeals", fmtNum(dealsCount)); set("mStatDeals", fmtNum(dealsCount));
    const srcLinks = s.source_links != null ? s.source_links : all.reduce((n, d) => n + (d.sources || []).length, 0);
    const outletCount = s.outlets != null ? s.outlets : new Set(all.flatMap((d) => (d.sources || []).map((x) => x.domain))).size;
    set("statSources", fmtNum(srcLinks)); set("mStatSources", fmtNum(srcLinks));
    set("statOutlets", fmtNum(outletCount)); set("mStatOutlets", fmtNum(outletCount));
    set("statOfficial", fmtNum(s.official_deals != null ? s.official_deals : all.filter((d) => d.official_count > 0).length));
    const arc = s.archived_deals != null ? s.archived_deals : all.filter(isArchived).length;
    const rec = s.recent_deals != null ? s.recent_deals : (all.length - arc);
    set("statsWindow", arc ? `${rec} recent · ${arc} previous` : `Last ${data.window_days || 7} days`);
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
        `Last sweep: ${fmtDate(updated, true)}`, `Live window: last ${data.window_days || 7} days`,
        `${fmtNum(dealsCount)} verified deals (${fmtNum(rec)} recent, ${fmtNum(arc)} previous)`,
        `${fmtNum(srcLinks)} source links`, `${fmtNum(outletCount)} outlets`,
        `${fmtNum(s.leads_checked || 0)} leads checked`, `${fmtNum(s.relevance_filtered || 0)} M&A leads filtered`,
        "Refresh: every 30 min via GitHub Actions",
        "Deal briefings are assembled from source facts, not written by an AI model",
      ].map((x) => `<span>${esc(x)}</span>`).join("");
    }
    $$("#filterList .filter-btn").forEach((b) => b.classList.toggle("active", b.dataset.filter === state.filter));
    $$("#mobileChips .m-chip").forEach((b) => b.classList.toggle("active", b.dataset.filter === state.filter));
    $$(".bottom-nav .bn-item").forEach((b) => b.classList.toggle("active", b.dataset.filter && b.dataset.filter === state.filter));
    $$(".search-box input").forEach((inp) => { if (inp.value.trim() !== state.query) inp.value = state.query; });
    $$(".search-clear").forEach((b) => { b.hidden = !state.query; });
    syncFacets();
  }

  function partyCard(p, fallbackRole) {
    const hasName = Boolean(p && p.name);
    const name = hasName ? esc(p.name) : "Not named in the verified headlines";
    const role = esc((p && p.role) || fallbackRole);
    const desc = p && p.description
      ? esc(p.description)
      : "The verified sources don't describe this company yet. Open the filing or article links below for background.";
    const tags = [];
    if (p && p.country) tags.push(p.country);
    (p && Array.isArray(p.sectors) ? p.sectors : []).forEach((s) => { if (s && !tags.includes(s)) tags.push(s); });
    const descSrc = p && p.description ? (
      p.description_source === "Wikipedia" && p.description_url
        ? `<p class="party-desc-src">Background from <a href="${esc(safeUrl(p.description_url))}" target="_blank" rel="noopener noreferrer">Wikipedia ↗</a></p>`
        : p.description_source === "Linked sources"
          ? `<p class="party-desc-src">Taken from the linked sources below.</p>`
          : ""
    ) : "";
    return `<div class="party-card ${hasName ? "" : "party-missing"}">
      <div class="party-role">${role}</div>
      <h4>${name}</h4>
      <p class="party-desc">${desc}</p>
      ${descSrc}
      ${tags.length ? `<div class="party-tags">${tags.map((t) => `<span class="meta-chip">${esc(t)}</span>`).join("")}</div>` : ""}
    </div>`;
  }

  function quoteSection(title, subtitle, quotes, emptyText) {
    const rows = (quotes || []).map((q) => `<blockquote class="source-quote">
      <p>“${esc(q.text)}”</p>
      <cite>${q.url ? `<a href="${esc(safeUrl(q.url))}" target="_blank" rel="noopener noreferrer">${esc(q.source || "Source")} ↗</a>` : esc(q.source || "Source")}</cite>
    </blockquote>`).join("");
    return `<section class="brief-section">
      <h3>${esc(title)}</h3>
      ${subtitle ? `<p class="brief-section-sub">${esc(subtitle)}</p>` : ""}
      ${rows || `<div class="brief-empty">${esc(emptyText || "The linked sources do not add more detail here yet.")}</div>`}
    </section>`;
  }

  function numbersSection(brief) {
    const rows = Array.isArray(brief.numbers) ? brief.numbers : [];
    if (!rows.length) {
      return `<section class="brief-section">
        <h3>Numbers, terms and structure</h3>
        <p class="brief-section-sub">Every figure below comes from a linked source, unless marked calculated.</p>
        <div class="brief-empty">The linked sources do not quote a price, stake, per-share value or closing figure for this deal yet. Check the receipts below for updates.</div>
      </section>`;
    }
    const html = rows.map((n) => {
      const quote = n.quote ? `<p class="num-quote">“${esc(n.quote)}”</p>` : "";
      const src = n.quote && n.url
        ? `<p class="num-src"><a href="${esc(safeUrl(n.url))}" target="_blank" rel="noopener noreferrer">${esc(n.source || "Source")} ↗</a></p>`
        : "";
      const note = n.note ? `<p class="num-note">${esc(n.note)}</p>` : "";
      return `<div class="num-item${n.computed ? " computed" : ""}">
        <div class="num-label">${esc(n.label || "Detail")}</div>
        <div class="num-main">
          <div class="num-value">${esc(n.value || "")}</div>
          ${note}${quote}${src}
        </div>
      </div>`;
    }).join("");
    return `<section class="brief-section">
      <h3>Numbers, terms and structure</h3>
      <p class="brief-section-sub">Every figure below comes from a linked source, unless marked calculated. Nothing is converted or guessed.</p>
      <div class="numbers-list">${html}</div>
    </section>`;
  }

  function renderDealDialog(deal) {
    const st = STATUS[deal.status] || { label: deal.status || "Update", cls: "announced" };
    const brief = deal.brief || {};
    const plain = brief.plain || {};
    const a = deal.acquirer || {};
    const t = deal.target || {};
    const sources = Array.isArray(deal.sources) ? deal.sources : [];
    const figures = Array.isArray(deal.figures) ? deal.figures : [];
    const countries = (deal.countries || []).filter(Boolean);
    const sectors = (deal.sectors || []).filter(Boolean);
    $("#dealDialogKicker").innerHTML = `<span class="status-chip status-${esc(st.cls)}"><i></i>${esc(st.label)}</span><span class="kicker-sep">·</span>${esc(deal.verification || "Verified")}<span class="kicker-sep">·</span>${esc(fmtDate(deal.date))}`;
    $("#dealDialogTitle").innerHTML = highlightMoney(deal.title);

    const fact = (label, value) => value ? `<div class="fact"><span class="fact-label">${esc(label)}</span><span class="fact-value">${esc(value)}</span></div>` : "";
    const facts = [
      fact("Status", st.label),
      fact("Deal type", deal.kind || "Deal"),
      fact("Figures quoted in headlines", figures.length ? figures.slice(0, 4).join(" · ") : "Not quoted in the verified sources"),
      fact("Number conflict", deal.figure_conflict ? "Sources quote different figures; none are averaged" : ""),
      fact("Stake covered", brief.stake || ""),
      fact("Country / region mentioned", countries.length ? countries.join(", ") : ""),
      fact("Sector", sectors.length ? sectors.join(", ") : ""),
      fact("Sources checked", sources.length ? `${sources.length} (${Number(deal.official_count || 0)} official, ${Number(deal.news_count || 0)} news)` : ""),
      fact("Latest update", fmtDate(deal.date, true)),
      fact("First reported", fmtDate(deal.first_seen || deal.date, true)),
      fact("Verification", deal.verification || ""),
    ].filter(Boolean).join("");

    const sourceLinks = sources.map((s) => `<li class="receipt-link"><a href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener noreferrer">${esc(s.title || s.name)} ↗</a><span class="h-meta">${esc(s.name)} · ${esc(s.label || s.tier || "Source")} · ${esc(fmtDate(s.published, true))}</span></li>`).join("");
    const overviewHtml = brief.overview ? `<section class="brief-section">
      <h3>What the sources say</h3>
      <blockquote class="source-quote"><p>“${esc(brief.overview)}”</p><cite>${esc(brief.overview_source || "Linked source")}</cite></blockquote>
    </section>` : "";
    const numbersHtml = numbersSection(brief);
    const termsHtml = (brief.terms && brief.terms.length) ? quoteSection("Terms and structure in the filing or release", "Quoted directly from the source. Figures are not converted or estimated.", brief.terms) : "";
    const nextQuotes = brief.next_steps || [];
    const nextHtml = nextQuotes.length
      ? quoteSection("What happens next", "Timing, approvals and closing conditions mentioned in the sources.", nextQuotes)
      : `<section class="brief-section"><h3>What happens next</h3><div class="brief-empty">${esc(plain.status_plain || "The sources do not list a closing date or next step yet.")}</div></section>`;
    const rationaleHtml = quoteSection("Why they say they're doing it", "Quoted from the companies or the reporting. No motive is invented.", brief.rationale, "The linked sources reviewed do not state a strategic rationale yet. The facts above are what they do say.");
    const detailsHtml = (brief.details && brief.details.length)
      ? quoteSection("More detail from the sources", "Extra facts from the same pages, including financial figures, background and deal mechanics.", brief.details)
      : "";

    $("#dealDialogBody").innerHTML = `
      <section class="brief-verdict">
        <div class="brief-line">${esc(plain.what || deal.title)}</div>
        <div class="brief-price">${esc(plain.price || "")}</div>
        <p class="brief-explain">${esc(plain.status_plain || "")} ${esc(plain.kind_plain || "")}</p>
      </section>

      <section class="brief-section">
        <h3>Both sides of the deal</h3>
        <p class="brief-section-sub">The buyer (acquirer) is paying for the deal. The target is the company, stake or asset being bought. Roles are inferred from the verified headlines.</p>
        <div class="party-grid">
          ${partyCard(a, "Acquirer / buyer")}
          ${partyCard(t, "Target / seller")}
        </div>
      </section>

      ${numbersHtml}

      <section class="brief-section">
        <h3>Deal snapshot</h3>
        <div class="fact-grid">${facts}</div>
      </section>

      ${overviewHtml}
      ${termsHtml}
      ${rationaleHtml}
      ${nextHtml}
      ${detailsHtml}

      <section class="brief-section">
        <h3>Receipts</h3>
        <p class="brief-section-sub">Every claim above comes from these links. Open them to read the original filing, release or article.</p>
        <ul class="receipt-links">${sourceLinks}</ul>
        <div class="sheet-foot deal-foot">
          <a class="chrome-btn" href="${esc(safeUrl(deal.primary_url))}" target="_blank" rel="noopener noreferrer">Open original source ↗</a>
          <button type="button" class="ghost-btn" data-close-dialog>Back to deals</button>
        </div>
      </section>

      <p class="sheet-note">Plain-English summary assembled from the verified fields above. Company descriptions and quotes are copied from linked sources. This is headline-level verification, not investment or legal advice.</p>
    `;
  }

  function openDeal(id) {
    const deals = (state.data && state.data.deals) || [];
    const deal = deals.find((d) => d.id === id);
    if (!deal) return;
    renderDealDialog(deal);
    openDialog("dealDialog");
    const dlg = $("#dealDialog");
    if (dlg) dlg.scrollTop = 0;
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
    if (!el) return;
    if (!text) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false; el.textContent = text;
  }

  async function loadData(manual = false) {
    const btn = $("#refreshBtn");
    if (manual) {
      if (btn) btn.classList.add("spinning");
      try {
        const live = await fetchJSON(LIVE_DATA + "?t=" + Date.now(), 12000);
        state.data = live; state.source = "live";
        warn("");
        render();
        toast("Feed refreshed from live source");
      } catch (e) {
        if (state.data) { toast("Live refresh failed. Showing the saved snapshot."); warn("Live feed unreachable right now. Showing the last saved snapshot."); }
        else { await loadInitial(); }
      } finally { if (btn) btn.classList.remove("spinning"); }
      return;
    }
    await loadInitial();
  }

  async function loadInitial() {
    const fresh = (u) => u + "?t=" + Date.now();
    const [localRes, liveRes] = await Promise.allSettled([fetchJSON(fresh(LOCAL_DATA), 8000), fetchJSON(fresh(LIVE_DATA), 9000)]);
    if (liveRes.status === "fulfilled" || localRes.status === "fulfilled") {
      const candidates = [];
      if (liveRes.status === "fulfilled") candidates.push({ d: liveRes.value, src: "live" });
      if (localRes.status === "fulfilled") candidates.push({ d: localRes.value, src: "local" });
      candidates.sort((a, b) => (Date.parse(b.d.generated_at) || 0) - (Date.parse(a.d.generated_at) || 0));
      const pick = candidates[0];
      state.data = pick.d;
      state.source = pick.src === "live" ? "live" : "local";
      warn(pick.src === "live" ? "" : (navigator.onLine ? "Live data source is unreachable right now. Showing the bundled snapshot." : "You are offline. Showing the saved snapshot."));
    } else if (!state.data) {
      state.source = "offline";
      $("#dealsList").innerHTML = `<div class="feed-empty"><h3>Couldn’t load the feed</h3><p>Check your connection, then tap refresh. The last verified snapshot is still available if this app has been opened before.</p></div>`;
      const lt = $("#liveText"); if (lt) lt.textContent = "Offline · no snapshot";
      warn("Could not load the deal feed. Check your connection and tap refresh.");
      return;
    }
    render();
  }

  let toastTimer = null;
  function toast(msg) {
    const el = $("#toast");
    if (!el) return;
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

  function setFilter(f) {
    state.filter = f;
    render();
    if (window.innerWidth <= 960) {
      const feed = $(".feed-head");
      if (feed) { const y = feed.getBoundingClientRect().top + window.scrollY - 125; if (window.scrollY > y) window.scrollTo({ top: y, behavior: "smooth" }); }
    }
  }

  function wire() {
    document.addEventListener("click", (e) => {
      if (e.target.closest("#emptyClear")) { resetFilters(); return; }
      const dealBtn = e.target.closest("[data-open-deal]");
      if (dealBtn) { openDeal(dealBtn.dataset.openDeal); return; }
      // Clicking anywhere else on a card opens the in-app breakdown. Real
      // links and controls keep their own behavior.
      if (e.target.closest("a, summary, input, select, textarea, label")) return;
      const card = e.target.closest(".deal-card[data-id]");
      if (card) { openDeal(card.dataset.id); return; }
      const fbtn = e.target.closest("[data-filter]");
      if (fbtn) { setFilter(fbtn.dataset.filter); return; }
      const opener = e.target.closest("[data-open]");
      if (opener) { openDialog(opener.dataset.open); return; }
      const closer = e.target.closest("[data-close-dialog]");
      if (closer) { closeDialogs(); return; }
    });
    document.addEventListener("change", (e) => {
      const sel = e.target.closest(".facet-select");
      if (sel) setFacet(sel.dataset.facet, sel.value);
    });
    const cf = $("#clearFilters");
    if (cf) cf.addEventListener("click", () => { state.country = "all"; state.sector = "all"; syncFacets(); render(); });
    $$(".search-box input").forEach((inp) => {
      inp.addEventListener("input", () => { state.query = inp.value.trim(); render(); });
    });
    $$(".search-clear").forEach((btn) => {
      btn.addEventListener("click", () => { state.query = ""; const first = $(".search-box input"); if (first) first.focus(); render(); });
    });
    $$("dialog").forEach((d) => {
      d.addEventListener("click", (e) => { if (e.target === d) closeDialogs(); });
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDialogs(); });
    const rb = $("#refreshBtn");
    if (rb) rb.addEventListener("click", () => loadData(true));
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
    window.addEventListener("online", () => { loadData(true); });
    window.addEventListener("offline", () => { if (state.data) { state.source = "offline"; render(); } });
    if ("serviceWorker" in navigator && location.protocol === "https:") {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("sw.js?v=6").catch(() => {});
      });
    }
    setInterval(() => { if (state.data) render(); }, 60000);
  }

  document.addEventListener("DOMContentLoaded", () => {
    wire();
    loadData(false);
  });
})();
