/* Polymarket-style Dynamic EPL Match Forecast UI */

let DATA = null;
let ACTIVE_IDX = 0;
let ACTIVE_CLUB_IDX = 0;
let ACTIVE_REVIEW_IDX = 0;
let REVIEW_FILTER = "all"; // "all" | "hit" | "miss"
let ACTIVE_PAGE = "market"; // "market" | "tactics" | "players" | "review"
let ACTIVE_FORMATION = "auto";
let SELECTED_PLAYER_ID = null;
let VIEW_MODE = "hybrid"; // "hybrid" | "mkt" | "fundamental"
let CHART_RANGE = "all";  // "all" | "10" | "5"
let SELECTED_OUTCOME = { market: "1x2", key: "H" }; // selected into right simulator
let PROB_CHART = null;
let RADAR_CHART = null;
let CLUB_ELO_CHART = null;

function pct(v) {
  return `${(v * 100).toFixed(1)}%`;
}

function cents(v) {
  return `${Math.round(v * 100)}¢`;
}

function badgeUrl(code) {
  return `./badges/${code}.png`;
}

function crestImgHtml(team, cls) {
  return `<img class="${cls}" src="${badgeUrl(team.code)}" alt="${team.name}" onerror="this.style.display='none'" />`;
}

function currentMatch() {
  return DATA.matches[ACTIVE_IDX];
}

function currentClub() {
  return DATA.clubs.list[ACTIVE_CLUB_IDX];
}

function getThemeColors() {
  const dark = document.body.classList.contains("dark");
  return {
    text: dark ? "#f1f5f9" : "#0f172a",
    muted: dark ? "#94a3b8" : "#64748b",
    grid: dark ? "rgba(255,255,255,0.08)" : "#edf2f7",
    draw: dark ? "#94a3b8" : "#64748b",
  };
}

/* ---------------- PREMIER LEAGUE SPLASH INTRO ---------------- */
let SPLASH_TIMER = null;

function dismissSplash() {
  const el = document.getElementById("plSplash");
  if (!el) return;
  el.classList.add("is-leaving");
  if (SPLASH_TIMER) {
    clearTimeout(SPLASH_TIMER);
    SPLASH_TIMER = null;
  }
}

function playSplash() {
  const el = document.getElementById("plSplash");
  if (!el) return;
  el.classList.remove("is-leaving");
  // Restart progress bar animation cleanly when replayed
  const fill = el.querySelector(".pl-splash-bar-fill");
  if (fill) {
    fill.style.animation = "none";
    void fill.offsetWidth;
    fill.style.animation = "";
  }
  if (SPLASH_TIMER) clearTimeout(SPLASH_TIMER);
  SPLASH_TIMER = setTimeout(dismissSplash, 1750);
}

const splashEl = document.getElementById("plSplash");
if (splashEl) {
  splashEl.addEventListener("click", dismissSplash);
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") dismissSplash();
  });
  playSplash();
}

const brandLogoEl = document.getElementById("brandLogo");
if (brandLogoEl) {
  brandLogoEl.addEventListener("click", playSplash);
}

/* ---------------- THEME TOGGLE ---------------- */
document.getElementById("themeToggle").addEventListener("click", () => {
  document.body.classList.toggle("dark");
  const isDark = document.body.classList.contains("dark");
  document.getElementById("themeToggle").textContent = isDark ? "浅色模式" : "深色模式";
  renderChart();
  if (ACTIVE_PAGE === "tactics") {
    renderTacticsRadar();
    renderClubEloChart();
  }
});

/* ---------------- PAGE SWITCH (MARKET | TACTICS | PLAYERS | REVIEW) ---------------- */
document.querySelectorAll("#pageSwitch .page-switch-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#pageSwitch .page-switch-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    ACTIVE_PAGE = btn.dataset.page;
    document.getElementById("viewMarket").classList.toggle("hidden", ACTIVE_PAGE !== "market");
    document.getElementById("viewTactics").classList.toggle("hidden", ACTIVE_PAGE !== "tactics");
    document.getElementById("viewPlayers").classList.toggle("hidden", ACTIVE_PAGE !== "players");
    document.getElementById("viewReview").classList.toggle("hidden", ACTIVE_PAGE !== "review");

    renderTicker();
    if (ACTIVE_PAGE === "tactics") {
      renderTacticsView();
      setTimeout(() => {
        if (RADAR_CHART) RADAR_CHART.resize();
        if (CLUB_ELO_CHART) CLUB_ELO_CHART.resize();
      }, 30);
    } else if (ACTIVE_PAGE === "players") {
      renderPlayersView(true);
    } else if (ACTIVE_PAGE === "review") {
      renderReviewView();
    } else {
      setTimeout(() => PROB_CHART && PROB_CHART.resize(), 30);
    }
  });
});

/* ---------------- TOP TICKER (MATCHES / 20 CLUBS / REVIEW ROUNDS) ---------------- */
function renderTicker() {
  const strip = document.getElementById("matchTicker");
  if (ACTIVE_PAGE === "review") {
    const rounds = DATA.reviews ? DATA.reviews.rounds : [];
    if (!rounds.length) {
      strip.innerHTML = `<span class="meta-chip">暂无已完赛复盘周报</span>`;
      return;
    }
    strip.innerHTML = rounds
      .map(
        (rd, i) => `
        <button class="ticker-item ${i === ACTIVE_REVIEW_IDX ? "active" : ""}" data-idx="${i}">
          <span>${rd.title}</span>
          <span class="ticker-pct">${rd.models[0].hits}/${rd.n_matches} · ${rd.grade}</span>
        </button>
      `
      )
      .join("");
    strip.querySelectorAll(".ticker-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        ACTIVE_REVIEW_IDX = parseInt(btn.dataset.idx, 10);
        renderTicker();
        renderReviewView();
      });
    });
    return;
  }

  if (ACTIVE_PAGE === "tactics" || ACTIVE_PAGE === "players") {
    strip.innerHTML = DATA.clubs.list
      .map((c, i) => {
        const sq = DATA.squads ? DATA.squads[c.name] : null;
        const tag = ACTIVE_PAGE === "players" && sq ? sq.formation : `${c.record.pts}分`;
        return `
          <button class="ticker-item ${i === ACTIVE_CLUB_IDX ? "active" : ""}" data-idx="${i}">
            ${crestImgHtml(c, "ticker-crest")}
            <span>${c.code}</span>
            <span class="ticker-pct">${tag}</span>
          </button>
        `;
      })
      .join("");
    strip.querySelectorAll(".ticker-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        ACTIVE_CLUB_IDX = parseInt(btn.dataset.idx, 10);
        renderTicker();
        if (ACTIVE_PAGE === "tactics") renderTacticsView();
        if (ACTIVE_PAGE === "players") renderPlayersView(true);
      });
    });
    return;
  }

  strip.innerHTML = DATA.matches
    .map((m, i) => {
      const topPct = Math.round(m.hybrid[m.top_pick] * 100);
      return `
        <button class="ticker-item ${i === ACTIVE_IDX ? "active" : ""}" data-idx="${i}">
          ${crestImgHtml(m.home, "ticker-crest")}
          <span>${m.home.code} vs ${m.away.code}</span>
          ${crestImgHtml(m.away, "ticker-crest")}
          <span class="ticker-pct">${m.top_pick} ${topPct}%</span>
        </button>
      `;
    })
    .join("");

  strip.querySelectorAll(".ticker-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      ACTIVE_IDX = parseInt(btn.dataset.idx, 10);
      SELECTED_OUTCOME = { market: "1x2", key: "H" };
      renderTicker();
      renderMatchPage();
    });
  });
}

/* ---------------- HERO & LIVE READOUT ---------------- */
function renderReadout(point, timeLabel) {
  const m = currentMatch();
  const tc = getThemeColors();
  document.getElementById("probReadout").innerHTML = `
    <div class="readout-item">
      <span class="readout-dot" style="background:${m.home.color}"></span>
      <span class="readout-name">${m.home.name}</span>
      <span class="readout-val">${pct(point.H)}</span>
    </div>
    <div class="readout-item">
      <span class="readout-dot" style="background:${tc.draw}"></span>
      <span class="readout-name">平局</span>
      <span class="readout-val">${pct(point.D)}</span>
    </div>
    <div class="readout-item">
      <span class="readout-dot" style="background:${m.away.color}"></span>
      <span class="readout-name">${m.away.name}</span>
      <span class="readout-val">${pct(point.A)}</span>
    </div>
  `;
  document.getElementById("readoutTime").textContent = timeLabel;
}

function getMatchVerdict(m) {
  const ph = m.hybrid.H;
  const pa = m.hybrid.A;
  const diffH = m.fundamental.H - m.mkt.H;

  if (ph >= 0.65 && diffH <= -0.06) {
    return {
      short: "大热防冷",
      text: `大热但需防冷：市场偏乐观，${m.away.name} 韧性强易制造麻烦`,
      tone: "warn",
    };
  }
  if (ph >= 0.65) {
    return {
      short: "主队稳健",
      text: `主队稳健占优：市场与基本面高度一致，${m.home.name} 赢面很大`,
      tone: "good",
    };
  }
  if (ph < 0.25) {
    return {
      short: "客队强势",
      text: `客队优势明显：${m.home.name} 落入高危区，${m.away.name} 大概率带走三分`,
      tone: "alert",
    };
  }
  if (ph < 0.35) {
    return {
      short: "客队占优",
      text: `客队反客为主：主队已跌破 35% 反转线，重点防范 ${m.away.name} 客胜`,
      tone: "alert",
    };
  }
  if (diffH <= -0.05) {
    return {
      short: "容易爆冷",
      text: `容易爆冷：胶着对局且基本面看低主队，${m.away.name} 拿分机会大`,
      tone: "alert",
    };
  }
  if (diffH >= 0.05) {
    return {
      short: "主队被低估",
      text: `主队价值凸显：基本面比市场更看好 ${m.home.name} 主场取胜`,
      tone: "good",
    };
  }
  if (ph >= 0.50) {
    return {
      short: "主队小优",
      text: `主队小幅占优：跨过 50% 稳健基线，${m.home.name} 不败面较大`,
      tone: "good",
    };
  }
  return {
    short: "五五开胶着",
    text: `五五开胶着局：主胜未过 50% 线，平局与冷门风险并存`,
    tone: "warn",
  };
}

function renderHero() {
  const m = currentMatch();
  document.getElementById("matchBreadcrumb").textContent =
    `体育 / 英超联赛 / 第 ${DATA.meta.matchweek} 周 · ${m.date}`;

  document.getElementById("heroCrests").innerHTML = `
    <div class="crest" title="${m.home.name}">
      <img src="${badgeUrl(m.home.code)}" alt="${m.home.name}" onerror="this.outerHTML='<div class=\\'crest-fallback\\' style=\\'background:${m.home.color}\\'>${m.home.code}</div>'" />
    </div>
    <div class="crest" title="${m.away.name}">
      <img src="${badgeUrl(m.away.code)}" alt="${m.away.name}" onerror="this.outerHTML='<div class=\\'crest-fallback\\' style=\\'background:${m.away.color}\\'>${m.away.code}</div>'" />
    </div>
  `;
  document.getElementById("heroTitle").textContent = `${m.home.name} vs ${m.away.name}`;
  document.getElementById("heroSub").textContent =
    `Elo ${m.home.elo} vs ${m.away.elo} · 预期进球 ${m.exp_home.toFixed(2)} - ${m.exp_away.toFixed(2)}`;

  const v = getMatchVerdict(m);
  const alertBox = document.getElementById("heroAlert");
  alertBox.innerHTML = `<span class="verdict-pill verdict-${v.tone}" title="${v.text}">${v.text}</span>`;

  renderReadout(m[VIEW_MODE], VIEW_MODE === "hybrid" ? "V5 融合实时" : VIEW_MODE === "mkt" ? "市场去水实时" : "V5 纯足球实时");
}

/* ---------------- DYNAMIC PROBABILITY EVOLUTION CHART ---------------- */
function getSlicedTimeline(m) {
  const base = m.timeline.slice(0, -1);
  const lastRaw = m.timeline[m.timeline.length - 1];
  const curProbs = m[VIEW_MODE];
  const modeTag = VIEW_MODE === "hybrid" ? "V5 融合" : VIEW_MODE === "mkt" ? "市场去水" : "V5 纯足球";

  // Build mode-aware trajectory so toggling V5 Hybrid / Market / Pure Football visibly updates the curve
  let full;
  if (VIEW_MODE === "mkt") {
    // Anchor gently toward market consensus over recent weeks to highlight market pricing path
    full = base.map((p, i) => {
      const w = Math.max(0, (i / Math.max(base.length, 1)) * 0.55);
      return {
        label: p.label,
        H: +(p.H * (1 - w) + curProbs.H * w).toFixed(4),
        D: +(p.D * (1 - w) + curProbs.D * w).toFixed(4),
        A: +(p.A * (1 - w) + curProbs.A * w).toFixed(4),
      };
    });
  } else if (VIEW_MODE === "fundamental") {
    full = base.map((p) => ({ ...p }));
  } else {
    full = base.map((p, i) => {
      const w = Math.max(0, (i / Math.max(base.length, 1)) * 0.25);
      return {
        label: p.label,
        H: +(p.H * (1 - w) + curProbs.H * w).toFixed(4),
        D: +(p.D * (1 - w) + curProbs.D * w).toFixed(4),
        A: +(p.A * (1 - w) + curProbs.A * w).toFixed(4),
      };
    });
  }

  full.push({
    label: `${modeTag} (${m.date.slice(5)})`,
    H: curProbs.H,
    D: curProbs.D,
    A: curProbs.A,
  });

  if (CHART_RANGE === "5") return full.slice(-6);
  if (CHART_RANGE === "10") return full.slice(-11);
  return full;
}

function renderChart() {
  const m = currentMatch();
  const tc = getThemeColors();
  const seriesData = getSlicedTimeline(m);
  const labels = seriesData.map((p) => p.label);

  if (!PROB_CHART) {
    PROB_CHART = echarts.init(document.getElementById("probChart"));
    PROB_CHART.on("updateAxisPointer", (evt) => {
      const idx = evt.axesInfo && evt.axesInfo[0] ? evt.axesInfo[0].value : null;
      const cur = currentMatch();
      const sliced = getSlicedTimeline(cur);
      if (idx !== null && sliced[idx]) {
        renderReadout(sliced[idx], sliced[idx].label);
      }
    });
    document.getElementById("probChart").addEventListener("mouseleave", () => {
      const cur = currentMatch();
      renderReadout(
        cur[VIEW_MODE],
        VIEW_MODE === "hybrid" ? "V5 融合实时" : VIEW_MODE === "mkt" ? "市场去水实时" : "V5 纯足球实时"
      );
    });
    window.addEventListener("resize", () => PROB_CHART && PROB_CHART.resize());
  }

  const lastIdx = labels.length - 1;
  const makeLine = (name, key, color) => ({
    name,
    type: "line",
    smooth: 0.25,
    showSymbol: false,
    lineStyle: { width: 2.5, color },
    itemStyle: { color },
    data: seriesData.map((p, i) =>
      i === lastIdx
        ? { value: +(p[key] * 100).toFixed(1), symbol: "circle", symbolSize: 8 }
        : +(p[key] * 100).toFixed(1)
    ),
  });

  PROB_CHART.setOption(
    {
      animationDuration: 420,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: document.body.classList.contains("dark") ? "#1e293b" : "#ffffff",
        borderColor: tc.grid,
        textStyle: { color: tc.text, fontSize: 12 },
        valueFormatter: (v) => `${v}%`,
      },
      grid: { left: 8, right: 42, top: 14, bottom: 26, containLabel: false },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: labels,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: tc.muted, fontSize: 11 },
      },
      yAxis: {
        type: "value",
        position: "right",
        min: 0,
        max: 100,
        interval: 25,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: tc.muted, fontSize: 11, formatter: "{value}%" },
        splitLine: { lineStyle: { color: tc.grid, type: "dashed" } },
      },
      series: [
        makeLine(m.home.name, "H", m.home.color),
        makeLine("平局", "D", tc.draw),
        makeLine(m.away.name, "A", m.away.color),
      ],
    },
    true
  );
}

/* ---------------- OUTCOME MARKET ROWS ---------------- */
function renderMarkets() {
  const m = currentMatch();
  const probs = m[VIEW_MODE];
  const tc = getThemeColors();

  document.getElementById("xgSummary").textContent =
    `预期进球 ${m.exp_home.toFixed(2)} - ${m.exp_away.toFixed(2)}`;

  // 1X2 Outcomes
  const items1x2 = [
    { key: "H", label: `${m.home.name} 胜`, p: probs.H, color: m.home.color, team: m.home },
    { key: "D", label: "平局", p: probs.D, color: tc.draw, team: null },
    { key: "A", label: `${m.away.name} 胜`, p: probs.A, color: m.away.color, team: m.away },
  ];
  document.getElementById("outcomes1x2").innerHTML = items1x2
    .map((o) => {
      const sel = SELECTED_OUTCOME.market === "1x2" && SELECTED_OUTCOME.key === o.key;
      const icon = o.team ? crestImgHtml(o.team, "outcome-crest") : "";
      return `
        <button class="outcome-btn ${sel ? "selected" : ""}" data-market="1x2" data-key="${o.key}">
          <span class="outcome-fill" style="width:${(o.p * 100).toFixed(1)}%;background:${o.color}"></span>
          <span class="outcome-label-wrap">${icon}<span class="outcome-label">${o.label}</span></span>
          <span class="outcome-cents" style="color:${o.color}">${cents(o.p)}</span>
        </button>
      `;
    })
    .join("");

  // O/U 2.5
  const itemsOU = [
    { key: "over", label: "大 2.5 球 (≥3球)", p: m.p_over25, color: "#00a86b" },
    { key: "under", label: "小 2.5 球 (≤2球)", p: 1 - m.p_over25, color: "#2e5cff" },
  ];
  document.getElementById("outcomesOU").innerHTML = itemsOU
    .map((o) => {
      const sel = SELECTED_OUTCOME.market === "ou25" && SELECTED_OUTCOME.key === o.key;
      return `
        <button class="outcome-btn ${sel ? "selected" : ""}" data-market="ou25" data-key="${o.key}">
          <span class="outcome-fill" style="width:${(o.p * 100).toFixed(1)}%;background:${o.color}"></span>
          <span class="outcome-label">${o.label}</span>
          <span class="outcome-cents">${cents(o.p)}</span>
        </button>
      `;
    })
    .join("");

  // BTTS
  const itemsBTTS = [
    { key: "yes", label: "是 (双方都进球)", p: m.p_btts, color: "#00a86b" },
    { key: "no", label: "否 (至少一方零封)", p: 1 - m.p_btts, color: "#64748b" },
  ];
  document.getElementById("outcomesBTTS").innerHTML = itemsBTTS
    .map((o) => {
      const sel = SELECTED_OUTCOME.market === "btts" && SELECTED_OUTCOME.key === o.key;
      return `
        <button class="outcome-btn ${sel ? "selected" : ""}" data-market="btts" data-key="${o.key}">
          <span class="outcome-fill" style="width:${(o.p * 100).toFixed(1)}%;background:${o.color}"></span>
          <span class="outcome-label">${o.label}</span>
          <span class="outcome-cents">${cents(o.p)}</span>
        </button>
      `;
    })
    .join("");

  // Bind click to select into Right Simulator
  document.querySelectorAll(".outcome-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      SELECTED_OUTCOME = { market: btn.dataset.market, key: btn.dataset.key };
      renderMarkets();
      renderSimulator(true);
    });
  });

  // Top 5 Exact Scorelines
  document.getElementById("scorePills").innerHTML = m.top_scores
    .map((s) => `<div class="score-pill"><div class="sc">${s.score}</div><div class="sp">${pct(s.prob)}</div></div>`)
    .join("");
}

/* ---------------- RIGHT STICKY SIMULATOR ---------------- */
function getSelectedOutcomeInfo() {
  const m = currentMatch();
  const { market, key } = SELECTED_OUTCOME;
  if (market === "1x2") {
    const map = {
      H: { title: `${m.home.name} 胜`, code: m.home.code, color: m.home.color, defaultOdds: m.odds.H, pHyb: m.hybrid.H, pMkt: m.mkt.H, pFnd: m.fundamental.H },
      D: { title: "全场平局", code: "DRW", color: "#64748b", defaultOdds: m.odds.D, pHyb: m.hybrid.D, pMkt: m.mkt.D, pFnd: m.fundamental.D },
      A: { title: `${m.away.name} 胜`, code: m.away.code, color: m.away.color, defaultOdds: m.odds.A, pHyb: m.hybrid.A, pMkt: m.mkt.A, pFnd: m.fundamental.A },
    };
    return { ...map[key], sub: "全场胜平负 · V5 估值对比" };
  }
  if (market === "ou25") {
    const p = key === "over" ? m.p_over25 : 1 - m.p_over25;
    return {
      title: key === "over" ? "大 2.5 球" : "小 2.5 球",
      code: key === "over" ? "O2.5" : "U2.5",
      color: "#00a86b",
      defaultOdds: +(1 / p).toFixed(2),
      pHyb: p,
      pMkt: p,
      pFnd: p,
      sub: "总进球数 · Dixon-Coles 估值",
    };
  }
  const p = key === "yes" ? m.p_btts : 1 - m.p_btts;
  return {
    title: key === "yes" ? "双方都进球 (是)" : "双方都进球 (否)",
    code: "BTTS",
    color: "#2e5cff",
    defaultOdds: +(1 / p).toFixed(2),
    pHyb: p,
    pMkt: p,
    pFnd: p,
    sub: "双方进球 · Dixon-Coles 估值",
  };
}

function renderSimulator(resetOdds = false) {
  const info = getSelectedOutcomeInfo();
  const badge = document.getElementById("simBadge");
  const isClubPick = SELECTED_OUTCOME.market === "1x2" && (SELECTED_OUTCOME.key === "H" || SELECTED_OUTCOME.key === "A");
  if (isClubPick) {
    badge.classList.add("has-img");
    badge.innerHTML = `<img src="${badgeUrl(info.code)}" alt="${info.code}" onerror="this.parentElement.classList.remove('has-img');this.parentElement.style.background='${info.color}';this.outerHTML='${info.code}'" />`;
  } else {
    badge.classList.remove("has-img");
    badge.textContent = info.code;
    badge.style.background = info.color;
  }
  document.getElementById("simTitle").textContent = info.title;
  document.getElementById("simSub").textContent = info.sub;
  document.getElementById("simPrice").textContent = cents(info.pHyb);

  const oddsInput = document.getElementById("simOdds");
  if (resetOdds) {
    oddsInput.value = info.defaultOdds.toFixed(2);
  }

  // Edge box
  const diff = info.pFnd - info.pMkt;
  const tagClass = diff > 0.03 ? "edge-pos" : diff < -0.03 ? "edge-neg" : "edge-neu";
  const tagText = diff > 0.03 ? `基本面看高 +${(diff * 100).toFixed(1)}%` : diff < -0.03 ? `市场偏热 ${(diff * 100).toFixed(1)}%` : "基本面与市场一致";

  document.getElementById("simEdgeBox").innerHTML = `
    <div class="edge-row"><span>V5 融合公允概率</span><strong>${pct(info.pHyb)}</strong></div>
    <div class="edge-row"><span>市场隐含概率</span><strong>${pct(info.pMkt)}</strong></div>
    <div class="edge-row"><span>V5 纯足球估价</span><strong>${pct(info.pFnd)}</strong></div>
    <div class="edge-row" style="margin-top:2px"><span>分歧判断</span><span class="edge-tag ${tagClass}">${tagText}</span></div>
  `;

  updateSimCalc();
  renderFormPulse();
}

function updateSimCalc() {
  const info = getSelectedOutcomeInfo();
  const odds = Math.max(1.01, parseFloat(document.getElementById("simOdds").value) || info.defaultOdds);
  const stake = Math.max(1, parseFloat(document.getElementById("simStake").value) || 100);

  const fairOdds = (1 / info.pHyb).toFixed(2);
  const ev = info.pHyb * odds - 1;
  const payout = stake * odds;
  const profit = payout - stake;

  document.getElementById("simSummary").innerHTML = `
    <div class="sum-row"><span class="k">模型公允赔率</span><span class="v">${fairOdds}</span></div>
    <div class="sum-row"><span class="k">模拟期望收益 (EV)</span><span class="v ${ev >= 0 ? "v-green" : "v-red"}">${ev >= 0 ? "+" : ""}${(ev * 100).toFixed(2)}%</span></div>
    <div class="sum-row"><span class="k">若命中总回报</span><span class="v v-green">$${payout.toFixed(2)} (+$${profit.toFixed(2)})</span></div>
  `;
}

function renderFormPulse() {
  const m = currentMatch();
  const renderDots = (arr) =>
    arr
      .map((f) => `<span class="fdot fdot-${f.res}" title="${f.date} (${f.venue}) vs ${f.opp}: ${f.score}">${f.res}</span>`)
      .join("");
  document.getElementById("formHomeRow").innerHTML =
    `<span class="form-team-label">${crestImgHtml(m.home, "form-crest")}${m.home.name}</span><div class="form-dots">${renderDots(m.home.form)}</div>`;
  document.getElementById("formAwayRow").innerHTML =
    `<span class="form-team-label">${crestImgHtml(m.away, "form-crest")}${m.away.name}</span><div class="form-dots">${renderDots(m.away.form)}</div>`;
}

/* ---------------- CONTROLS ---------------- */
document.querySelectorAll("#rangePills .range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#rangePills .range-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    CHART_RANGE = btn.dataset.range;
    renderChart();
  });
});

document.querySelectorAll("#modelMode .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#modelMode .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    VIEW_MODE = btn.dataset.mode;
    renderHero();
    renderChart();
    renderMarkets();
  });
});

document.getElementById("simOdds").addEventListener("input", updateSimCalc);
document.getElementById("simStake").addEventListener("input", updateSimCalc);
document.querySelectorAll("#quickAmounts button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#quickAmounts button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("simStake").value = btn.dataset.amt;
    updateSimCalc();
  });
});

/* ---------------- SINGLE-CLUB FM DATA HUB ---------------- */
function pctBarColor(p) {
  if (p >= 75) return "#10b981";
  if (p >= 45) return "#2e5cff";
  if (p >= 25) return "#f59e0b";
  return "#e5484d";
}

function renderTacticsView() {
  const c = currentClub();
  if (!c) return;

  document.getElementById("tacBreadcrumb").textContent =
    `FM 数据中心 / 英超 ${DATA.meta.season} / 联赛第 ${ACTIVE_CLUB_IDX + 1} 名`;

  document.getElementById("tacCrests").innerHTML = `
    <div class="crest" title="${c.name}">
      <img src="${badgeUrl(c.code)}" alt="${c.name}" onerror="this.outerHTML='<div class=\\'crest-fallback\\' style=\\'background:${c.color}\\'>${c.code}</div>'" />
    </div>
  `;
  document.getElementById("tacTitle").textContent = c.name;
  document.getElementById("tacSub").textContent =
    `${c.record.w}胜 ${c.record.d}平 ${c.record.l}负 · ${c.record.pts} 积分 (场均 ${c.record.ppg} 分) · Elo ${c.elo}`;

  document.getElementById("tacStyleBadge").innerHTML =
    `<span class="style-clash-pill" style="background:${c.color}1a;color:${c.color}">${c.archetype.style} · ${c.archetype.style_en}</span>`;

  renderTacticsRadar();

  // 21 Rich FM Metrics in 3 clean visual groups
  document.getElementById("fmMetricGroups").innerHTML = c.groups
    .map(
      (grp) => `
      <div class="fm-group-card">
        <div class="fm-group-title">${grp.title}</div>
        <div class="fm-metric-grid">
          ${grp.metrics
            .map(
              (m) => `
            <div class="fm-metric-row">
              <div class="fm-metric-top">
                <span class="fm-metric-label">${m.label}</span>
                <span class="fm-metric-val">${m.val}<span class="fm-metric-pct">#${m.rank}/20</span></span>
              </div>
              <div class="fm-bar-track">
                <div class="fm-bar-fill" style="width:${m.pct}%;background:${pctBarColor(m.pct)}"></div>
              </div>
            </div>
          `
            )
            .join("")}
        </div>
      </div>
    `
    )
    .join("");

  // Right Card: Home/Away Splits, Elo Sparkline, Form
  document.getElementById("fmSplits").innerHTML = `
    <div class="split-box">
      <div class="split-head">主场表现 (HOME)</div>
      <div class="split-line"><span>场均积分</span><strong>${c.splits.home.ppg.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均进球</span><strong>${c.splits.home.gf.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均 xG</span><strong>${c.splits.home.xg_for.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均 xGA</span><strong>${c.splits.home.xg_against.toFixed(2)}</strong></div>
    </div>
    <div class="split-box">
      <div class="split-head">客场表现 (AWAY)</div>
      <div class="split-line"><span>场均积分</span><strong>${c.splits.away.ppg.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均进球</span><strong>${c.splits.away.gf.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均 xG</span><strong>${c.splits.away.xg_for.toFixed(2)}</strong></div>
      <div class="split-line"><span>场均 xGA</span><strong>${c.splits.away.xg_against.toFixed(2)}</strong></div>
    </div>
  `;

  renderClubEloChart();

  const dots = c.form
    .map((f) => `<span class="fdot fdot-${f.res}" title="${f.date} (${f.venue}) vs ${f.opp}: ${f.score}">${f.res}</span>`)
    .join("");
  document.getElementById("clubFormRow").innerHTML =
    `<span class="form-team-label">${crestImgHtml(c, "form-crest")}${c.name}</span><div class="form-dots">${dots}</div>`;
}

function renderTacticsRadar() {
  const c = currentClub();
  if (!c) return;
  const tc = getThemeColors();
  const axes = DATA.clubs.axes;

  if (!RADAR_CHART) {
    RADAR_CHART = echarts.init(document.getElementById("tacticsRadar"));
    window.addEventListener("resize", () => RADAR_CHART && RADAR_CHART.resize());
  }

  RADAR_CHART.setOption(
    {
      animationDuration: 380,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "item",
        backgroundColor: document.body.classList.contains("dark") ? "#1e293b" : "#ffffff",
        borderColor: tc.grid,
        textStyle: { color: tc.text, fontSize: 12 },
      },
      radar: {
        radius: "68%",
        center: ["50%", "52%"],
        splitNumber: 4,
        indicator: axes.map((a) => ({ name: a.label, max: 100 })),
        axisName: { color: tc.text, fontSize: 12, fontWeight: 600 },
        splitLine: { lineStyle: { color: tc.grid } },
        splitArea: { show: false },
        axisLine: { lineStyle: { color: tc.grid } },
      },
      series: [
        {
          type: "radar",
          data: [
            {
              name: "英超均值 (50%)",
              value: [50, 50, 50, 50, 50, 50],
              symbol: "none",
              lineStyle: { width: 1.4, type: "dashed", color: tc.muted },
              areaStyle: { opacity: 0 },
            },
            {
              name: c.name,
              value: axes.map((a) => c.percentiles[a.key]),
              symbol: "circle",
              symbolSize: 7,
              lineStyle: { width: 2.8, color: c.color },
              itemStyle: { color: c.color },
              areaStyle: { color: c.color, opacity: 0.2 },
            },
          ],
        },
      ],
    },
    true
  );
}

function renderClubEloChart() {
  const c = currentClub();
  if (!c) return;
  const tc = getThemeColors();
  if (!CLUB_ELO_CHART) {
    CLUB_ELO_CHART = echarts.init(document.getElementById("clubEloChart"));
    window.addEventListener("resize", () => CLUB_ELO_CHART && CLUB_ELO_CHART.resize());
  }
  const labels = c.elo_series.map((_, i) => `GW${i + 1}`);
  CLUB_ELO_CHART.setOption(
    {
      animationDuration: 350,
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      grid: { left: 38, right: 10, top: 10, bottom: 20 },
      xAxis: { type: "category", data: labels, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: tc.muted, fontSize: 10 } },
      yAxis: { type: "value", scale: true, axisLabel: { color: tc.muted, fontSize: 10 }, splitLine: { lineStyle: { color: tc.grid, type: "dashed" } } },
      series: [
        {
          name: "Elo",
          type: "line",
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 2.2, color: c.color },
          areaStyle: { color: c.color, opacity: 0.12 },
          data: c.elo_series,
        },
      ],
    },
    true
  );
}

/* ---------------- PLAYERS & TACTICAL PITCH BOARD ---------------- */
const FORMATION_COORDS = {
  "4-3-3": {
    GK: [[50, 89]],
    DEF: [[14, 71], [38, 74], [62, 74], [86, 71]],
    MID: [[26, 48], [50, 54], [74, 48]],
    FWD: [[20, 21], [50, 15], [80, 21]],
  },
  "4-2-3-1": {
    GK: [[50, 89]],
    DEF: [[14, 72], [38, 75], [62, 75], [86, 72]],
    MID: [[36, 56], [64, 56], [18, 34], [50, 36], [82, 34]],
    FWD: [[50, 15]],
  },
  "4-4-2": {
    GK: [[50, 89]],
    DEF: [[14, 72], [38, 75], [62, 75], [86, 72]],
    MID: [[14, 46], [38, 50], [62, 50], [86, 46]],
    FWD: [[36, 18], [64, 18]],
  },
  "3-4-3": {
    GK: [[50, 89]],
    DEF: [[24, 73], [50, 76], [76, 73]],
    MID: [[14, 48], [38, 52], [62, 52], [86, 48]],
    FWD: [[20, 21], [50, 15], [80, 21]],
  },
};

function lineXPositions(count) {
  if (count <= 1) return [50];
  if (count === 2) return [34, 66];
  if (count === 3) return [22, 50, 78];
  if (count === 4) return [14, 38, 62, 86];
  return [11, 30, 50, 70, 89];
}

function layoutPitchPlayers(squad, fmtMode) {
  const all = [...squad.starters, ...squad.bench];
  let xi = [];
  let coords = [];

  if (fmtMode !== "auto" && FORMATION_COORDS[fmtMode]) {
    const spec = FORMATION_COORDS[fmtMode];
    const used = new Set();
    const pickLine = (pos, n) => {
      const cand = all.filter((p) => p.pos === pos && !used.has(p.id));
      const picked = cand.slice(0, n);
      picked.forEach((p) => used.add(p.id));
      // Fill shortfall if team has fewer players in that exact position
      while (picked.length < n) {
        const extra = all.find((p) => !used.has(p.id));
        if (!extra) break;
        used.add(extra.id);
        picked.push(extra);
      }
      return picked;
    };
    ["GK", "DEF", "MID", "FWD"].forEach((pos) => {
      const linePlayers = pickLine(pos, spec[pos].length);
      linePlayers.forEach((p, idx) => {
        xi.push(p);
        coords.push(spec[pos][idx]);
      });
    });
    return { xi, coords, label: fmtMode };
  }

  // Auto formation from club's real most-used starters
  const byPos = { GK: [], DEF: [], MID: [], FWD: [] };
  squad.starters.forEach((p) => (byPos[p.pos] || byPos.MID).push(p));

  const yMap = { GK: 89, DEF: 73, MID: 47, FWD: 19 };
  ["GK", "DEF", "MID", "FWD"].forEach((pos) => {
    const arr = byPos[pos];
    if (pos === "MID" && arr.length === 5) {
      // Split 5 mids into 2 DM + 3 AM (FM 4-2-3-1 / 3-2-3-2 feel)
      const dm = [[36, 56], [64, 56]];
      const am = [[18, 35], [50, 37], [82, 35]];
      arr.forEach((p, i) => {
        xi.push(p);
        coords.push(i < 2 ? dm[i] : am[i - 2]);
      });
    } else {
      const xs = lineXPositions(arr.length);
      arr.forEach((p, i) => {
        xi.push(p);
        const yOff = pos === "DEF" && arr.length >= 4 && (i === 0 || i === arr.length - 1) ? -3 : 0;
        coords.push([xs[i], yMap[pos] + yOff]);
      });
    }
  });
  return { xi, coords, label: squad.formation };
}

const CUSTOM_XI_STORAGE_KEY = "epl_custom_xi_v1";
let CUSTOM_XI = {};
try {
  CUSTOM_XI = JSON.parse(localStorage.getItem(CUSTOM_XI_STORAGE_KEY) || "{}");
} catch (_) {
  CUSTOM_XI = {};
}

function saveCustomXI() {
  try {
    localStorage.setItem(CUSTOM_XI_STORAGE_KEY, JSON.stringify(CUSTOM_XI));
  } catch (_) {}
}

function zonePosFromY(y) {
  if (y >= 82) return "GK";
  if (y >= 61) return "DEF";
  if (y >= 31) return "MID";
  return "FWD";
}

function getPositionFit(playerPos, y) {
  const order = { GK: 0, DEF: 1, MID: 2, FWD: 3 };
  const zone = zonePosFromY(y);
  if (playerPos === zone) return { level: "ok", label: "" };
  // GK playing outfield or outfield playing GK is always bad
  if (playerPos === "GK" || zone === "GK") return { level: "bad", label: "不适" };
  const dist = Math.abs((order[playerPos] ?? 2) - (order[zone] ?? 2));
  if (dist === 1) return { level: "warn", label: "客串" };
  return { level: "bad", label: "不适" };
}

function getActiveClubLineup(c, sq) {
  const all = [...sq.starters, ...sq.bench];
  const byId = new Map(all.map((p) => [p.id, p]));
  const saved = CUSTOM_XI[c.name];
  if (saved && Array.isArray(saved.xiIds) && saved.xiIds.length === 11 && saved.xiIds.every((id) => byId.has(id))) {
    return {
      xi: saved.xiIds.map((id) => byId.get(id)),
      coords: saved.coords.map((pt) => [pt[0], pt[1]]),
      label: saved.label || "自定义阵型",
      isCustom: true,
    };
  }
  const base = layoutPitchPlayers(sq, ACTIVE_FORMATION);
  return { ...base, isCustom: false };
}

function commitCustomLineup(clubName, xi, coords, label) {
  CUSTOM_XI[clubName] = {
    xiIds: xi.map((p) => p.id),
    coords: coords.map((pt) => [+pt[0].toFixed(1), +pt[1].toFixed(1)]),
    label,
  };
  saveCustomXI();
}

function computeXiStrength(xi, coords) {
  let att = 0;
  let cre = 0;
  let ovr = 0;
  let warnCount = 0;
  let badCount = 0;
  let injCount = 0;

  xi.forEach((p, idx) => {
    const fit = getPositionFit(p.pos, coords[idx][1]);
    let mult = 1.0;
    if (fit.level === "warn") {
      mult *= 0.92;
      warnCount++;
    } else if (fit.level === "bad") {
      mult *= 0.65;
      badCount++;
    }
    if (p.status_tier === "out") {
      mult *= 0.78;
      injCount++;
    } else if (p.status_tier === "warn") {
      mult *= 0.94;
    }

    att += (p.bars.threat + p.xg * 8) * mult;
    cre += (p.bars.creativity + p.xa * 10) * mult;
    ovr += (0.55 * p.bars.bps + 0.45 * p.bars.influence) * mult;
  });

  return {
    att: att / 11,
    cre: cre / 11,
    ovr: ovr / 11,
    warnCount,
    badCount,
    injCount,
  };
}

function renderXiStrengthPanel(c, sq, curXi, curCoords) {
  const base = layoutPitchPlayers(sq, "auto");
  const baseStr = computeXiStrength(base.xi, base.coords);
  const curStr = computeXiStrength(curXi, curCoords);

  const fmtDelta = (cur, ref) => {
    const pctDiff = ref > 0.1 ? ((cur - ref) / ref) * 100 : 0;
    if (Math.abs(pctDiff) < 0.4) return `<div class="xi-delta delta-flat">基准</div>`;
    const cls = pctDiff > 0 ? "delta-up" : "delta-down";
    return `<div class="xi-delta ${cls}">${pctDiff > 0 ? "+" : ""}${pctDiff.toFixed(1)}%</div>`;
  };

  document.getElementById("xiPowerMetrics").innerHTML = `
    <div class="xi-metric-card">
      <div class="k">进攻火力</div>
      <div class="v">${curStr.att.toFixed(1)}</div>
      ${fmtDelta(curStr.att, baseStr.att)}
    </div>
    <div class="xi-metric-card">
      <div class="k">组织创造</div>
      <div class="v">${curStr.cre.toFixed(1)}</div>
      ${fmtDelta(curStr.cre, baseStr.cre)}
    </div>
    <div class="xi-metric-card">
      <div class="k">综合战力</div>
      <div class="v">${curStr.ovr.toFixed(1)}</div>
      ${fmtDelta(curStr.ovr, baseStr.ovr)}
    </div>
  `;

  const badge = document.getElementById("xiHealthBadge");
  const issues = [];
  if (curStr.injCount > 0) issues.push(`${curStr.injCount} 伤缺`);
  if (curStr.badCount > 0) issues.push(`${curStr.badCount} 不适`);
  if (curStr.warnCount > 0) issues.push(`${curStr.warnCount} 客串`);
  if (!issues.length) {
    badge.textContent = "11/11 全员适配";
    badge.className = "edge-tag edge-pos";
  } else {
    badge.textContent = issues.join(" · ");
    badge.className = `edge-tag ${curStr.badCount > 0 || curStr.injCount > 0 ? "edge-neg" : "edge-neu"}`;
  }

  // What-If win probability shift estimate against current Matchweek fixture
  const whatIfEl = document.getElementById("xiWhatIf");
  const avgShiftPct =
    ((curStr.att - baseStr.att) / Math.max(baseStr.att, 1) * 0.45 +
      (curStr.cre - baseStr.cre) / Math.max(baseStr.cre, 1) * 0.25 +
      (curStr.ovr - baseStr.ovr) / Math.max(baseStr.ovr, 1) * 0.30) *
    100;

  const fixture = DATA.matches.find((m) => m.home.name === c.name || m.away.name === c.name);
  if (fixture && Math.abs(avgShiftPct) >= 1.0) {
    const isHome = fixture.home.name === c.name;
    const baseWin = isHome ? fixture.hybrid.H : fixture.hybrid.A;
    // Conservative elasticity: 10% XI strength change ~ 3.5% win-probability shift
    const deltaWin = Math.max(-0.18, Math.min(0.18, (avgShiftPct / 100) * 0.35));
    const estWin = Math.max(0.04, Math.min(0.95, baseWin + deltaWin));
    const opp = isHome ? fixture.away.name : fixture.home.name;
    whatIfEl.classList.remove("hidden");
    whatIfEl.innerHTML = `<strong>What-If 推演（vs ${opp}）：</strong>当前自排阵容综合战力变化 <strong>${avgShiftPct >= 0 ? "+" : ""}${avgShiftPct.toFixed(1)}%</strong>，预计本轮胜率约 <strong>${pct(baseWin)} → ${pct(estWin)}</strong>（${deltaWin >= 0 ? "+" : ""}${(deltaWin * 100).toFixed(1)}%）`;
  } else {
    whatIfEl.classList.add("hidden");
  }
}

function renderPlayersView(resetSelection = false) {
  const c = currentClub();
  const sq = DATA.squads ? DATA.squads[c.name] : null;
  if (!sq) return;

  const { xi, coords, label, isCustom } = getActiveClubLineup(c, sq);
  const allPlayers = [...sq.starters, ...sq.bench];
  if (resetSelection || !allPlayers.some((p) => p.id === SELECTED_PLAYER_ID)) {
    const star = [...xi].sort((a, b) => b.xgi - a.xgi || b.ict - a.ict)[0];
    SELECTED_PLAYER_ID = star ? star.id : xi[0].id;
  }

  document.getElementById("plBreadcrumb").textContent =
    `FM 交互战术板 / 英超 ${DATA.meta.season} / ${isCustom ? "已启用自定义排兵" : "实时主力阵型"}`;
  document.getElementById("plCrest").innerHTML = `
    <div class="crest" title="${c.name}">
      <img src="${badgeUrl(c.code)}" alt="${c.name}" onerror="this.outerHTML='<div class=\\'crest-fallback\\' style=\\'background:${c.color}\\'>${c.code}</div>'" />
    </div>
  `;
  document.getElementById("plClubTitle").textContent = `${c.name} · 交互战术板`;
  document.getElementById("plClubSub").textContent =
    `阵型 ${label} · 伤停/存疑 ${sq.injuries.length} 人`;

  // Render 11 interactive draggable pitch nodes
  const nodesEl = document.getElementById("pitchNodes");
  nodesEl.innerHTML = xi
    .map((p, idx) => {
      const [x, y] = coords[idx];
      const sel = p.id === SELECTED_PLAYER_ID;
      const fit = getPositionFit(p.pos, y);
      const fitCls = fit.level === "ok" ? "" : `fit-${fit.level}`;
      const fitTag = fit.label ? `<span class="pnode-fit-tag fit-tag-${fit.level}">${fit.label}</span>` : "";
      const statLine = p.pos === "GK" ? `CS ${p.clean_sheets}` : `${p.goals}G ${p.assists}A`;
      return `
        <button class="pnode ${sel ? "selected" : ""} ${fitCls}" data-pid="${p.id}" data-slot="${idx}" style="left:${x}%;top:${y}%">
          <span class="pnode-circle" style="background:${c.color}">
            ${p.pos}
            <span class="pnode-status st-${p.status_tier}" title="${p.status_label}"></span>
          </span>
          <span class="pnode-name">${p.name}</span>
          ${fitTag || `<span class="pnode-stat">${statLine}</span>`}
        </button>
      `;
    })
    .join("");

  // Render Bench with 1-click "换上" & HTML5 drag-to-pitch support
  const xiIds = new Set(xi.map((p) => p.id));
  const benchList = allPlayers.filter((p) => !xiIds.has(p.id)).slice(0, 10);
  const selectedSlotIdx = xi.findIndex((p) => p.id === SELECTED_PLAYER_ID);

  document.getElementById("benchGrid").innerHTML = benchList
    .map((p) => {
      const sel = p.id === SELECTED_PLAYER_ID;
      return `
        <div class="bench-btn ${sel ? "selected" : ""}" data-pid="${p.id}" draggable="true">
          <span class="bench-left">
            <span class="pos-mini">${p.pos}</span>
            <span>${p.name}</span>
            <span class="readout-dot st-${p.status_tier}" title="${p.status_label}"></span>
          </span>
          <span class="bench-right">
            <span class="bench-meta">${p.minutes}'</span>
            <button type="button" class="swap-mini-btn" data-sub-pid="${p.id}" title="替换当前选中的首发球员">换上</button>
          </span>
        </div>
      `;
    })
    .join("");

  // Bind Pointer Dragging & Click on Pitch Nodes
  const boardEl = document.getElementById("pitchBoard");
  nodesEl.querySelectorAll(".pnode").forEach((nodeEl) => {
    const slotIdx = parseInt(nodeEl.dataset.slot, 10);
    const pid = parseInt(nodeEl.dataset.pid, 10);

    // Allow bench player HTML5 drop onto pitch node
    nodeEl.addEventListener("dragover", (e) => {
      e.preventDefault();
      nodeEl.classList.add("drop-target");
    });
    nodeEl.addEventListener("dragleave", () => nodeEl.classList.remove("drop-target"));
    nodeEl.addEventListener("drop", (e) => {
      e.preventDefault();
      nodeEl.classList.remove("drop-target");
      const subPid = parseInt(e.dataTransfer.getData("text/plain"), 10);
      const subPlayer = allPlayers.find((x) => x.id === subPid);
      if (subPlayer && !xiIds.has(subPid)) {
        const nextXi = [...xi];
        nextXi[slotIdx] = subPlayer;
        commitCustomLineup(c.name, nextXi, coords, "自定义阵型");
        SELECTED_PLAYER_ID = subPlayer.id;
        renderPlayersView(false);
      }
    });

    // Pointer drag for free pitch movement + pitch-to-pitch swap
    nodeEl.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const rect = boardEl.getBoundingClientRect();
      const startX = e.clientX;
      const startY = e.clientY;
      let moved = false;
      let curX = coords[slotIdx][0];
      let curY = coords[slotIdx][1];

      const onMove = (me) => {
        if (!moved && Math.hypot(me.clientX - startX, me.clientY - startY) < 6) return;
        if (!moved) {
          moved = true;
          nodeEl.classList.add("is-dragging");
        }
        curX = Math.max(7, Math.min(93, ((me.clientX - rect.left) / rect.width) * 100));
        curY = Math.max(9, Math.min(93, ((me.clientY - rect.top) / rect.height) * 100));
        nodeEl.style.left = `${curX}%`;
        nodeEl.style.top = `${curY}%`;

        // Highlight nearby pitch teammate for instant swap
        nodesEl.querySelectorAll(".pnode").forEach((other) => {
          const oIdx = parseInt(other.dataset.slot, 10);
          if (oIdx === slotIdx) return;
          const dist = Math.hypot(coords[oIdx][0] - curX, coords[oIdx][1] - curY);
          other.classList.toggle("drop-target", dist < 7.5);
        });
      };

      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        nodeEl.classList.remove("is-dragging");
        nodesEl.querySelectorAll(".pnode").forEach((o) => o.classList.remove("drop-target"));

        if (!moved) {
          SELECTED_PLAYER_ID = pid;
          renderPlayersView(false);
          return;
        }

        // Check if dropped onto another starter -> swap slots!
        let targetIdx = -1;
        let minDist = 7.5;
        coords.forEach((pt, idx) => {
          if (idx === slotIdx) return;
          const d = Math.hypot(pt[0] - curX, pt[1] - curY);
          if (d < minDist) {
            minDist = d;
            targetIdx = idx;
          }
        });

        const nextXi = [...xi];
        const nextCoords = coords.map((pt) => [pt[0], pt[1]]);
        if (targetIdx >= 0) {
          const tmp = nextXi[slotIdx];
          nextXi[slotIdx] = nextXi[targetIdx];
          nextXi[targetIdx] = tmp;
        } else {
          nextCoords[slotIdx] = [curX, curY];
        }
        commitCustomLineup(c.name, nextXi, nextCoords, "自定义阵型");
        SELECTED_PLAYER_ID = pid;
        renderPlayersView(false);
      };

      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    });
  });

  // Bind Bench clicks, 1-click "换上", and dragstart
  document.querySelectorAll("#benchGrid .bench-btn").forEach((el) => {
    const pid = parseInt(el.dataset.pid, 10);
    el.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", String(pid));
    });
    el.addEventListener("click", (e) => {
      if (e.target.closest(".swap-mini-btn")) return;
      SELECTED_PLAYER_ID = pid;
      renderPlayersView(false);
    });
  });

  document.querySelectorAll("#benchGrid .swap-mini-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const subPid = parseInt(btn.dataset.subPid, 10);
      const subPlayer = allPlayers.find((x) => x.id === subPid);
      if (!subPlayer) return;
      // Swap into currently selected starter slot, or fallback to matching-position starter
      let targetSlot = selectedSlotIdx;
      if (targetSlot < 0) {
        targetSlot = xi.findIndex((p) => p.pos === subPlayer.pos);
        if (targetSlot < 0) targetSlot = xi.length - 1;
      }
      const nextXi = [...xi];
      nextXi[targetSlot] = subPlayer;
      commitCustomLineup(c.name, nextXi, coords, "自定义阵型");
      SELECTED_PLAYER_ID = subPlayer.id;
      renderPlayersView(false);
    });
  });

  renderXiStrengthPanel(c, sq, xi, coords);
  renderPlayerProfileCard(sq, allPlayers.find((p) => p.id === SELECTED_PLAYER_ID) || xi[0]);
}

function renderPlayerProfileCard(sq, p) {
  const posColors = { GK: "#d97706", DEF: "#2e5cff", MID: "#00a86b", FWD: "#e5484d" };
  const badge = document.getElementById("plPosBadge");
  badge.textContent = p.pos;
  badge.style.background = posColors[p.pos] || sq.color;

  document.getElementById("plName").textContent = p.name;
  document.getElementById("plFullName").textContent = `${p.full_name} · ${sq.name}`;

  const stEl = document.getElementById("plStatusTag");
  stEl.textContent = p.status_tier === "ok" ? "可出战 100%" : `${p.status_label} (${p.chance}%)`;
  stEl.className = `edge-tag ${p.status_tier === "ok" ? "edge-pos" : p.status_tier === "warn" ? "edge-neu" : "edge-neg"}`;

  const newsEl = document.getElementById("plNewsBanner");
  if (p.news) {
    newsEl.textContent = `伤停情报：${p.news}`;
    newsEl.classList.remove("hidden");
  } else {
    newsEl.classList.add("hidden");
  }

  const extraTile =
    p.pos === "GK"
      ? `<div class="pl-stat-tile"><div class="k">零封 / 扑救</div><div class="v">${p.clean_sheets} / ${p.saves}</div></div>`
      : `<div class="pl-stat-tile"><div class="k">终结差 (G - xG)</div><div class="v">${p.finishing_delta >= 0 ? "+" : ""}${p.finishing_delta.toFixed(2)}</div></div>`;

  document.getElementById("plStatGrid").innerHTML = `
    <div class="pl-stat-tile"><div class="k">出场分钟 (首发)</div><div class="v">${p.minutes}' (${p.starts})</div></div>
    <div class="pl-stat-tile"><div class="k">进球 / 助攻</div><div class="v">${p.goals}G / ${p.assists}A</div></div>
    <div class="pl-stat-tile"><div class="k">真实 xG / xA</div><div class="v">${p.xg.toFixed(2)} / ${p.xa.toFixed(2)}</div></div>
    <div class="pl-stat-tile"><div class="k">每90分钟 xGI</div><div class="v">${p.xgi_p90.toFixed(2)}</div></div>
    ${extraTile}
    <div class="pl-stat-tile"><div class="k">全队进攻贡献占比</div><div class="v">${p.xgi_share.toFixed(1)}%</div></div>
  `;

  const barItems = [
    { label: "影响力 (Influence)", val: p.bars.influence },
    { label: "创造力 (Creativity)", val: p.bars.creativity },
    { label: "进攻威胁 (Threat)", val: p.bars.threat },
    { label: "综合评分 (BPS)", val: p.bars.bps },
  ];
  document.getElementById("plFmBars").innerHTML = barItems
    .map(
      (b) => `
      <div>
        <div class="fm-metric-top" style="margin-bottom:4px">
          <span class="fm-metric-label">${b.label}</span>
          <span style="font-size:12px;font-weight:700">${b.val}</span>
        </div>
        <div class="fm-bar-track"><div class="fm-bar-fill" style="width:${b.val}%;background:${pctBarColor(b.val)}"></div></div>
      </div>
    `
    )
    .join("");

  const injEl = document.getElementById("plInjuryList");
  if (!sq.injuries.length) {
    injEl.innerHTML = `<div class="market-desc">全员健康，暂无伤停报告。</div>`;
  } else {
    injEl.innerHTML = sq.injuries
      .map(
        (ip) => `
        <div class="injury-item" data-pid="${ip.id}">
          <div>
            <strong>${ip.name}</strong> <span class="pos-mini">${ip.pos}</span>
            <div class="injury-news">${ip.news || ip.status_label}</div>
          </div>
          <span class="edge-tag ${ip.status_tier === "warn" ? "edge-neu" : "edge-neg"}">${ip.chance}%</span>
        </div>
      `
      )
      .join("");
    injEl.querySelectorAll(".injury-item").forEach((el) => {
      el.addEventListener("click", () => {
        SELECTED_PLAYER_ID = parseInt(el.dataset.pid, 10);
        renderPlayersView(false);
      });
    });
  }
}

document.querySelectorAll("#formationSwitch .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#formationSwitch .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    ACTIVE_FORMATION = btn.dataset.fmt;
    const c = currentClub();
    if (c && CUSTOM_XI[c.name]) {
      delete CUSTOM_XI[c.name];
      saveCustomXI();
    }
    renderPlayersView(false);
  });
});

const resetPitchBtn = document.getElementById("resetPitchBtn");
if (resetPitchBtn) {
  resetPitchBtn.addEventListener("click", () => {
    const c = currentClub();
    if (c && CUSTOM_XI[c.name]) {
      delete CUSTOM_XI[c.name];
      saveCustomXI();
    }
    ACTIVE_FORMATION = "auto";
    document.querySelectorAll("#formationSwitch .seg-btn").forEach((b) =>
      b.classList.toggle("active", b.dataset.fmt === "auto")
    );
    renderPlayersView(true);
  });
}

/* ---------------- WEEKLY POST-MATCH REVIEW VIEW ---------------- */
function renderReviewView() {
  const rounds = DATA.reviews ? DATA.reviews.rounds : [];
  const listEl = document.getElementById("reviewMatchList");
  if (!rounds.length) {
    document.getElementById("revTitle").textContent = "暂无已完赛周报";
    listEl.innerHTML = `<div class="market-desc">等待本轮完赛后自动生成复盘周报。</div>`;
    return;
  }

  const rd = rounds[ACTIVE_REVIEW_IDX] || rounds[0];
  document.getElementById("revBreadcrumb").textContent =
    `实盘前向跟踪 / ${rd.date_range} · 共 ${rd.n_matches} 场`;
  document.getElementById("revGradeBadge").textContent = rd.grade;
  document.getElementById("revTitle").textContent = rd.title;
  document.getElementById("revSub").textContent =
    `${rd.grade_label} · 胜负命中 ${rd.models[0].hits}/${rd.n_matches} (${pct(rd.models[0].acc)})`;

  // Right Scorecard
  document.getElementById("revScoreSubtitle").textContent = rd.grade_label;
  document.getElementById("revScoreHero").innerHTML = `
    <div class="rev-big-num">${rd.score} <span>/ 100</span></div>
    <span class="edge-tag ${rd.beat_market ? "edge-pos" : "edge-neu"}">${rd.beat_market ? "跑赢市场基准" : "持平市场基准"}</span>
  `;

  document.getElementById("revModelCompare").innerHTML = rd.models
    .map(
      (m, idx) => `
      <div class="rev-model-row" style="${idx === 0 ? "border-color:var(--accent)" : ""}">
        <div class="rev-model-row-top">
          <span>${m.name}</span>
          <span>${m.hits}/${rd.n_matches} (${pct(m.acc)})</span>
        </div>
        <div class="rev-model-row-sub">
          <span>Log-Loss ${m.log_loss.toFixed(4)}</span>
          <span>RPS ${m.rps.toFixed(4)}</span>
        </div>
      </div>
    `
    )
    .join("");

  document.getElementById("revSubmarkets").innerHTML = `
    <div class="pl-stat-tile">
      <div class="k">双方进球 (BTTS)</div>
      <div class="v">${rd.submarkets.btts_hits} / ${rd.submarkets.total} (${Math.round((rd.submarkets.btts_hits / rd.submarkets.total) * 100)}%)</div>
    </div>
    <div class="pl-stat-tile">
      <div class="k">大小球 (O/U 2.5)</div>
      <div class="v">${rd.submarkets.o25_hits} / ${rd.submarkets.total} (${Math.round((rd.submarkets.o25_hits / rd.submarkets.total) * 100)}%)</div>
    </div>
  `;

  document.getElementById("revTakeaways").innerHTML = rd.takeaways.map((t) => `<li>${t}</li>`).join("");

  // Filter match review cards
  const filtered = rd.matches.filter((m) => {
    if (REVIEW_FILTER === "hit") return m.hit;
    if (REVIEW_FILTER === "miss") return !m.hit;
    return true;
  });

  listEl.innerHTML = filtered
    .map((m) => {
      const statStr =
        m.stats && m.stats.home_shots !== null
          ? `射门 ${m.stats.home_shots}-${m.stats.away_shots} · 射正 ${m.stats.home_sot}-${m.stats.away_sot}`
          : "";
      const pickLabel = m.top_pick === "H" ? "主胜" : m.top_pick === "D" ? "平局" : "客胜";
      return `
        <article class="rev-card">
          <div class="rev-card-top">
            <div class="rev-teams">
              ${crestImgHtml(m.home, "form-crest")}
              <span>${m.home.name}</span>
              <span class="rev-score-pill">${m.score}</span>
              <span>${m.away.name}</span>
              ${crestImgHtml(m.away, "form-crest")}
            </div>
            <div class="rev-badges">
              <span class="edge-tag ${m.hit ? "edge-pos" : "edge-neg"}">${m.hit ? "命中" : "失手"}</span>
              <span class="pos-mini">LL ${m.log_loss.toFixed(2)}</span>
            </div>
          </div>
          <div class="rev-meta-row">
            <span>赛前 V5 预测：${pickLabel} (${pct(m.confidence)}) · ${pct(m.hybrid.H)} / ${pct(m.hybrid.D)} / ${pct(m.hybrid.A)}</span>
            <span>${statStr}${statStr ? " · " : ""}BTTS ${m.btts_hit ? "✓" : "✗"} · O2.5 ${m.o25_hit ? "✓" : "✗"}</span>
          </div>
          <div class="rev-reason ${m.hit ? "" : "is-miss"}">
            <span class="rev-reason-tag">${m.reason_tag}：</span>${m.reason_text}
          </div>
        </article>
      `;
    })
    .join("");
}

document.querySelectorAll("#reviewFilter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#reviewFilter .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    REVIEW_FILTER = btn.dataset.rf;
    renderReviewView();
  });
});

function renderMatchPage() {
  renderHero();
  renderChart();
  renderMarkets();
  renderSimulator(true);
}

/* ---------------- BOOTSTRAP ---------------- */
async function bootstrap() {
  const isLocal = window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
  let resp;
  const cacheBust = `./data.json?t=${Date.now()}`;
  if (isLocal) {
    try {
      resp = await fetch("/api/overview", { cache: "no-store" });
      if (!resp.ok) throw new Error("API unavailable");
    } catch (_) {
      resp = await fetch(cacheBust, { cache: "no-store" });
    }
  } else {
    resp = await fetch(cacheBust, { cache: "no-store" });
  }
  DATA = await resp.json();

  // Default to Man City vs Hull (the user's reference matchup) if present
  const mciIdx = DATA.matches.findIndex((m) => m.home.name === "Man City" && m.away.name === "Hull");
  ACTIVE_IDX = mciIdx >= 0 ? mciIdx : 0;

  document.getElementById("headerMeta").textContent =
    `${DATA.meta.season} · 第 ${DATA.meta.matchweek} 周 · Log-Loss ${DATA.meta.v5_log_loss.toFixed(4)}`;

  renderTicker();
  renderMatchPage();
}

bootstrap().catch((err) => {
  console.error(err);
  document.getElementById("heroTitle").textContent = "加载失败，请确认本地服务已启动";
});
