"use strict";

const PAGE_SIZE = 20;

const FACTION_KANA = {
  "滄桑之会": "そうそうのかい",
  "奏望会": "そうぼうかい",
  "創和・公明": "そうわこうめい",
  "日本共産党": "にほんきょうさんとう",
  "弘前さくら未来": "ひろさきさくらみらい",
};

const state = {
  activeTab: "topics",
  selectedTheme: null,
  selectedSession: null,
  selectedCouncilor: null,
  searchQuery: "",
  dateSort: "desc",
  visibleCount: PAGE_SIZE,
  councilorSort: "kana",
  themes: [],
  themeById: new Map(),
  sessions: [], // [{ name, label }]
  councilorsMeta: null,
  councilors: [],
  formerCouncilors: [],
  councilorByName: new Map(),
  summaries: null,
  flatTopics: [],
  searchTimer: null,
  votesData: null,
  votesScope: "all", // "split" | "all"
  votesSession: null,
  votesQuery: "",
  votesSearchTimer: null,
};

function katakanaToHiragana(str) {
  return str.replace(/[\u30a1-\u30f6]/g, (ch) =>
    String.fromCharCode(ch.charCodeAt(0) - 0x60)
  );
}

function normalizeForSearch(str) {
  return katakanaToHiragana(String(str || "").normalize("NFKC").toLowerCase());
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDateJp(isoDate) {
  const parts = String(isoDate || "").split("-");
  if (parts.length !== 3) return isoDate || "";
  return `${Number(parts[0])}年${Number(parts[1])}月${Number(parts[2])}日`;
}

function formatMonthDayJp(isoDate) {
  const parts = String(isoDate || "").split("-");
  if (parts.length !== 3) return isoDate || "";
  return `${Number(parts[1])}月${Number(parts[2])}日`;
}

function formatYearMonthJp(isoDate) {
  const parts = String(isoDate || "").split("-");
  if (parts.length < 2) return isoDate || "";
  return `${Number(parts[0])}年${Number(parts[1])}月`;
}

function extractSessionName(meeting) {
  return String(meeting || "").replace(/（[^）]*）$/, "").trim();
}

function buildSessionDisplayLabel(sessionName, sampleDate) {
  const ym = formatYearMonthJp(sampleDate);
  return ym ? `${ym}定例会（${sessionName}）` : sessionName;
}

function getFactionSortKey(faction) {
  const isIndependent = faction.startsWith("無所属") || faction === "その他";
  const prefix = isIndependent ? "1_" : "0_";
  const kana = FACTION_KANA[faction] || faction;
  return `${prefix}${kana}`;
}

function readUrlState() {
  const params = new URLSearchParams(window.location.search);
  const tab = params.get("tab");
  if (tab === "councilors" || tab === "votes") state.activeTab = tab;
  if (params.get("theme")) state.selectedTheme = params.get("theme");
  if (params.get("session")) state.selectedSession = params.get("session");
  if (params.get("councilor")) state.selectedCouncilor = params.get("councilor");
  if (params.get("q")) state.searchQuery = params.get("q");
  if (params.get("sort") === "asc") state.dateSort = "asc";
}

function syncUrlState() {
  const params = new URLSearchParams();
  if (state.activeTab === "councilors" || state.activeTab === "votes") {
    params.set("tab", state.activeTab);
  }
  if (state.selectedTheme) params.set("theme", state.selectedTheme);
  if (state.selectedSession) params.set("session", state.selectedSession);
  if (state.selectedCouncilor) params.set("councilor", state.selectedCouncilor);
  if (state.searchQuery.trim()) params.set("q", state.searchQuery.trim());
  if (state.dateSort === "asc") params.set("sort", "asc");

  const qs = params.toString();
  const hash = window.location.hash || "";
  const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}${hash}`;
  window.history.replaceState(null, "", nextUrl);
}

async function loadData() {
  const [themesRes, councilorsRes, summariesRes, votesRes] = await Promise.all([
    fetch("data/themes.json"),
    fetch("data/councilors.json"),
    fetch("data/summaries.json"),
    fetch("data/votes.json").catch(() => null),
  ]);

  if (!themesRes.ok || !councilorsRes.ok || !summariesRes.ok) {
    throw new Error("データを読み込めませんでした。時間をおいて再読み込みしてください。");
  }

  const themesData = await themesRes.json();
  const councilorsData = await councilorsRes.json();
  const summariesData = await summariesRes.json();
  state.votesData = votesRes && votesRes.ok ? await votesRes.json() : null;

  state.themes = themesData.themes || [];
  state.themeById = new Map(state.themes.map((t) => [t.id, t]));

  state.councilorsMeta = councilorsData;
  state.councilors = councilorsData.councilors || [];
  state.formerCouncilors = councilorsData.former_councilors || [];
  state.councilorByName = new Map([
    ...state.councilors.map((c) => [c.name, c]),
    ...state.formerCouncilors.map((c) => [c.name, c]),
  ]);

  state.summaries = summariesData;
  state.flatTopics = [];
  const sessionMap = new Map();

  for (const q of summariesData.questions || []) {
    const sessionName = extractSessionName(q.meeting);
    if (sessionName && !sessionMap.has(sessionName)) {
      sessionMap.set(sessionName, buildSessionDisplayLabel(sessionName, q.date));
    }
    const topics = q.topics || [];
    topics.forEach((topic, idx) => {
      const cardId = topic.card_id || `${q.id}-${idx + 1}`;
      const themeLabels = (topic.themes || [])
        .map((id) => state.themeById.get(id)?.label || "")
        .join(" ");
      const searchBlob = normalizeForSearch(
        [
          topic.title,
          q.councilor,
          sessionName,
          themeLabels,
          ...(topic.question_points || []),
          ...(topic.city_answer_points || []),
        ].join(" ")
      );
      state.flatTopics.push({
        cardId,
        questionId: q.id,
        sessionName,
        meeting: q.meeting,
        date: q.date,
        councilor: q.councilor,
        sourceUrl: q.source_url,
        itemNumber: topic.item_number,
        title: topic.title,
        themes: topic.themes || [],
        questionPoints: topic.question_points || [],
        cityAnswerPoints: topic.city_answer_points || [],
        searchBlob,
      });
    });
  }

  state.sessions = Array.from(sessionMap.entries()).map(([name, label]) => ({
    name,
    label,
  }));

  // Validate URL-loaded filters against actual data
  if (state.selectedTheme && !state.themeById.has(state.selectedTheme)) {
    state.selectedTheme = null;
  }
  if (state.selectedSession && !sessionMap.has(state.selectedSession)) {
    state.selectedSession = null;
  }

  // Update footer & scope banner
  const footerNoticeEl = document.getElementById("site-footer-notice");
  if (footerNoticeEl && themesData.site_footer_notice) {
    footerNoticeEl.textContent = themesData.site_footer_notice;
  }
  const footerMinutesLink = document.getElementById("footer-minutes-link");
  if (footerMinutesLink && summariesData.source_index_url) {
    footerMinutesLink.href = summariesData.source_index_url;
  }
}

function renderScopeBanner() {
  const scopeBanner = document.getElementById("scope-banner-text");
  const summariesData = state.summaries;
  if (!scopeBanner || !summariesData) return;
  if (state.activeTab === "votes") {
    if (!state.votesData) {
      scopeBanner.textContent = "議決結果の収録範囲を取得できませんでした。";
      return;
    }
    const { sessions, total_bills, updated_at } = state.votesData;
    const months = sessions.map((s) => s.ym).sort();
    const period = months.length ? formatYearMonthJp(months[0]) + "〜" + formatYearMonthJp(months.at(-1)) : "";
    scopeBanner.textContent = `収録範囲：${period}の定例会・臨時会 計${sessions.length}回（議案・請願 ${total_bills}件） ｜ 最終更新 ${formatDateJp(updated_at)}`;
    return;
  }
  if (state.activeTab === "councilors") {
    const { as_of, fetched_at } = state.councilorsMeta;
    scopeBanner.textContent = `公式名簿の基準日：${formatDateJp(as_of)} ｜ 取得日：${formatDateJp(fetched_at)}`;
    return;
  }
  const qCount = (summariesData.questions || []).length;
  const tCount = state.flatTopics.length;
  const coverage = summariesData.coverage_label || "";
  const updated = summariesData.updated_at ? formatDateJp(summariesData.updated_at) : "";
  const sessionCount = state.sessions.length;
  const parts = [];
  parts.push(
    `収録範囲：${coverage ? `${coverage}の` : ""}${sessionCount}定例会の一般質問 ${qCount}件（話題ごとに${tCount}件）`
  );
  if (updated) parts.push(`最終更新 ${updated}`);
  scopeBanner.textContent = parts.join(" ｜ ");
}

function switchTab(tabName) {
  state.activeTab = tabName;
  renderScopeBanner();
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    const isActive = btn.dataset.tab === tabName;
    btn.classList.toggle("is-active", isActive);
    btn.setAttribute("aria-pressed", String(isActive));
  });
  document.getElementById("view-topics").hidden = tabName !== "topics";
  document.getElementById("view-votes").hidden = tabName !== "votes";
  document.getElementById("view-councilors").hidden = tabName !== "councilors";
  syncUrlState();
}

function renderThemeChips() {
  const container = document.getElementById("theme-chips");
  container.innerHTML = "";

  const allBtn = document.createElement("button");
  allBtn.type = "button";
  const allSelected = state.selectedTheme === null;
  allBtn.className = `theme-chip${allSelected ? " is-selected" : ""}`;
  allBtn.setAttribute("aria-pressed", String(allSelected));
  allBtn.textContent = "すべて";
  allBtn.addEventListener("click", () => {
    state.selectedTheme = null;
    state.visibleCount = PAGE_SIZE;
    renderThemeChips();
    renderTopics();
  });
  container.appendChild(allBtn);

  for (const theme of state.themes) {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSelected = state.selectedTheme === theme.id;
    btn.className = `theme-chip${isSelected ? " is-selected" : ""}`;
    btn.setAttribute("aria-pressed", String(isSelected));
    btn.textContent = theme.label;
    btn.addEventListener("click", () => {
      state.selectedTheme = isSelected ? null : theme.id;
      state.visibleCount = PAGE_SIZE;
      renderThemeChips();
      renderTopics();
    });
    container.appendChild(btn);
  }
}

function renderSessionChips() {
  const panel = document.getElementById("session-filter-panel");
  const container = document.getElementById("session-chips");
  const statusEl = document.getElementById("session-summary-status");
  const detailsEl = document.getElementById("session-details");
  if (!panel || !container) return;

  if (state.sessions.length < 2) {
    panel.hidden = true;
    return;
  }

  panel.hidden = false;
  if (statusEl) {
    if (state.selectedSession) {
      const current = state.sessions.find((s) => s.name === state.selectedSession);
      statusEl.textContent = current ? current.label : state.selectedSession;
      statusEl.classList.add("is-active");
    } else {
      statusEl.textContent = `すべての定例会（全${state.sessions.length}回）`;
      statusEl.classList.remove("is-active");
    }
  }
  if (detailsEl && state.selectedSession && !detailsEl.dataset.initialized) {
    detailsEl.open = true;
  }
  if (detailsEl) {
    detailsEl.dataset.initialized = "1";
  }

  container.innerHTML = "";

  const allBtn = document.createElement("button");
  allBtn.type = "button";
  const allSelected = state.selectedSession === null;
  allBtn.className = `theme-chip${allSelected ? " is-selected" : ""}`;
  allBtn.setAttribute("aria-pressed", String(allSelected));
  allBtn.textContent = "すべての定例会";
  allBtn.addEventListener("click", () => {
    state.selectedSession = null;
    state.visibleCount = PAGE_SIZE;
    renderSessionChips();
    renderTopics();
  });
  container.appendChild(allBtn);

  for (const sess of state.sessions) {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSelected = state.selectedSession === sess.name;
    btn.className = `theme-chip${isSelected ? " is-selected" : ""}`;
    btn.setAttribute("aria-pressed", String(isSelected));
    btn.textContent = sess.label;
    btn.addEventListener("click", () => {
      state.selectedSession = isSelected ? null : sess.name;
      state.visibleCount = PAGE_SIZE;
      renderSessionChips();
      renderTopics();
    });
    container.appendChild(btn);
  }
}

function getFilteredTopics() {
  const tokens = normalizeForSearch(state.searchQuery)
    .split(/[\s\u3000]+/)
    .filter(Boolean);

  const filtered = state.flatTopics.filter((item) => {
    if (state.selectedTheme && !item.themes.includes(state.selectedTheme)) {
      return false;
    }
    if (state.selectedSession && item.sessionName !== state.selectedSession) {
      return false;
    }
    if (state.selectedCouncilor && item.councilor !== state.selectedCouncilor) {
      return false;
    }
    if (tokens.length > 0) {
      for (const tok of tokens) {
        if (!item.searchBlob.includes(tok)) return false;
      }
    }
    return true;
  });

  if (state.dateSort === "asc") {
    return [...filtered].sort((a, b) => {
      const d = a.date.localeCompare(b.date);
      return d !== 0 ? d : a.cardId.localeCompare(b.cardId);
    });
  }
  return filtered;
}

function renderActiveFilterBar() {
  const bar = document.getElementById("active-filter-bar");
  const clearBtn = document.getElementById("clear-filters");
  const pills = [];

  if (state.selectedTheme) {
    const label = state.themeById.get(state.selectedTheme)?.label || state.selectedTheme;
    pills.push({ key: "theme", text: `テーマ：${label}` });
  }
  if (state.selectedSession) {
    pills.push({ key: "session", text: `定例会：${state.selectedSession}` });
  }
  if (state.selectedCouncilor) {
    pills.push({ key: "councilor", text: `議員：${state.selectedCouncilor}` });
  }
  if (state.searchQuery.trim()) {
    pills.push({ key: "q", text: `キーワード：「${state.searchQuery.trim()}」` });
  }

  const hasFilters = pills.length > 0;
  clearBtn.hidden = !hasFilters;
  bar.hidden = !hasFilters;

  if (!hasFilters) {
    bar.innerHTML = "";
    return;
  }

  const pillsHtml = pills
    .map(
      (p) => `
      <span class="active-pill">
        <span>${escapeHtml(p.text)}</span>
        <button type="button" class="pill-remove" data-remove="${p.key}" aria-label="${escapeHtml(p.text)}を解除">×</button>
      </span>
    `
    )
    .join("");

  bar.innerHTML = `
    <div class="filter-pills">${pillsHtml}</div>
    <button type="button" class="btn-secondary" id="bar-clear-btn">条件をクリア</button>
  `;

  bar.querySelectorAll(".pill-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.remove;
      if (k === "theme") state.selectedTheme = null;
      if (k === "session") state.selectedSession = null;
      if (k === "councilor") state.selectedCouncilor = null;
      if (k === "q") {
        state.searchQuery = "";
        const input = document.getElementById("search-input");
        if (input) input.value = "";
      }
      state.visibleCount = PAGE_SIZE;
      renderThemeChips();
      renderSessionChips();
      renderTopics();
    });
  });

  document.getElementById("bar-clear-btn").addEventListener("click", clearAllFilters);
}

function clearAllFilters() {
  state.selectedTheme = null;
  state.selectedSession = null;
  state.selectedCouncilor = null;
  state.searchQuery = "";
  state.visibleCount = PAGE_SIZE;
  const input = document.getElementById("search-input");
  if (input) input.value = "";
  renderThemeChips();
  renderSessionChips();
  renderTopics();
}

function renderEmptyState(listEl) {
  const indexUrl =
    state.summaries?.source_index_url ||
    "https://www.kensakusystem.jp/hirosaki/index.html";
  const coverage = state.summaries?.coverage_label || "収録期間";

  // Dedicated neutral explanation when filtering by a councilor with 0 general questions
  if (
    state.selectedCouncilor &&
    !state.selectedTheme &&
    !state.selectedSession &&
    !state.searchQuery.trim()
  ) {
    const cObj = state.councilorByName.get(state.selectedCouncilor);
    const chairNote =
      cObj?.council_role === "議長"
        ? `<p>議長は会議を進める役のため、在任中は一般質問を行わないのが通例です。</p>`
        : "";
    listEl.innerHTML = `
      <div class="empty-state">
        <p>収録範囲（${escapeHtml(coverage)}の本会議）に、${escapeHtml(state.selectedCouncilor)} 議員の一般質問はありません。</p>
        <p>このサイトは本会議の一般質問だけを収録しており、委員会での発言や議案の審議などは含みません。</p>
        ${chairNote}
        <p>
          <a href="${escapeHtml(indexUrl)}" target="_blank" rel="noopener noreferrer">
            弘前市議会の公式会議録検索システムで確認する ↗
          </a>
        </p>
      </div>
    `;
    return;
  }

  listEl.innerHTML = `
    <div class="empty-state">
      <p>この条件に当てはまる一般質問は、収録範囲（${escapeHtml(coverage)}）にはありませんでした。</p>
      <p>別の言葉で探すか、<a href="${escapeHtml(indexUrl)}" target="_blank" rel="noopener noreferrer">公式の会議録検索システム ↗</a> でもお探しいただけます。</p>
    </div>
  `;
}

function renderTopics() {
  syncUrlState();
  renderActiveFilterBar();

  const items = getFilteredTopics();
  const totalCount = state.flatTopics.length;
  const countEl = document.getElementById("results-count");
  const listEl = document.getElementById("topics-list");
  const pagWrap = document.getElementById("pagination-wrap");
  const loadMoreBtn = document.getElementById("load-more-btn");

  const hasFilters = Boolean(
    state.selectedTheme ||
      state.selectedSession ||
      state.selectedCouncilor ||
      state.searchQuery.trim()
  );

  if (countEl) {
    countEl.textContent = hasFilters
      ? `${totalCount}件中 ${items.length}件を表示`
      : `全${totalCount}件を表示`;
  }

  if (items.length === 0) {
    pagWrap.hidden = true;
    renderEmptyState(listEl);
    return;
  }

  const visibleItems = items.slice(0, state.visibleCount);
  const shortNotice =
    state.summaries?.card_short_notice ||
    "AIによる参考要約です。正確な内容は公式会議録でご確認ください。";
  const indexUrl =
    state.summaries?.source_index_url ||
    "https://www.kensakusystem.jp/hirosaki/index.html";

  listEl.innerHTML = visibleItems
    .map((item) => {
      const themeTagsHtml = item.themes
        .map((tid) => {
          const label = state.themeById.get(tid)?.label || tid;
          return `<span class="card-theme-tag">${escapeHtml(label)}</span>`;
        })
        .join("");

      const qListHtml = item.questionPoints
        .map((pt) => `<li>${escapeHtml(pt)}</li>`)
        .join("");

      const aContentHtml =
        item.cityAnswerPoints.length > 0
          ? `<ul class="qa-list">${item.cityAnswerPoints
              .map((pt) => `<li>${escapeHtml(pt)}</li>`)
              .join("")}</ul>`
          : `<p class="qa-empty">この項目の答弁は、要点にまとめていません。公式会議録でご確認ください。</p>`;

      const monthDay = formatMonthDayJp(item.date);
      const reportHref = `about.html?card=${encodeURIComponent(item.cardId)}#report`;

      return `
        <article class="topic-card" id="${escapeHtml(item.cardId)}">
          <div class="topic-meta">
            <span>${escapeHtml(formatDateJp(item.date))} 本会議（${escapeHtml(item.sessionName)}）</span>
            <span>
              質問：
              <button type="button" class="councilor-link" data-councilor="${escapeHtml(item.councilor)}">
                ${escapeHtml(item.councilor)} 議員
              </button>
            </span>
          </div>
          <h3 class="topic-title">${escapeHtml(item.title)}</h3>
          <div class="card-themes">${themeTagsHtml}</div>
          <div class="qa-grid">
            <div class="qa-box qa-box--question">
              <h4 class="qa-box-title">質問の要点</h4>
              <ul class="qa-list">${qListHtml}</ul>
            </div>
            <div class="qa-box qa-box--answer">
              <h4 class="qa-box-title">市の答弁の要点（最初の答弁）</h4>
              ${aContentHtml}
            </div>
          </div>
          <div class="card-footer">
            <div class="source-actions">
              <button
                type="button"
                class="btn-source"
                data-open-original="${escapeHtml(item.questionId)}"
                data-orig-card-id="${escapeHtml(item.cardId)}"
                data-orig-councilor="${escapeHtml(item.councilor)}"
                data-orig-date="${escapeHtml(formatDateJp(item.date))}"
                data-orig-session="${escapeHtml(item.sessionName)}"
                data-orig-url="${escapeHtml(item.sourceUrl)}"
              >
                原文をこの場で表示
              </button>
              <a class="btn-orig" href="${escapeHtml(item.sourceUrl)}" target="_blank" rel="noopener noreferrer">
                公式会議録サイトへ ↗
              </a>
              <span class="source-fallback">
                開けない場合：<a href="${escapeHtml(indexUrl)}" target="_blank" rel="noopener noreferrer">会議録検索システム</a>で「${escapeHtml(item.sessionName)} → ${escapeHtml(monthDay)}」を開いてください
              </span>
            </div>
            <div class="card-bottom-row">
              <div class="card-utility-links">
                <button type="button" class="btn-text-action" data-copy-card="${escapeHtml(item.cardId)}">
                  このカードのリンクをコピー
                </button>
                <a class="report-link" href="${escapeHtml(reportHref)}" target="_blank" rel="noopener noreferrer">誤りを報告 ↗</a>
              </div>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  // Bind councilor quick-filter links
  listEl.querySelectorAll(".councilor-link").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedCouncilor = btn.dataset.councilor;
      state.visibleCount = PAGE_SIZE;
      renderTopics();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  // Bind original text modal buttons
  listEl.querySelectorAll("[data-open-original]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openOriginalModal(btn.dataset.openOriginal, {
        cardId: btn.dataset.origCardId || "",
        councilor: btn.dataset.origCouncilor || "",
        dateLabel: btn.dataset.origDate || "",
        sessionName: btn.dataset.origSession || "",
        sourceUrl: btn.dataset.origUrl || "",
      });
    });
  });

  // Bind copy card link buttons
  listEl.querySelectorAll("[data-copy-card]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cardId = btn.dataset.copyCard;
      const url = `${window.location.origin}${window.location.pathname}#${cardId}`;
      try {
        await navigator.clipboard.writeText(url);
        const orig = btn.textContent;
        btn.textContent = "コピーしました";
        setTimeout(() => {
          btn.textContent = orig;
        }, 1800);
      } catch {
        window.location.hash = cardId;
      }
    });
  });

  // Pagination button
  const remaining = items.length - visibleItems.length;
  if (remaining > 0) {
    const nextBatch = Math.min(PAGE_SIZE, remaining);
    loadMoreBtn.textContent = `さらに${nextBatch}件表示（残り${remaining}件）`;
    pagWrap.hidden = false;
  } else {
    pagWrap.hidden = true;
  }
}

function buildCouncilorCardHtml(c) {
  const roleBadge = c.council_role
    ? `<span class="role-badge">${escapeHtml(c.council_role)}</span>`
    : "";
  const committees = (c.committees || []).join("・") || "—";
  const ageRow =
    c.age_at_election != null && c.age_as_of
      ? `<div>年齢：${escapeHtml(c.age_at_election)}歳（${escapeHtml(c.age_as_of)}）</div>`
      : "";

  return `
    <article class="councilor-card">
      <div>
        <div class="councilor-name-row">
          <h3 class="councilor-name">${escapeHtml(c.display_name || c.name)}</h3>
          ${roleBadge}
        </div>
        <p class="councilor-kana">${escapeHtml(c.kana || "")}</p>
        <div class="councilor-details">
          ${ageRow}
          <div>会派：${escapeHtml(c.faction || "—")}</div>
          <div>委員会：${escapeHtml(committees)}</div>
        </div>
      </div>
      <div class="councilor-actions">
        <button type="button" class="btn-link-filter" data-councilor="${escapeHtml(c.name)}">
          この議員の一般質問を見る
        </button>
        <a href="${escapeHtml(c.source_url)}" target="_blank" rel="noopener noreferrer">
          公式名簿 ↗
        </a>
      </div>
    </article>
  `;
}

function buildFormerCouncilorCardHtml(c) {
  const lastYm = c.last_question_date ? formatYearMonthJp(c.last_question_date) : "";
  const periodRow = lastYm ? `<div>収録範囲の一般質問：${escapeHtml(lastYm)}まで</div>` : "";
  return `
    <article class="councilor-card">
      <div>
        <div class="councilor-name-row">
          <h3 class="councilor-name">${escapeHtml(c.display_name || c.name)}</h3>
          <span class="role-badge">前議員</span>
        </div>
        <div class="councilor-details">
          ${periodRow}
        </div>
      </div>
      <div class="councilor-actions">
        <button type="button" class="btn-link-filter" data-councilor="${escapeHtml(c.name)}">
          この方の一般質問を見る
        </button>
      </div>
    </article>
  `;
}

function renderCouncilors() {
  const meta = state.councilorsMeta || {};
  const headingEl = document.getElementById("councilors-heading");
  const subtextEl = document.getElementById("councilors-subtext");

  if (headingEl) {
    const currentCount = meta.current_count ?? state.councilors.length;
    const totalSeats = meta.total_seats ?? 28;
    const vacantSeats = meta.vacant_seats ?? Math.max(0, totalSeats - currentCount);
    const asOf = meta.as_of ? formatDateJp(meta.as_of) : "";
    const seatInfo = vacantSeats > 0 ? `定数${totalSeats}・欠員${vacantSeats}` : `定数${totalSeats}`;
    headingEl.textContent = `現職議員 ${currentCount}名（${seatInfo}${asOf ? `、${asOf}時点` : ""}）`;
  }
  if (subtextEl) {
    subtextEl.textContent =
      "弘前市議会の公式名簿をもとにした一覧です。並び順に意味はありません。";
  }

  const container = document.getElementById("councilors-container");
  if (state.councilorSort === "kana") {
    container.innerHTML = `<div class="councilors-grid">${state.councilors
      .map(buildCouncilorCardHtml)
      .join("")}</div>`;
  } else {
    const groups = new Map();
    for (const c of state.councilors) {
      const key = c.faction || "その他";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(c);
    }
    const sortedEntries = Array.from(groups.entries()).sort(([a], [b]) =>
      getFactionSortKey(a).localeCompare(getFactionSortKey(b), "ja")
    );
    container.innerHTML = sortedEntries
      .map(
        ([faction, members]) => `
        <div class="faction-group">
          <h3 class="faction-heading">${escapeHtml(faction)}</h3>
          <div class="councilors-grid">${members.map(buildCouncilorCardHtml).join("")}</div>
        </div>
      `
      )
      .join("");
  }

  // Former councilors section
  const formerSection = document.getElementById("former-councilors-section");
  const formerSummary = document.getElementById("former-councilors-summary");
  const formerContainer = document.getElementById("former-councilors-container");

  if (formerSection && state.formerCouncilors.length > 0) {
    formerSection.hidden = false;
    formerSummary.textContent = `収録期間中に在任していた方（前議員・${state.formerCouncilors.length}名）`;
    formerContainer.innerHTML = state.formerCouncilors
      .map(buildFormerCouncilorCardHtml)
      .join("");
  }

  // Bind "この議員の一般質問を見る" buttons across both current & former sections
  document.querySelectorAll("#view-councilors .btn-link-filter").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedCouncilor = btn.dataset.councilor;
      state.selectedTheme = null;
      state.selectedSession = null;
      state.searchQuery = "";
      state.visibleCount = PAGE_SIZE;
      const input = document.getElementById("search-input");
      if (input) input.value = "";
      renderThemeChips();
      renderSessionChips();
      renderTopics();
      switchTab("topics");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });
}

function focusCardFromHash() {
  const hash = (window.location.hash || "").replace(/^#/, "");
  if (!hash) return;

  const items = getFilteredTopics();
  const idx = items.findIndex((it) => it.cardId === hash);
  if (idx === -1) return;

  if (idx >= state.visibleCount) {
    state.visibleCount = idx + PAGE_SIZE;
    renderTopics();
  }
  const el = document.getElementById(hash);
  if (el) {
    el.classList.add("is-highlighted");
    el.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function bindEvents() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  const searchInput = document.getElementById("search-input");
  searchInput.addEventListener("input", (e) => {
    const val = e.target.value;
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(() => {
      state.searchQuery = val;
      state.visibleCount = PAGE_SIZE;
      renderTopics();
    }, 200);
  });

  document.getElementById("clear-filters").addEventListener("click", clearAllFilters);

  document.getElementById("load-more-btn").addEventListener("click", () => {
    state.visibleCount += PAGE_SIZE;
    renderTopics();
  });

  document.querySelectorAll("[data-date-sort]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.dateSort = btn.dataset.dateSort;
      state.visibleCount = PAGE_SIZE;
      document.querySelectorAll("[data-date-sort]").forEach((b) => {
        const active = b.dataset.dateSort === state.dateSort;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderTopics();
    });
  });

  document.querySelectorAll("[data-sort]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.councilorSort = btn.dataset.sort;
      document.querySelectorAll("[data-sort]").forEach((b) => {
        const active = b.dataset.sort === state.councilorSort;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderCouncilors();
    });
  });

  const topBtn = document.getElementById("back-to-top");
  window.addEventListener(
    "scroll",
    () => {
      topBtn.hidden = window.scrollY < 480;
    },
    { passive: true }
  );
  topBtn.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  const origDialog = document.getElementById("orig-dialog");
  const origCloseBtn = document.getElementById("orig-dialog-close");
  if (origDialog && origCloseBtn) {
    origCloseBtn.addEventListener("click", () => origDialog.close());
    origDialog.addEventListener("click", (e) => {
      if (e.target === origDialog) origDialog.close();
    });
  }

  // Votes tab controls
  document.querySelectorAll("[data-votes-scope]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.votesScope = btn.dataset.votesScope;
      document.querySelectorAll("[data-votes-scope]").forEach((b) => {
        const active = b.dataset.votesScope === state.votesScope;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderVotes();
    });
  });

  const votesSearchInput = document.getElementById("votes-search-input");
  const votesClearBtn = document.getElementById("votes-clear-filters");
  if (votesSearchInput) {
    votesSearchInput.addEventListener("input", () => {
      clearTimeout(state.votesSearchTimer);
      state.votesSearchTimer = setTimeout(() => {
        state.votesQuery = votesSearchInput.value;
        renderVotes();
      }, 200);
    });
  }
  if (votesClearBtn) {
    votesClearBtn.addEventListener("click", () => {
      state.votesQuery = "";
      state.votesSession = null;
      if (votesSearchInput) votesSearchInput.value = "";
      renderVotesSessionChips();
      renderVotes();
    });
  }
}

function renderVotesSessionChips() {
  const container = document.getElementById("votes-session-chips");
  const statusEl = document.getElementById("votes-session-status");
  if (!container || !state.votesData) return;

  const sessions = state.votesData.sessions || [];
  if (statusEl) {
    if (state.votesSession) {
      const cur = sessions.find((s) => s.id === state.votesSession);
      statusEl.textContent = cur ? cur.label : state.votesSession;
      statusEl.classList.add("is-active");
    } else {
      statusEl.textContent = `すべての会議（全${sessions.length}回）`;
      statusEl.classList.remove("is-active");
    }
  }

  container.innerHTML = "";
  const allBtn = document.createElement("button");
  allBtn.type = "button";
  const allSelected = state.votesSession === null;
  allBtn.className = `theme-chip${allSelected ? " is-selected" : ""}`;
  allBtn.setAttribute("aria-pressed", String(allSelected));
  allBtn.textContent = "すべての会議";
  allBtn.addEventListener("click", () => {
    state.votesSession = null;
    renderVotesSessionChips();
    renderVotes();
  });
  container.appendChild(allBtn);

  for (const sess of sessions) {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSelected = state.votesSession === sess.id;
    btn.className = `theme-chip${isSelected ? " is-selected" : ""}`;
    btn.setAttribute("aria-pressed", String(isSelected));
    btn.textContent = sess.label;
    btn.addEventListener("click", () => {
      state.votesSession = isSelected ? null : sess.id;
      renderVotesSessionChips();
      renderVotes();
    });
    container.appendChild(btn);
  }
}

function renderVotes() {
  const listEl = document.getElementById("votes-list");
  const countEl = document.getElementById("votes-results-count");
  const clearBtn = document.getElementById("votes-clear-filters");
  if (!listEl) return;
  if (!state.votesData) {
    listEl.textContent = "議決結果を読み込めませんでした。時間をおいて再読み込みしてください。";
    return;
  }

  // Update scope toggle labels with counts
  const splitBtn = document.querySelector('[data-votes-scope="split"]');
  const allBtn = document.querySelector('[data-votes-scope="all"]');
  if (splitBtn) splitBtn.textContent = `賛否が分かれた議案のみ（${state.votesData.total_split}件）`;
  if (allBtn) allBtn.textContent = `すべての議案（${state.votesData.total_bills}件）`;

  const tokens = normalizeForSearch(state.votesQuery)
    .split(/[\s\u3000]+/)
    .filter(Boolean);

  if (clearBtn) {
    clearBtn.hidden = !state.votesSession && tokens.length === 0;
  }

  const sessions = state.votesData.sessions || [];
  const selected = sessions.find((s) => s.id === state.votesSession);
  const pending = (selected ? [selected] : sessions)
    .filter((s) => s.bills.some((bill) => bill.is_split === null));
  const notice = document.getElementById("votes-pending");
  notice.hidden = !pending.length;
  notice.textContent = pending.length
    ? pending.map((s) => s.session_name).join("、") +
      "は賛否の内訳が未確認です。議決結果は「すべての議案」でご覧いただけます。"
    : "";
  let matchedCount = 0;
  const groupsHtml = [];

  for (const sess of sessions) {
    if (state.votesSession && sess.id !== state.votesSession) continue;

    const filteredBills = (sess.bills || []).filter((b) => {
      if (state.votesScope === "split" && !b.is_split) return false;
      if (tokens.length > 0) {
        const blob = normalizeForSearch(`${b.category} ${b.number} ${b.title} ${b.result} ${sess.label}`);
        for (const tk of tokens) {
          if (!blob.includes(tk)) return false;
        }
      }
      return true;
    });

    if (filteredBills.length === 0) continue;
    matchedCount += filteredBills.length;

    const dayoriLink = sess.dayori_url
      ? `<a href="${escapeHtml(sess.dayori_url)}" target="_blank" rel="noopener noreferrer">市議会だより${escapeHtml(sess.dayori_issue)} ↗</a>`
      : "";
    const minutesLink = sess.minutes_url
      ? `<a href="${escapeHtml(sess.minutes_url)}" target="_blank" rel="noopener noreferrer">公式会議録 ↗</a>`
      : "";
    const rowsHtml = filteredBills
      .map((b) => {
        const isNegative = b.result.includes("否決") || b.result.includes("不採択");
        const resultCls = isNegative ? "vote-result-badge is-negative" : "vote-result-badge";
        const splitLinkHtml = b.is_split && sess.dayori_url
          ? `<div class="vote-split-box">
               <span class="vote-split-tag">賛否が分かれた議案</span>
               <a class="vote-dayori-link" href="${escapeHtml(sess.dayori_url)}" target="_blank" rel="noopener noreferrer">
                 各議員の賛否は市議会だより${escapeHtml(sess.dayori_issue)}${sess.dayori_pages_label ? `（${escapeHtml(sess.dayori_pages_label)}）` : ""}に掲載 ↗
               </a>
             </div>`
          : "";

        return `
          <li class="vote-bill-item${b.is_split ? " is-split" : ""}">
            <div class="vote-bill-main">
              <div class="vote-bill-meta">
                <span class="vote-bill-cat">${escapeHtml(b.category)}</span>
                <span class="vote-bill-num">${escapeHtml(b.number)}</span>
              </div>
              <p class="vote-bill-title">${escapeHtml(b.title)}</p>
              ${splitLinkHtml}
            </div>
            <span class="${resultCls}">${escapeHtml(b.result)}</span>
          </li>
        `;
      })
      .join("");

    groupsHtml.push(`
      <section class="vote-session-group">
        <div class="vote-session-header">
          <h3 class="vote-session-title">${escapeHtml(sess.label)}</h3>
          <div class="vote-session-links">
            <a href="${escapeHtml(sess.kekka_url)}" target="_blank" rel="noopener noreferrer">公式の議決結果PDF ↗</a>
            ${dayoriLink}
            ${minutesLink}
          </div>
        </div>
        <ul class="vote-bill-list">${rowsHtml}</ul>
      </section>
    `);
  }

  if (countEl) {
    const scopeLabel = state.votesScope === "split" ? "賛否が分かれた議案" : "議案・請願";
    countEl.textContent = `${scopeLabel}：${matchedCount}件を表示`;
  }

  if (groupsHtml.length === 0) {
    let message = "条件に一致する議案が見つかりませんでした。";
    if (selected && state.votesScope === "split" && pending.length) {
      message = "この会議の賛否の内訳は確認後に掲載します。";
    } else if (selected && state.votesScope === "split" && !selected.bills.some((b) => b.is_split)) {
      message = "この会議で賛否が分かれた議案はありません。";
    }
    listEl.innerHTML = `<div class="empty-state"><p>${message}</p></div>`;
  } else {
    listEl.innerHTML = groupsHtml.join("");
  }
}

const originalTextCache = new Map();

function formatTurnSpeaker(turn) {
  const title = turn.title || "";
  const name = turn.name || "";
  if (turn.role === "councilor") {
    return `${name} ${title}`.trim() || "質問議員";
  }
  if (title && name) return `${title}（${name}）`;
  return title || name || "市側答弁";
}

async function openOriginalModal(questionId, fallbackMeta) {
  const dialog = document.getElementById("orig-dialog");
  const titleEl = document.getElementById("orig-dialog-title");
  const bodyEl = document.getElementById("orig-dialog-body");
  if (!dialog || !titleEl || !bodyEl) return;

  titleEl.textContent = `原文：${fallbackMeta.councilor} 議員（${fallbackMeta.dateLabel}・${fallbackMeta.sessionName}）`;
  bodyEl.innerHTML = `<p class="orig-loading">原文を読み込んでいます…</p>`;
  bodyEl.scrollTop = 0;

  if (!dialog.open) {
    dialog.showModal();
  }

  try {
    let data = originalTextCache.get(questionId);
    if (!data) {
      const res = await fetch(`data/originals/${encodeURIComponent(questionId)}.json`, {
        cache: "default",
      });
      if (!res.ok) throw new Error("原文データの読み込みに失敗しました。");
      data = await res.json();
      originalTextCache.set(questionId, data);
    }

    const questioner = data.questioner || fallbackMeta.councilor;
    const dateLabel = data.date ? formatDateJp(data.date) : fallbackMeta.dateLabel;
    const sessionName = data.session_name || fallbackMeta.sessionName;
    const meetingTitle = data.meeting_title || sessionName;
    const sourceUrl = data.source_url || fallbackMeta.sourceUrl;
    const turns = data.turns || [];

    titleEl.textContent = `原文：${questioner} 議員（${dateLabel}・${sessionName}）`;

    const jumpButtonsHtml = turns
      .map((t, idx) => {
        const label = formatTurnSpeaker(t);
        const cls = t.role === "councilor" ? "orig-jump-btn orig-jump-btn--q" : "orig-jump-btn";
        return `<button type="button" class="${cls}" data-jump-target="orig-turn-${idx}">${escapeHtml(label)}</button>`;
      })
      .join("");

    const turnsHtml = turns
      .map((t, idx) => {
        const isQ = t.role === "councilor";
        const roleCls = isQ ? "orig-turn--q" : "orig-turn--a";
        const roleLabel = isQ ? "質問（最初の質問）" : "市の答弁（最初の答弁）";
        const speaker = formatTurnSpeaker(t);
        return `
          <section id="orig-turn-${idx}" class="orig-turn ${roleCls}">
            <div class="orig-turn-head">
              <span class="orig-role">${roleLabel}</span>
              <strong>${escapeHtml(speaker)}</strong>
            </div>
            <div class="orig-text">${escapeHtml(t.text || "")}</div>
          </section>
        `;
      })
      .join("");

    const siblingTopics = state.flatTopics.filter((t) => t.questionId === questionId);
    const siblingTopicsHtml =
      siblingTopics.length > 1
        ? `<div class="orig-topics-bar">
             <span class="orig-jump-label">この日の一般質問（全${siblingTopics.length}話題）：</span>
             <div class="orig-topics-list">
               ${siblingTopics
                 .map((t) => {
                   const isCurrent = t.cardId === fallbackMeta.cardId;
                   return `<span class="orig-topic-pill${isCurrent ? " is-current" : ""}">${escapeHtml(t.title)}</span>`;
                 })
                 .join("")}
             </div>
           </div>`
        : "";

    bodyEl.innerHTML = `
      <p class="orig-note">
        出典：弘前市議会 ${escapeHtml(meetingTitle)}（${escapeHtml(dateLabel)}）／
        この議員のこの日の最初の質問と、市の最初の答弁の原文（全文）です。再質問以降のやり取りは
        <a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer">公式会議録 ↗</a>
        でご確認ください。
      </p>
      ${siblingTopicsHtml}
      ${
        turns.length > 1
          ? `<div class="orig-jump-bar" role="navigation" aria-label="発言者へ移動">
               <span class="orig-jump-label">発言者へ移動：</span>
               <div class="orig-jump-list">${jumpButtonsHtml}</div>
             </div>`
          : ""
      }
      ${turnsHtml || '<p class="orig-loading">表示できる原文データがありません。</p>'}
    `;

    bodyEl.querySelectorAll("[data-jump-target]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = document.getElementById(btn.dataset.jumpTarget);
        if (target) {
          target.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    });
  } catch (err) {
    bodyEl.innerHTML = `
      <p class="orig-note">
        ${escapeHtml(err.message)}
        <a href="${escapeHtml(fallbackMeta.sourceUrl)}" target="_blank" rel="noopener noreferrer">公式会議録 ↗</a>
        から直接ご確認ください。
      </p>
    `;
  }
}

async function init() {
  readUrlState();
  bindEvents();

  const searchInput = document.getElementById("search-input");
  if (searchInput && state.searchQuery) {
    searchInput.value = state.searchQuery;
  }
  document.querySelectorAll("[data-date-sort]").forEach((b) => {
    const active = b.dataset.dateSort === state.dateSort;
    b.classList.toggle("is-active", active);
    b.setAttribute("aria-pressed", String(active));
  });

  try {
    await loadData();
    renderThemeChips();
    renderSessionChips();
    renderTopics();
    renderVotesSessionChips();
    renderVotes();
    renderCouncilors();
    switchTab(state.activeTab);
    focusCardFromHash();
  } catch (err) {
    document.getElementById("topics-list").innerHTML = `
      <div class="empty-state">
        <p>${escapeHtml(err.message)}</p>
      </div>
    `;
  }
}

document.addEventListener("DOMContentLoaded", init);
