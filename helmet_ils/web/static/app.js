const I18N = {
  "en-gb": {
    notice_badge: "Notice",
    dismiss: "Dismiss",
    search_btn: "Search",
    adv_btn: "Advanced",
    tab_discovery: "Discovery & Collections",
    tab_circulation: "Circulation & My Account",
    tab_acquisitions: "Serials & Acquisitions",
    tab_migration: "Sierra ILS Migration",
    tab_services: "Libraries, Events & Help",
    top_searches: "Top Searches:",
    featured_collections: "Featured Digital Collections",
    refine_results: "Narrow Search",
  },
  fi: {
    notice_badge: "Tiedote",
    dismiss: "Sulje",
    search_btn: "Hae",
    adv_btn: "Tarkennettu",
    tab_discovery: "Haku & Kokoelmat",
    tab_circulation: "Lainaus & Oma tili",
    tab_acquisitions: "Lehdet & Hankinta",
    tab_migration: "Sierra-migraatio",
    tab_services: "Kirjastot, Tapahtumat & Apu",
    top_searches: "Suositut haut:",
    featured_collections: "Digitaaliset kokoelmat",
    refine_results: "Rajaa hakua",
  },
  sv: {
    notice_badge: "Meddelande",
    dismiss: "Stäng",
    search_btn: "Sök",
    adv_btn: "Utökad",
    tab_discovery: "Sök & Samlingar",
    tab_circulation: "Utlåning & Mitt konto",
    tab_acquisitions: "Tidskrifter & Förvärv",
    tab_migration: "Sierra-migrering",
    tab_services: "Bibliotek, Evenemang & Hjälp",
    top_searches: "Populära sökningar:",
    featured_collections: "Digitala samlingar",
    refine_results: "Begränsa sökning",
  },
};

const state = {
  query: "",
  searchType: "allfields",
  scope: "everything",
  matchMode: "and",
  sort: "relevance",
  viewMode: "detailed",
  yearFrom: "",
  yearTo: "",
  onlineOnly: false,
  facets: {},
  lang: "en-gb",
  loggedInSession: null,
};

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data;
}

function applyTranslations(lang) {
  state.lang = lang;
  const dict = I18N[lang] || I18N["en-gb"];
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.dataset.i18n;
    if (dict[key]) el.textContent = dict[key];
  });
}

function buildSearchParams() {
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  params.set("in", state.scope);
  params.set("type", state.searchType);
  params.set("match_mode", state.matchMode);
  params.set("sort", state.sort);
  if (state.yearFrom) params.set("year_from", state.yearFrom);
  if (state.yearTo) params.set("year_to", state.yearTo);
  if (state.onlineOnly) params.set("online_only", "1");
  const fa = Object.entries(state.facets)
    .filter(([, v]) => Boolean(v))
    .map(([k, v]) => `${k}:${v}`)
    .join("|");
  if (fa) params.set("fa", fa);
  return params;
}

function getCollectionArtSvg(slug) {
  if (slug === "helsinki-maritime-maps") {
    return `<svg viewBox="0 0 280 96" fill="none"><rect width="280" height="96" fill="#E0F2FE"/><path d="M0 72Q45 60 90 72T180 72T280 72V96H0Z" fill="#7DD3FC"/><path d="M110 58L142 20L154 58Z" fill="#F59E0B"/><path d="M98 62H164L154 74H108Z" fill="#4F46E5"/><circle cx="232" cy="28" r="14" fill="#FDE047"/></svg>`;
  }
  if (slug === "finnish-literary-heritage") {
    return `<svg viewBox="0 0 280 96" fill="none"><rect width="280" height="96" fill="#FEF3C7"/><rect x="44" y="24" width="46" height="56" rx="8" fill="#EC4899"/><rect x="96" y="18" width="50" height="62" rx="8" fill="#4F46E5"/><rect x="152" y="28" width="46" height="52" rx="8" fill="#0D9488"/><path d="M228 24L233 34L244 35L236 43L238 54L228 48L218 54L220 43L212 35L223 34Z" fill="#F59E0B"/></svg>`;
  }
  return `<svg viewBox="0 0 280 96" fill="none"><rect width="280" height="96" fill="#EEF2FF"/><path d="M36 74C88 30 192 30 244 74Z" fill="#818CF8"/><rect x="64" y="54" width="152" height="24" rx="8" fill="#4F46E5"/><circle cx="222" cy="26" r="12" fill="#FBBF24"/><rect x="92" y="60" width="22" height="12" rx="3" fill="#FFFDF7"/><rect x="128" y="60" width="22" height="12" rx="3" fill="#FFFDF7"/><rect x="164" y="60" width="22" height="12" rx="3" fill="#FFFDF7"/></svg>`;
}

function getFormatCoverSvg(scope) {
  if (scope === "maps") {
    return `<svg viewBox="0 0 76 92" fill="none"><rect width="76" height="92" fill="#E0F2FE"/><path d="M12 22L28 16L48 22L64 16V70L48 76L28 70L12 76V22Z" fill="#0EA5E9"/><circle cx="46" cy="40" r="9" fill="#FDE047"/><path d="M24 38Q34 52 46 40" stroke="#FFFFFF" stroke-width="2.5" stroke-dasharray="3 3"/></svg>`;
  }
  if (scope === "periodicals" || scope === "newspapers") {
    return `<svg viewBox="0 0 76 92" fill="none"><rect width="76" height="92" fill="#FCE7F3"/><rect x="12" y="14" width="52" height="64" rx="8" fill="#EC4899"/><rect x="18" y="22" width="40" height="14" rx="4" fill="#FFFFFF"/><rect x="18" y="42" width="18" height="26" rx="4" fill="#FDE68A"/><rect x="40" y="42" width="18" height="10" rx="3" fill="#FBCFE8"/><rect x="40" y="56" width="18" height="12" rx="3" fill="#FBCFE8"/></svg>`;
  }
  if (scope === "notated-music") {
    return `<svg viewBox="0 0 76 92" fill="none"><rect width="76" height="92" fill="#F3E8FF"/><path d="M28 60V24L54 18V54" stroke="#7C3AED" stroke-width="4.5" stroke-linecap="round"/><circle cx="22" cy="60" r="8" fill="#7C3AED"/><circle cx="48" cy="54" r="8" fill="#EC4899"/><circle cx="56" cy="24" r="4" fill="#FBBF24"/></svg>`;
  }
  if (scope === "audio") {
    return `<svg viewBox="0 0 76 92" fill="none"><rect width="76" height="92" fill="#CCFBF1"/><path d="M16 52A22 22 0 0 1 60 52" stroke="#0D9488" stroke-width="5" stroke-linecap="round"/><rect x="13" y="48" width="11" height="22" rx="5" fill="#0D9488"/><rect x="52" y="48" width="11" height="22" rx="5" fill="#0D9488"/><circle cx="38" cy="24" r="5" fill="#F59E0B"/></svg>`;
  }
  return `<svg viewBox="0 0 76 92" fill="none"><rect width="76" height="92" fill="#EEF2FF"/><rect x="14" y="14" width="48" height="64" rx="8" fill="#4F46E5"/><rect x="14" y="14" width="10" height="64" rx="3" fill="#3730A3"/><rect x="30" y="24" width="24" height="14" rx="4" fill="#FDE68A"/><rect x="30" y="46" width="24" height="6" rx="3" fill="#C7D2FE"/><rect x="30" y="56" width="18" height="6" rx="3" fill="#C7D2FE"/></svg>`;
}

async function loadInitial() {
  const [health, notices, branches, collections] = await Promise.all([
    api("/healthz"),
    api("/api/notices"),
    api("/api/branches"),
    api("/collections/"),
  ]);

  document.getElementById("deploy-pill").textContent =
    `Mode: ${health.deploy_mode} · ${health.title_count} titles`;

  if (notices.notices.length > 0) {
    const n = notices.notices[0];
    document.getElementById("notice-text").textContent = `${n.title}: ${n.message}`;
  }

  document.querySelectorAll(".branch-select").forEach((sel) => {
    sel.innerHTML = branches.branches
      .map((b) => `<option value="${b.code}">${b.city} — ${b.name} (${b.code})</option>`)
      .join("");
  });

  document.getElementById("collections-grid").innerHTML = collections.collections
    .map(
      (c) => `
      <div class="card collection-card">
        <div class="collection-art" aria-hidden="true">${getCollectionArtSvg(c.slug)}</div>
        <div><span class="badge badge-accent">${c.curator_city}</span></div>
        <h3 style="margin:0">${c.title}</h3>
        <p class="muted" style="margin:0">${c.description}</p>
        <div>
          <button class="btn btn-ghost btn-sm" onclick="filterByCollection('${c.slug}')">
            Explore (${c.item_count} items)
          </button>
        </div>
      </div>`
    )
    .join("");

  document.getElementById("sierra-json").value = JSON.stringify(
    {
      bibs: [
        {
          sierra_bib_id: "b200100",
          title: "Espoo Innovation & Coastal Trails",
          creator: "Espoo Cultural Office",
          format_scope: "books",
          language: "en",
          publication_year: 2026,
          isbn_issn: "978-952-99-1001-0",
          subjects: ["Espoo", "Urban History"],
        },
      ],
      patrons: [
        {
          sierra_patron_id: "p200100",
          card_number: "HELMET-2001",
          full_name: "Olli Järvinen",
          email: "olli@example.fi",
          municipality: "Vantaa",
          home_branch: "VAN-TIKK",
        },
      ],
      items: [
        {
          sierra_item_id: "i200100",
          sierra_bib_id: "b200100",
          barcode: "ESP-200100",
          branch: "ESP-OMENA",
        },
      ],
    },
    null,
    2
  );

  await runSearch();
  await refreshOperations();
}

window.filterByCollection = async (slug) => {
  state.facets.collection = slug;
  await runSearch();
};

window.quickBrowseScope = async (scope) => {
  state.scope = scope;
  state.onlineOnly = false;
  document.getElementById("scope-select").value = scope;
  document.getElementById("adv-online-only").checked = false;
  await runSearch();
};

window.quickOnlineOnly = async () => {
  state.onlineOnly = !state.onlineOnly;
  document.getElementById("adv-online-only").checked = state.onlineOnly;
  await runSearch();
};

window.openBrowseIndex = async () => {
  const data = await api("/api/browse?by=topic");
  openModal(
    "Browse the Catalogue (Finna Index)",
    `
    <div class="btn-row mb-md">
      <button class="btn btn-ghost btn-sm" onclick="switchBrowse('topic')">Topics</button>
      <button class="btn btn-ghost btn-sm" onclick="switchBrowse('author')">Authors</button>
      <button class="btn btn-ghost btn-sm" onclick="switchBrowse('genre')">Genres</button>
      <button class="btn btn-ghost btn-sm" onclick="switchBrowse('city')">Cities</button>
    </div>
    <div id="browse-entries">${renderBrowseEntries(data)}</div>
    `
  );
};

function renderBrowseEntries(data) {
  return data.entries
    .map((e) => `<button class="chip" style="margin:0.2rem" onclick="applyBrowse('${e.value.replace(/'/g, "\\'")}')">${e.value} (${e.count})</button>`)
    .join("");
}

window.switchBrowse = async (by) => {
  const data = await api(`/api/browse?by=${by}`);
  document.getElementById("browse-entries").innerHTML = renderBrowseEntries(data);
};

window.applyBrowse = async (term) => {
  document.getElementById("modal-backdrop").classList.add("hidden");
  state.query = term;
  document.getElementById("search-input").value = term;
  await runSearch();
};

function activateTab(tabName) {
  document.querySelectorAll(".nav-tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
}

async function queryLiveFinnaHelmet({ lookfor, type = "AllFields", format = "", limit = 6, lng = "en-gb" }) {
  const proxyParams = new URLSearchParams({
    lookfor,
    type,
    format,
    limit: String(limit),
    lng,
  });
  try {
    return await api(`/api/finna/live-search?${proxyParams.toString()}`);
  } catch {
    // Cloud egress IPs (e.g., Render) may get 403 from api.finna.fi WAF;
    // api.finna.fi supports Access-Control-Allow-Origin: * for direct browser CORS requests.
    const corsParams = new URLSearchParams({
      lookfor,
      type,
      limit: String(limit),
      lng,
    });
    corsParams.append("filter[]", 'building:"0/Helmet/"');
    corsParams.append("facet[]", "format");
    corsParams.append("facet[]", "building");
    if (format) corsParams.append("filter[]", `format:"${format}"`);
    const res = await fetch(`https://api.finna.fi/api/v1/search?${corsParams.toString()}`, {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) throw new Error(`Finna API returned HTTP ${res.status}`);
    return await res.json();
  }
}

async function runSearch() {
  const params = buildSearchParams();
  const data = await api(`/search/?${params.toString()}`);

  document.getElementById("trending-chips").innerHTML = (data.trending_searches || [])
    .map((term) => `<button class="chip" type="button" onclick="quickSearch('${term}')">${term}</button>`)
    .join("");

  document.getElementById("results-count").textContent =
    `Catalog Results (${data.pagination.total_results})`;
  const fa = params.get("fa");
  document.getElementById("active-filter-label").textContent =
    `Scope: ${data.scope} · Field: ${data.search_type}${data.online_only ? " · Online only" : ""}${fa ? ` · Filters: ${fa}` : ""}`;

  const facetHtml = Object.entries(data.facets || {})
    .map(([group, buckets]) => {
      if (!buckets.length) return "";
      return `
        <div class="facet-group">
          <h4>${group}</h4>
          ${buckets
            .map(
              (b) => `
              <button class="facet-btn ${state.facets[group] === b.value ? "selected" : ""}"
                      type="button"
                      onclick="toggleFacet('${group}', '${b.value.replace(/'/g, "\\'")}')">
                <span>${b.value}</span><span>${b.count}</span>
              </button>`
            )
            .join("")}
        </div>`;
    })
    .join("");
  document.getElementById("facet-groups").innerHTML = facetHtml || `<p class="muted">No facets.</p>`;

  if (data.results.length) {
    document.getElementById("results-list").innerHTML = data.results
      .map((r) => {
        const compact = state.viewMode === "compact";
        return `
          <div class="result-card">
            <div class="result-cover" aria-hidden="true">${getFormatCoverSvg(r.format_scope)}</div>
            <div class="result-body">
              <div style="display:flex;justify-content:space-between;gap:0.5rem;align-items:start;">
                <div>
                  <strong>${r.title}</strong>
                  <div class="muted">${r.creator} · ${r.publication_year || "n.d."} · ${r.isbn_issn || ""} · Shelf: ${r.shelfmark || "—"}</div>
                </div>
                <span class="badge ${r.available_copies > 0 ? "badge-ok" : ""}">
                  ${r.available_copies}/${r.total_copies} available
                </span>
              </div>
              ${compact ? "" : `<p>${r.summary || ""}</p>`}
              <div class="result-meta">
                <span class="badge badge-accent">${r.format_label}</span>
                <span class="badge">${r.language.toUpperCase()}</span>
                ${r.genre ? `<span class="badge">${r.genre}</span>` : ""}
                ${r.available_online ? `<span class="badge badge-ok">Online</span>` : ""}
                ${(r.cities || []).map((c) => `<span class="badge">${c}</span>`).join("")}
              </div>
              <div class="btn-row">
                <button class="btn btn-ghost btn-sm" type="button" onclick="inspectItem(${r.id})">Details, Holdings &amp; MARC</button>
                <button class="btn btn-sunny btn-sm" type="button" onclick="quickHold(${r.id})">Place Hold</button>
                <button class="btn btn-ghost btn-sm" type="button" onclick="saveToList(${r.id})">Save to List</button>
                ${r.iiif_manifest_url ? `<button class="btn btn-ghost btn-sm" type="button" onclick="inspectIiif('${r.iiif_manifest_url}')">IIIF Manifest</button>` : ""}
              </div>
            </div>
          </div>`;
      })
      .join("");
    return;
  }

  // No local match: automatically check live Helmet Finna API (3M+ items) if a query was entered
  const container = document.getElementById("results-list");
  container.innerHTML = `<div class="card" style="text-align:center">
    <svg viewBox="0 0 120 80" width="120" height="80" fill="none" aria-hidden="true">
      <circle cx="60" cy="40" r="32" fill="#EEF2FF"/>
      <circle cx="49" cy="36" r="7" fill="#FFFFFF" stroke="#4F46E5" stroke-width="2.5"/>
      <circle cx="71" cy="36" r="7" fill="#FFFFFF" stroke="#4F46E5" stroke-width="2.5"/>
      <circle cx="49" cy="36" r="2.5" fill="#1E1B4B"/>
      <circle cx="71" cy="36" r="2.5" fill="#1E1B4B"/>
      <path d="M56 44L64 44L60 50Z" fill="#F59E0B"/>
    </svg>
    <p class="muted">${state.query ? `No local matches for "${state.query}" — checking live Helmet Finna Open API (api.finna.fi)...` : "No matching materials found! Clear filters or try another adventure."}</p>
  </div>`;

  if (state.query) {
    try {
      const liveTypeMap = { allfields: "AllFields", title: "Title", author: "Author", subject: "Subject", isbn: "AllFields" };
      const live = await queryLiveFinnaHelmet({
        lookfor: state.query,
        type: liveTypeMap[state.searchType] || "AllFields",
        limit: 6,
        lng: state.lang,
      });
      window._lastLiveFinnaRecords = live.records || [];
      if (window._lastLiveFinnaRecords.length > 0) {
        document.getElementById("results-count").textContent =
          `Live Helmet Finna Results (${live.resultCount} matches)`;
        container.innerHTML = window._lastLiveFinnaRecords
          .map(
            (rec, idx) => `
            <div class="result-card">
              <div class="result-cover" aria-hidden="true">${getFormatCoverSvg("books")}</div>
              <div class="result-body">
                <div style="display:flex;justify-content:space-between;gap:0.5rem;align-items:start;">
                  <div>
                    <strong>${rec.title}</strong>
                    <div class="muted">${(rec.nonPresenterAuthors || []).map((a) => a.name).join(", ") || "Helmet Consortium"} · ${rec.year || "n.d."} · <code>${rec.id}</code></div>
                  </div>
                  <span class="badge badge-sunny">Live Helmet Finna</span>
                </div>
                <div class="result-meta">
                  ${(rec.formats || []).slice(0, 1).map((f) => `<span class="badge badge-accent">${f.translated}</span>`).join("")}
                  ${(rec.languages || []).map((l) => `<span class="badge">${l.toUpperCase()}</span>`).join("")}
                </div>
                <div class="btn-row">
                  <button class="btn btn-sunny btn-sm" type="button" onclick="importLiveFinnaRecord(${idx})">Import &amp; Borrow Locally</button>
                </div>
              </div>
            </div>`
          )
          .join("");
      }
    } catch {
      // Keep friendly empty state if offline
    }
  }
}

window.quickSearch = async (term) => {
  state.query = term;
  document.getElementById("search-input").value = term;
  await runSearch();
};

window.toggleFacet = async (group, val) => {
  if (state.facets[group] === val) delete state.facets[group];
  else state.facets[group] = val;
  await runSearch();
};

window.quickHold = async (titleId) => {
  const card = state.loggedInSession ? state.loggedInSession.patron.card_number : "HELMET-1001";
  const branch = state.loggedInSession ? state.loggedInSession.patron.home_branch : "HEL-OODI";
  try {
    const hold = await api("/api/reservations", {
      method: "POST",
      body: JSON.stringify({ title_id: titleId, card_number: card, pickup_branch: branch }),
    });
    openModal("Reservation Placed", `<p>Hold <strong>#${hold.id}</strong> placed for card <code>${card}</code> at pickup branch <strong>${branch}</strong>.</p>`);
    await refreshOperations();
  } catch (err) {
    openModal("Reservation Notice", `<p>${err.message}</p>`);
  }
};

window.saveToList = async (titleId) => {
  const card = state.loggedInSession ? state.loggedInSession.patron.card_number : "HELMET-1001";
  const res = await api("/api/lists", {
    method: "POST",
    body: JSON.stringify({ card_number: card, title_id: titleId, list_name: "Favorites" }),
  });
  if (state.loggedInSession) await refreshLoggedInAccount();
  openModal("Saved to Reading List", `<p>Title #${titleId} saved to <strong>${res.list_name}</strong> for card <code>${card}</code>.</p>`);
};

window.inspectItem = async (id) => {
  const item = await api(`/item/${id}/`);
  const renderRecordModal = () => `
    <div class="record-tabs">
      <button class="record-tab active" onclick="switchRecordTab(this, 'rec-holdings')">Holdings (${item.holdings.length})</button>
      <button class="record-tab" onclick="switchRecordTab(this, 'rec-feedback')">Comments &amp; Rating (${item.feedback.rating_count})</button>
      <button class="record-tab" onclick="switchRecordTab(this, 'rec-marc')">Staff / MARC21 (&lt;/&gt;)</button>
      <button class="record-tab" onclick="switchRecordTab(this, 'rec-cite')">Cite &amp; Export</button>
    </div>

    <div id="rec-holdings" class="rec-pane">
      <p>${item.summary}</p>
      <p class="muted">Rights: ${item.rights_statement} · Shelfmark: ${item.shelfmark} · Active Holds: ${item.active_holds}</p>
      <table>
        <thead><tr><th>Barcode</th><th>City</th><th>Branch</th><th>Shelf</th><th>Status</th><th>Due</th></tr></thead>
        <tbody>
          ${item.holdings
            .map(
              (h) => `<tr><td>${h.barcode}</td><td>${h.city}</td><td>${h.branch_name}</td><td>${h.shelf_location}</td><td>${h.status}</td><td>${h.due_at ? h.due_at.slice(0, 10) : "—"}</td></tr>`
            )
            .join("")}
        </tbody>
      </table>
      <div class="btn-row mt-md">
        <button class="btn btn-primary btn-sm" onclick="quickHold(${item.id})">Place Hold</button>
        <button class="btn btn-ghost btn-sm" onclick="saveToList(${item.id})">Save to List</button>
      </div>
    </div>

    <div id="rec-feedback" class="rec-pane hidden">
      <p><strong>Finna Average Rating:</strong> ${item.feedback.average_rating ?? "No ratings yet"} / 5</p>
      <form id="feedback-form" class="stack-form mb-md" onsubmit="submitFeedback(event, ${item.id})">
        <label>Your Name <input name="patron_name" value="${state.loggedInSession ? state.loggedInSession.patron.full_name : "Helmet Reader"}" required /></label>
        <label>Rating (1–5) <input name="rating" type="number" min="1" max="5" value="5" required /></label>
        <label>Comment <input name="comment" placeholder="Share a review or shelf tip" /></label>
        <button class="btn btn-primary btn-sm" type="submit">Post Rating &amp; Comment</button>
      </form>
      ${item.feedback.comments
        .map((c) => `<div class="muted" style="padding:0.35rem 0;border-top:1px solid var(--border-default)"><strong>${c.patron_name}</strong> (${c.rating || "—"}/5): ${c.comment}</div>`)
        .join("")}
    </div>

    <div id="rec-marc" class="rec-pane hidden">
      <table>
        <thead><tr><th>Tag</th><th>Field</th><th>Value</th></tr></thead>
        <tbody>
          ${item.marc21.map((m) => `<tr><td><code>${m.tag}</code></td><td>${m.label}</td><td>${m.value}</td></tr>`).join("")}
        </tbody>
      </table>
    </div>

    <div id="rec-cite" class="rec-pane hidden">
      <strong>BibTeX</strong>
      <pre class="code-preview">${item.citations.bibtex}</pre>
      <strong>RIS (EndNote / Zotero)</strong>
      <pre class="code-preview">${item.citations.ris}</pre>
    </div>
  `;
  openModal(item.title, renderRecordModal());
};

window.switchRecordTab = (btn, paneId) => {
  document.querySelectorAll(".record-tab").forEach((b) => b.classList.remove("active"));
  document.querySelectorAll(".rec-pane").forEach((p) => p.classList.add("hidden"));
  btn.classList.add("active");
  document.getElementById(paneId).classList.remove("hidden");
};

window.submitFeedback = async (e, titleId) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target));
  payload.rating = Number(payload.rating);
  await api(`/api/items/${titleId}/feedback`, { method: "POST", body: JSON.stringify(payload) });
  await inspectItem(titleId);
};

window.inspectIiif = async (url) => {
  const manifest = await api(url);
  openModal("IIIF Presentation Manifest", `<pre class="code-preview">${JSON.stringify(manifest, null, 2)}</pre>`);
};

function openModal(title, html) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function openLoginModal() {
  openModal(
    "Login — Library Card (Helmet Libraries)",
    `
    <p class="muted">Demo cards: <code>HELMET-1001</code>, <code>HELMET-1002</code>, <code>HELMET-1003</code> (PIN: <code>1234</code>)</p>
    <form id="login-form" class="stack-form" onsubmit="submitLogin(event)">
      <label>Library card number <input name="card_number" value="HELMET-1001" required /></label>
      <label>PIN <input name="pin" type="password" value="1234" required /></label>
      <button class="btn btn-primary" type="submit">Login</button>
    </form>
    <div id="login-error" class="feedback-box"></div>
    `
  );
}

window.submitLogin = async (e) => {
  e.preventDefault();
  const payload = Object.fromEntries(new FormData(e.target));
  try {
    state.loggedInSession = await api("/api/auth/login", { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("login-btn").textContent =
      `Account: ${state.loggedInSession.patron.card_number}`;
    document.getElementById("modal-backdrop").classList.add("hidden");
    renderAccountOverview();
  } catch (err) {
    document.getElementById("login-error").textContent = err.message;
  }
};

async function refreshLoggedInAccount() {
  if (!state.loggedInSession) return;
  const lists = await api(`/api/lists?card_number=${encodeURIComponent(state.loggedInSession.patron.card_number)}`);
  const saved = await api(`/api/saved-searches?card_number=${encodeURIComponent(state.loggedInSession.patron.card_number)}`);
  state.loggedInSession.reading_lists = lists.reading_lists;
  state.loggedInSession.saved_searches = saved.saved_searches;
  renderAccountOverview();
}

function renderAccountOverview() {
  if (!state.loggedInSession) return;
  const s = state.loggedInSession;
  document.getElementById("account-status-text").textContent =
    `Signed in as ${s.patron.full_name} (${s.patron.municipality} · ${s.patron.home_branch})`;
  document.getElementById("account-overview").innerHTML = `
    <div class="grid-3">
      <div><strong>Active Loans:</strong> ${s.loans.length}</div>
      <div><strong>Active Holds:</strong> ${s.reservations.length}</div>
      <div><strong>Reading Lists:</strong> ${s.reading_lists.map((l) => `${l.name} (${l.items.length})`).join(", ") || "None"}</div>
    </div>
    <div class="muted mt-md">Saved Searches: ${s.saved_searches.map((q) => `"${q.query || "*"}" (${q.alert_schedule})`).join(", ") || "None"}</div>
  `;
}

async function refreshOperations() {
  const cat = document.getElementById("event-category-select").value;
  const [loans, holds, serials, acq, branches, tickets, events, acqReqs] = await Promise.all([
    api("/api/loans"),
    api("/api/reservations"),
    api("/api/serials"),
    api("/api/acquisitions"),
    api("/api/branches"),
    api("/api/tickets"),
    api(`/api/events?category=${encodeURIComponent(cat)}`),
    api("/api/acquisitions/requests"),
  ]);

  document.getElementById("loans-table").innerHTML = `
    <table>
      <thead><tr><th>Loan</th><th>Title</th><th>Barcode</th><th>Patron</th><th>Due</th><th>Action</th></tr></thead>
      <tbody>${loans.loans
        .map(
          (l) => `<tr><td>#${l.id}</td><td>${l.title}</td><td>${l.barcode}</td><td>${l.card_number}</td><td>${l.due_at.slice(0, 10)}</td><td><button class="btn btn-ghost btn-sm" onclick="renewLoan(${l.id})">Renew</button></td></tr>`
        )
        .join("") || `<tr><td colspan="6" class="muted">No active loans.</td></tr>`}</tbody>
    </table>`;

  document.getElementById("holds-table").innerHTML = `
    <table>
      <thead><tr><th>Hold</th><th>Title</th><th>Patron</th><th>Pickup</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>${holds.reservations
        .map(
          (r) => `<tr><td>#${r.id}</td><td>${r.title}</td><td>${r.card_number}</td><td>${r.pickup_branch}</td><td>${r.status}</td><td>${r.status === "queued" || r.status === "ready_for_pickup" ? `<button class="btn btn-ghost btn-sm" onclick="cancelHold(${r.id})">Cancel</button>` : ""}</td></tr>`
        )
        .join("") || `<tr><td colspan="6" class="muted">No reservations.</td></tr>`}</tbody>
    </table>`;

  document.getElementById("serials-list").innerHTML = `
    <table>
      <thead><tr><th>Series</th><th>Issue</th><th>Branch</th><th>Loanable</th></tr></thead>
      <tbody>${serials.serial_issues
        .map((s) => `<tr><td>${s.series_title}</td><td>${s.volume} ${s.issue_number}</td><td>${s.branch_code}</td><td>${s.loanable ? "Yes" : "Ref"}</td></tr>`)
        .join("")}</tbody>
    </table>`;

  document.getElementById("funds-summary").innerHTML = acq.funds
    .map((f) => `<span class="badge">${f.code}: ${(f.allocated_eur - f.spent_eur).toFixed(2)} EUR left</span>`)
    .join(" ");

  document.getElementById("po-list").innerHTML = `
    <table>
      <thead><tr><th>PO</th><th>Vendor</th><th>Fund</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>${acq.purchase_orders
        .map(
          (p) => `<tr><td>${p.po_number}</td><td>${p.vendor_name}</td><td>${p.fund_code}</td><td>${p.status}</td><td>${p.status === "ordered" ? `<button class="btn btn-ghost btn-sm" onclick="receivePo(${p.id})">Receive</button>` : "Received"}</td></tr>`
        )
        .join("")}</tbody>
    </table>`;

  document.getElementById("branches-list").innerHTML = branches.branches
    .map(
      (b) => `
      <div class="muted" style="margin-bottom:0.35rem;">
        ${b.city} · <strong>${b.name}</strong> (${b.code}) · ${b.opening_hours}
        <span class="${b.is_open_now ? "branch-open" : "branch-closed"}">· ${b.is_open_now ? "Open now" : "Closed now"}</span>
      </div>`
    )
    .join("");

  document.getElementById("events-list").innerHTML = events.events
    .map(
      (ev) => `
      <div style="padding:0.45rem 0;border-top:1px solid var(--border-default)">
        <strong>${ev.title}</strong> <span class="badge">${ev.category}</span>
        <div class="muted">${ev.event_date} ${ev.start_time} · ${ev.branch_name} (${ev.city})</div>
      </div>`
    )
    .join("") || `<p class="muted">No matching events.</p>`;

  document.getElementById("tickets-list").innerHTML = tickets.tickets
    .map((t) => `<div class="mt-md"><strong>${t.topic}</strong> (${t.city}) — ${t.question}<div class="muted">Status: ${t.status} ${t.librarian_reply || ""}</div></div>`)
    .join("");

  document.getElementById("acq-req-list").innerHTML = acqReqs.requests
    .map((r) => `<div class="muted">Request #${r.id}: <strong>${r.title_name}</strong> (${r.creator}) — ${r.status}</div>`)
    .join("");
}

window.renewLoan = async (id) => {
  try {
    await api(`/api/loans/${id}/renew`, { method: "POST", body: "{}" });
    document.getElementById("circ-feedback").textContent = `Renewed loan #${id}.`;
    await refreshOperations();
  } catch (e) {
    document.getElementById("circ-feedback").textContent = e.message;
  }
};

window.cancelHold = async (id) => {
  await api(`/api/reservations/${id}/cancel`, { method: "POST", body: "{}" });
  await refreshOperations();
};

window.receivePo = async (id) => {
  await api(`/api/acquisitions/orders/${id}/receive`, { method: "POST", body: "{}" });
  await refreshOperations();
  await runSearch();
};

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("dismiss-notice").onclick = () =>
    document.getElementById("notice-banner").classList.add("hidden");

  document.getElementById("modal-close").onclick = () =>
    document.getElementById("modal-backdrop").classList.add("hidden");

  document.getElementById("login-btn").onclick = openLoginModal;

  document.getElementById("lang-select").onchange = (e) => applyTranslations(e.target.value);

  document.getElementById("toggle-advanced-btn").onclick = () =>
    document.getElementById("advanced-panel").classList.toggle("hidden");

  document.getElementById("search-tips-btn").onclick = () =>
    openModal(
      "Search Tips (Helmet Finna + loc.gov)",
      `<ul>
        <li><strong>Boolean logic:</strong> Use Advanced Match mode (<code>AND</code>, <code>OR</code>, <code>NOT</code>).</li>
        <li><strong>Fielded search:</strong> Filter by <code>All fields</code>, <code>Title</code>, <code>Author</code>, <code>Subject</code>, or <code>ISBN/ISSN</code>.</li>
        <li><strong>Pipe facets via API:</strong> <code>/search/?q=Oodi&amp;fa=city:Helsinki|language:en&amp;fo=yaml</code></li>
        <li><strong>Attribute pruning:</strong> <code>/search/?q=Oodi&amp;at=results.0.title</code></li>
      </ul>`
    );

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.onclick = () => activateTab(btn.dataset.tab);
  });

  document.getElementById("global-search-form").onsubmit = async (e) => {
    e.preventDefault();
    activateTab("discovery");
    state.query = document.getElementById("search-input").value.trim();
    state.searchType = document.getElementById("search-type-select").value;
    state.scope = document.getElementById("scope-select").value;
    state.matchMode = document.getElementById("adv-match-mode").value;
    state.yearFrom = document.getElementById("adv-year-from").value.trim();
    state.yearTo = document.getElementById("adv-year-to").value.trim();
    state.onlineOnly = document.getElementById("adv-online-only").checked;
    await runSearch();
  };

  document.getElementById("scope-select").onchange = async (e) => {
    activateTab("discovery");
    state.scope = e.target.value;
    await runSearch();
  };

  document.getElementById("search-type-select").onchange = async (e) => {
    activateTab("discovery");
    state.searchType = e.target.value;
    await runSearch();
  };

  document.getElementById("sort-select").onchange = async (e) => {
    state.sort = e.target.value;
    await runSearch();
  };

  document.getElementById("view-select").onchange = async (e) => {
    state.viewMode = e.target.value;
    await runSearch();
  };

  document.getElementById("clear-facets-btn").onclick = async () => {
    state.facets = {};
    state.query = "";
    state.scope = "everything";
    state.searchType = "allfields";
    state.yearFrom = "";
    state.yearTo = "";
    state.onlineOnly = false;
    document.getElementById("search-input").value = "";
    document.getElementById("scope-select").value = "everything";
    document.getElementById("search-type-select").value = "allfields";
    document.getElementById("adv-year-from").value = "";
    document.getElementById("adv-year-to").value = "";
    document.getElementById("adv-online-only").checked = false;
    await runSearch();
  };

  document.getElementById("save-search-btn").onclick = async () => {
    const card = state.loggedInSession ? state.loggedInSession.patron.card_number : "HELMET-1001";
    const params = buildSearchParams();
    await api("/api/saved-searches", {
      method: "POST",
      body: JSON.stringify({
        card_number: card,
        query: state.query,
        search_type: state.searchType,
        format_scope: state.scope,
        fa_param: params.get("fa") || "",
        alert_schedule: "weekly",
      }),
    });
    if (state.loggedInSession) await refreshLoggedInAccount();
    openModal("Search Saved", `<p>Saved search with <strong>weekly</strong> alert schedule for card <code>${card}</code>.</p>`);
  };

  const previewFormat = async (fo) => {
    const params = buildSearchParams();
    params.set("fo", fo);
    const res = await fetch(`/search/?${params.toString()}`);
    const body = await res.text();
    openModal(`API Output (?fo=${fo})`, `<pre class="code-preview">${body.replace(/</g, "&lt;")}</pre>`);
  };
  document.getElementById("preview-json-btn").onclick = () => previewFormat("json");
  document.getElementById("preview-yaml-btn").onclick = () => previewFormat("yaml");
  document.getElementById("preview-rss-btn").onclick = () => previewFormat("rss");
  document.getElementById("preview-finna-v1-btn").onclick = async () => {
    const p = new URLSearchParams({
      lookfor: state.query || "*",
      "facet[]": "building",
      prettyPrint: "1",
      lng: state.lang,
    });
    const res = await fetch(`/api/v1/search?${p.toString()}`);
    const body = await res.text();
    openModal("Finna API v1 Compatible Output (/api/v1/search)", `<pre class="code-preview">${body.replace(/</g, "&lt;")}</pre>`);
  };

  document.getElementById("view-openapi-btn").onclick = async () => {
    const res = await fetch("/api/v1/?openapi&prettyPrint=1");
    const body = await res.text();
    openModal("Finna v1 OpenAPI Spec (/api/v1/?openapi)", `<pre class="code-preview">${body.replace(/</g, "&lt;")}</pre>`);
  };

  document.getElementById("finna-live-form").onsubmit = async (e) => {
    e.preventDefault();
    const raw = Object.fromEntries(new FormData(e.target));
    document.getElementById("finna-live-meta").textContent = "Querying https://api.finna.fi/api/v1/search ...";
    try {
      const data = await queryLiveFinnaHelmet({
        lookfor: raw.lookfor,
        type: raw.type,
        format: raw.format || "",
        limit: 6,
        lng: state.lang,
      });
      document.getElementById("finna-live-meta").innerHTML =
        `Status: <strong>${data.status}</strong> · Live Helmet Matches: <strong>${data.resultCount}</strong>`;
      window._lastLiveFinnaRecords = data.records || [];
      document.getElementById("finna-live-results").innerHTML = (data.records || [])
        .map(
          (rec, idx) => `
          <div style="padding:0.55rem 0;border-top:1px solid var(--border-default)">
            <strong>${rec.title}</strong> (${rec.year || "n.d."})
            <div class="muted">${(rec.nonPresenterAuthors || []).map((a) => a.name).join(", ") || "Helmet"} · <code>${rec.id}</code></div>
            <div class="btn-row mt-md" style="margin-top:0.35rem">
              <button class="btn btn-sunny btn-sm" type="button" onclick="importLiveFinnaRecord(${idx})">Import to Local Catalog</button>
            </div>
          </div>`
        )
        .join("") || `<p class="muted">No live matches found.</p>`;
    } catch (err) {
      document.getElementById("finna-live-meta").textContent = err.message;
    }
  };

  window.importLiveFinnaRecord = async (idx) => {
    const rec = (window._lastLiveFinnaRecords || [])[idx];
    if (!rec) return;
    const res = await api("/api/finna/import", {
      method: "POST",
      body: JSON.stringify({ record: rec }),
    });
    openModal(
      "Finna Record Imported",
      res.already_exists
        ? `<p>Record <code>${res.finna_id}</code> is already in your local catalog (Title #${res.title_id}).</p>`
        : `<p>Imported <code>${res.finna_id}</code> as Title #${res.title_id} with barcode <code>${res.barcode}</code> at <strong>${res.branch}</strong>!</p>`
    );
    await runSearch();
    await loadInitial();
  };

  document.getElementById("event-category-select").onchange = refreshOperations;

  document.getElementById("checkout-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    try {
      const loan = await api("/api/loans/checkout", { method: "POST", body: JSON.stringify(payload) });
      document.getElementById("circ-feedback").textContent = `Checked out loan #${loan.id}, due ${loan.due_at}.`;
      await refreshOperations();
      await runSearch();
    } catch (err) {
      document.getElementById("circ-feedback").textContent = err.message;
    }
  };

  document.getElementById("return-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    try {
      const res = await api("/api/loans/return", { method: "POST", body: JSON.stringify(payload) });
      document.getElementById("circ-feedback").textContent =
        `Returned ${res.barcode}; item status is now ${res.new_item_status}.`;
      await refreshOperations();
      await runSearch();
    } catch (err) {
      document.getElementById("circ-feedback").textContent = err.message;
    }
  };

  document.getElementById("hold-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    payload.title_id = Number(payload.title_id);
    try {
      const hold = await api("/api/reservations", { method: "POST", body: JSON.stringify(payload) });
      document.getElementById("circ-feedback").textContent = `Placed hold #${hold.id}.`;
      await refreshOperations();
    } catch (err) {
      document.getElementById("circ-feedback").textContent = err.message;
    }
  };

  document.getElementById("patron-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    try {
      const p = await api("/api/patrons", { method: "POST", body: JSON.stringify(payload) });
      document.getElementById("circ-feedback").textContent = `Registered patron ${p.card_number}.`;
      e.target.reset();
    } catch (err) {
      document.getElementById("circ-feedback").textContent = err.message;
    }
  };

  document.getElementById("serial-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    payload.title_id = Number(payload.title_id);
    await api("/api/serials/checkin", { method: "POST", body: JSON.stringify(payload) });
    await refreshOperations();
  };

  document.getElementById("po-form").onsubmit = async (e) => {
    e.preventDefault();
    const raw = Object.fromEntries(new FormData(e.target));
    const payload = {
      po_number: raw.po_number,
      vendor_id: 1,
      fund_id: 1,
      lines: [
        {
          title_name: raw.title_name,
          creator: raw.creator,
          target_branch: raw.target_branch,
          quantity: Number(raw.quantity),
          unit_price_eur: Number(raw.unit_price_eur),
        },
      ],
    };
    await api("/api/acquisitions/orders", { method: "POST", body: JSON.stringify(payload) });
    await refreshOperations();
  };

  const runMigration = async (dryRun) => {
    const raw = JSON.parse(document.getElementById("sierra-json").value);
    raw.dry_run = dryRun;
    const res = await fetch("/api/migration/sierra", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(raw),
    });
    const report = await res.json();
    document.getElementById("migration-output").textContent = JSON.stringify(report, null, 2);
    if (!dryRun) {
      await runSearch();
      await refreshOperations();
    }
  };
  document.getElementById("sierra-dryrun-btn").onclick = () => runMigration(true);
  document.getElementById("sierra-import-btn").onclick = () => runMigration(false);

  document.getElementById("ticket-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    await api("/api/tickets", { method: "POST", body: JSON.stringify(payload) });
    e.target.reset();
    await refreshOperations();
  };

  document.getElementById("acq-req-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target));
    await api("/api/acquisitions/requests", { method: "POST", body: JSON.stringify(payload) });
    e.target.reset();
    await refreshOperations();
  };

  loadInitial();
});
