/* Polymarket-style Dynamic EPL Match Forecast UI */

let DATA = null;
let ACTIVE_IDX = 0;
let ACTIVE_CLUB_IDX = 0;
let ACTIVE_REVIEW_IDX = 0;
let REVIEW_FILTER = "all"; // "all" | "hit" | "miss"
let ACTIVE_PAGE = "market"; // "market" | "tactics" | "players" | "review" | "paper" | "season"
let PAPER_MODE = "backtest"; // "backtest" | "backtest_max" | "backtest_ou25" | "backtest_ah" | "live"
let PAPER_STRAT_FILTER = "all";
let PAPER_CHART = null;
let SEASON_FILTER = "all"; // "all" | "top" | "bottom"
let ACTIVE_SEASON_CLUB = null;
let SC_POS_CHART = null;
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
  if (ACTIVE_PAGE === "paper") {
    renderPaperChart();
  }
  if (ACTIVE_PAGE === "season") {
    renderSeasonPosChart();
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
    document.getElementById("viewPaper").classList.toggle("hidden", ACTIVE_PAGE !== "paper");
    document.getElementById("viewSeason").classList.toggle("hidden", ACTIVE_PAGE !== "season");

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
    } else if (ACTIVE_PAGE === "paper") {
      renderPaperView();
      setTimeout(() => PAPER_CHART && PAPER_CHART.resize(), 30);
    } else if (ACTIVE_PAGE === "season") {
      renderSeasonView();
      setTimeout(() => SC_POS_CHART && SC_POS_CHART.resize(), 30);
    } else {
      setTimeout(() => PROB_CHART && PROB_CHART.resize(), 30);
    }
  });
});

/* ---------------- TOP TICKER (MATCHES / 20 CLUBS / REVIEW ROUNDS) ---------------- */
function renderTicker() {
  const strip = document.getElementById("matchTicker");
  if (ACTIVE_PAGE === "season") {
    const sc = DATA.supercomputer;
    if (!sc || !sc.table || !sc.table.length) {
      strip.innerHTML = `<span class="meta-chip">暂无赛季预测数据</span>`;
      return;
    }
    if (!ACTIVE_SEASON_CLUB) ACTIVE_SEASON_CLUB = sc.table[0].name;
    strip.innerHTML = sc.table
      .map((r) => {
        const tag = r.p_title >= 5 ? `夺冠 ${r.p_title.toFixed(0)}%` : `${r.xpts.toFixed(1)}分`;
        return `
          <button class="ticker-item ${ACTIVE_SEASON_CLUB === r.name ? "active" : ""}" data-scclub="${r.name}">
            ${crestImgHtml(r, "ticker-crest")}
            <span>${r.code}</span>
            <span class="ticker-pct">${tag}</span>
          </button>
        `;
      })
      .join("");
    strip.querySelectorAll(".ticker-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        ACTIVE_SEASON_CLUB = btn.dataset.scclub;
        renderTicker();
        renderSeasonView();
      });
    });
    return;
  }

  if (ACTIVE_PAGE === "paper") {
    const pt = DATA.paper_trading ? DATA.paper_trading[PAPER_MODE] : null;
    if (!pt || !pt.strategies) {
      strip.innerHTML = `<span class="meta-chip">暂无模拟盘数据</span>`;
      return;
    }
    strip.innerHTML = pt.strategies
      .map((s) => {
        const retSign = s.bankroll_return >= 0 ? "+" : "";
        return `
          <button class="ticker-item ${PAPER_STRAT_FILTER === s.key ? "active" : ""}" data-skey="${s.key}">
            <span class="paper-dot" style="background:${s.color}"></span>
            <span>${s.short_name}</span>
            <span class="ticker-pct">$${Math.round(s.final_equity).toLocaleString()} (${retSign}${s.bankroll_return.toFixed(1)}%)</span>
          </button>
        `;
      })
      .join("");
    strip.querySelectorAll(".ticker-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const k = btn.dataset.skey;
        PAPER_STRAT_FILTER = PAPER_STRAT_FILTER === k ? "all" : k;
        document.querySelectorAll("#paperStratFilter .seg-btn").forEach((b) => {
          b.classList.toggle("active", b.dataset.sf === PAPER_STRAT_FILTER);
        });
        renderTicker();
        renderPaperView();
      });
    });
    return;
  }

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

/* ---------------- PLAYERS & FIXED-SLOT FM TACTICAL PITCH BOARD ---------------- */
const ROLE_CATALOG = {
  GK: [
    { code: "SK", name: "清道夫门将", desc: "站位靠前参与后场出球与防线身后清球，适配高位防线。", mult: { att: 0.9, cre: 1.15, ovr: 1.05 } },
    { code: "GK", name: "常规门将", desc: "稳守门线与小禁区制空权，优先降低后场出球失误风险。", mult: { att: 0.85, cre: 0.9, ovr: 1.08 } },
  ],
  CB: [
    { code: "BPD", name: "出球中卫", desc: "防守之余承担后场直塞与长传发起进攻的组织职责。", mult: { att: 0.95, cre: 1.18, ovr: 1.02 } },
    { code: "CD", name: "常规中卫", desc: "专注禁区盯人、解围与高空球对抗，稳固防线核心。", mult: { att: 0.9, cre: 0.9, ovr: 1.08 } },
  ],
  FB: [
    { code: "WB", name: "进攻边卫", desc: "高频套边插上送出传中，直接拉宽前场进攻宽度。", mult: { att: 1.12, cre: 1.16, ovr: 0.98 } },
    { code: "IWB", name: "内收边卫", desc: "控球时内收至后腰区域增加中场人数，保护防反通道。", mult: { att: 0.95, cre: 1.14, ovr: 1.06 } },
    { code: "FB", name: "常规边卫", desc: "攻守均衡，优先盯防对方边锋并在稳妥时机前插支援。", mult: { att: 0.95, cre: 1.0, ovr: 1.05 } },
  ],
  WB: [
    { code: "CWB", name: "全能翼卫", desc: "独揽整条边路攻防，持续冲击底线与肋部空间。", mult: { att: 1.16, cre: 1.15, ovr: 0.98 } },
    { code: "WB", name: "防守翼卫", desc: "退防时落位五后卫防线，反击时快速前插接应。", mult: { att: 1.0, cre: 1.04, ovr: 1.06 } },
  ],
  DM: [
    { code: "DLP", name: "拖后组织核心", desc: "在防线身前接球调度全局，用长短传控制比赛节奏。", mult: { att: 0.92, cre: 1.2, ovr: 1.04 } },
    { code: "BWM", name: "抢球机器", desc: "大范围扫荡拦截与贴身逼抢，第一时间破坏对手反击。", mult: { att: 0.9, cre: 0.92, ovr: 1.12 } },
    { code: "A", name: "锚人后腰", desc: "严守防线身前危险区域，几乎不前插，专职防线屏障。", mult: { att: 0.85, cre: 0.9, ovr: 1.14 } },
  ],
  CM: [
    { code: "BBM", name: "全能中场", desc: "往返两个禁区之间，既参与中场拦截又后插上抢点射门。", mult: { att: 1.08, cre: 1.06, ovr: 1.06 } },
    { code: "MEZ", name: "伪边锋", desc: "频繁拉向肋部与半空间接球，与边锋形成局部人数优势。", mult: { att: 1.14, cre: 1.12, ovr: 0.98 } },
    { code: "DLP", name: "节拍器", desc: "居中梳理球权分配，稳住控球节奏并送出穿透直塞。", mult: { att: 0.95, cre: 1.18, ovr: 1.04 } },
  ],
  AM: [
    { code: "AP", name: "前场组织核心", desc: "游弋于对方防线与中场之间，专注最后一传与致命直塞。", mult: { att: 1.05, cre: 1.22, ovr: 1.02 } },
    { code: "SS", name: "影锋", desc: "积极前插禁区抢点与二点补射，直接分担中锋进球重任。", mult: { att: 1.2, cre: 0.96, ovr: 1.0 } },
  ],
  W: [
    { code: "IF", name: "内锋", desc: "从边路斜插肋部内切射门，直接威胁球门并拉扯中卫。", mult: { att: 1.2, cre: 1.02, ovr: 1.0 } },
    { code: "W", name: "传统边锋", desc: "紧贴边线突破下底传中，持续撕开对手边路防线。", mult: { att: 1.05, cre: 1.16, ovr: 1.0 } },
    { code: "IW", name: "内切边锋", desc: "内收至半空间组织串联与远射，为套边边卫让出走廊。", mult: { att: 1.1, cre: 1.14, ovr: 1.02 } },
  ],
  ST: [
    { code: "AF", name: "突前前锋", desc: "紧盯对方中卫身后空当反越位冲刺，球队第一终结点。", mult: { att: 1.22, cre: 0.94, ovr: 1.0 } },
    { code: "F9", name: "伪九号", desc: "频频回撤中场接应做球，吸引中卫出击为边锋内切开路。", mult: { att: 1.04, cre: 1.18, ovr: 1.04 } },
    { code: "TF", name: "站桩中锋", desc: "靠身体对抗与头球在禁区支点做墙，主攻传中与定位球。", mult: { att: 1.14, cre: 0.98, ovr: 1.06 } },
  ],
};

const FIXED_FORMATIONS = {
  "4-3-3": [
    { code: "GK", pos: "GK", roleGroup: "GK", x: 50, y: 89 },
    { code: "LB", pos: "DEF", roleGroup: "FB", x: 14, y: 71 },
    { code: "LCB", pos: "DEF", roleGroup: "CB", x: 38, y: 75 },
    { code: "RCB", pos: "DEF", roleGroup: "CB", x: 62, y: 75 },
    { code: "RB", pos: "DEF", roleGroup: "FB", x: 86, y: 71 },
    { code: "LCM", pos: "MID", roleGroup: "CM", x: 26, y: 47 },
    { code: "CDM", pos: "MID", roleGroup: "DM", x: 50, y: 56 },
    { code: "RCM", pos: "MID", roleGroup: "CM", x: 74, y: 47 },
    { code: "LW", pos: "FWD", roleGroup: "W", x: 19, y: 22 },
    { code: "ST", pos: "FWD", roleGroup: "ST", x: 50, y: 15 },
    { code: "RW", pos: "FWD", roleGroup: "W", x: 81, y: 22 },
  ],
  "4-2-3-1": [
    { code: "GK", pos: "GK", roleGroup: "GK", x: 50, y: 89 },
    { code: "LB", pos: "DEF", roleGroup: "FB", x: 14, y: 72 },
    { code: "LCB", pos: "DEF", roleGroup: "CB", x: 38, y: 76 },
    { code: "RCB", pos: "DEF", roleGroup: "CB", x: 62, y: 76 },
    { code: "RB", pos: "DEF", roleGroup: "FB", x: 86, y: 72 },
    { code: "LDM", pos: "MID", roleGroup: "DM", x: 36, y: 57 },
    { code: "RDM", pos: "MID", roleGroup: "DM", x: 64, y: 57 },
    { code: "LW", pos: "MID", roleGroup: "W", x: 18, y: 34 },
    { code: "CAM", pos: "MID", roleGroup: "AM", x: 50, y: 36 },
    { code: "RW", pos: "MID", roleGroup: "W", x: 82, y: 34 },
    { code: "ST", pos: "FWD", roleGroup: "ST", x: 50, y: 15 },
  ],
  "4-4-2": [
    { code: "GK", pos: "GK", roleGroup: "GK", x: 50, y: 89 },
    { code: "LB", pos: "DEF", roleGroup: "FB", x: 14, y: 72 },
    { code: "LCB", pos: "DEF", roleGroup: "CB", x: 38, y: 76 },
    { code: "RCB", pos: "DEF", roleGroup: "CB", x: 62, y: 76 },
    { code: "RB", pos: "DEF", roleGroup: "FB", x: 86, y: 72 },
    { code: "LM", pos: "MID", roleGroup: "W", x: 14, y: 45 },
    { code: "LCM", pos: "MID", roleGroup: "CM", x: 38, y: 51 },
    { code: "RCM", pos: "MID", roleGroup: "DM", x: 62, y: 51 },
    { code: "RM", pos: "MID", roleGroup: "W", x: 86, y: 45 },
    { code: "LST", pos: "FWD", roleGroup: "ST", x: 36, y: 18 },
    { code: "RST", pos: "FWD", roleGroup: "ST", x: 64, y: 18 },
  ],
  "3-4-3": [
    { code: "GK", pos: "GK", roleGroup: "GK", x: 50, y: 89 },
    { code: "LCB", pos: "DEF", roleGroup: "CB", x: 24, y: 74 },
    { code: "CB", pos: "DEF", roleGroup: "CB", x: 50, y: 77 },
    { code: "RCB", pos: "DEF", roleGroup: "CB", x: 76, y: 74 },
    { code: "LWB", pos: "MID", roleGroup: "WB", x: 13, y: 48 },
    { code: "LCM", pos: "MID", roleGroup: "CM", x: 38, y: 53 },
    { code: "RCM", pos: "MID", roleGroup: "DM", x: 62, y: 53 },
    { code: "RWB", pos: "MID", roleGroup: "WB", x: 87, y: 48 },
    { code: "LW", pos: "FWD", roleGroup: "W", x: 20, y: 21 },
    { code: "ST", pos: "FWD", roleGroup: "ST", x: 50, y: 15 },
    { code: "RW", pos: "FWD", roleGroup: "W", x: 80, y: 21 },
  ],
  "5-4-1": [
    { code: "GK", pos: "GK", roleGroup: "GK", x: 50, y: 89 },
    { code: "LWB", pos: "DEF", roleGroup: "WB", x: 12, y: 66 },
    { code: "LCB", pos: "DEF", roleGroup: "CB", x: 31, y: 75 },
    { code: "CB", pos: "DEF", roleGroup: "CB", x: 50, y: 77 },
    { code: "RCB", pos: "DEF", roleGroup: "CB", x: 69, y: 75 },
    { code: "RWB", pos: "DEF", roleGroup: "WB", x: 88, y: 66 },
    { code: "LM", pos: "MID", roleGroup: "W", x: 16, y: 42 },
    { code: "LCM", pos: "MID", roleGroup: "CM", x: 39, y: 48 },
    { code: "RCM", pos: "MID", roleGroup: "DM", x: 61, y: 48 },
    { code: "RM", pos: "MID", roleGroup: "W", x: 84, y: 42 },
    { code: "ST", pos: "FWD", roleGroup: "ST", x: 50, y: 16 },
  ],
};

function resolveFormationKey(squad, fmtMode) {
  if (fmtMode !== "auto" && FIXED_FORMATIONS[fmtMode]) return fmtMode;
  if (FIXED_FORMATIONS[squad.formation]) return squad.formation;
  if (squad.formation === "4-5-1") return "4-2-3-1";
  if (squad.formation === "5-3-2") return "5-4-1";
  if (squad.formation === "3-5-2") return "3-4-3";
  return "4-2-3-1";
}

function layoutPitchPlayers(squad, fmtMode) {
  const fmtKey = resolveFormationKey(squad, fmtMode);
  const slots = FIXED_FORMATIONS[fmtKey];
  const all = [...squad.starters, ...squad.bench];
  const used = new Set();

  const xi = slots.map((slot) => {
    // Pick best available player matching slot's primary position group
    let pick = all.find((p) => p.pos === slot.pos && !used.has(p.id));
    if (!pick) pick = all.find((p) => !used.has(p.id));
    if (pick) used.add(pick.id);
    return pick;
  });

  const roles = slots.map((s) => ROLE_CATALOG[s.roleGroup][0].code);
  return { xi, slots, roles, label: fmtKey };
}

const CUSTOM_XI_STORAGE_KEY = "epl_custom_xi_v2";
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

function getSlotFit(playerPos, slot) {
  if (playerPos === slot.pos) return { level: "ok", label: "" };
  if (playerPos === "GK" || slot.pos === "GK") return { level: "bad", label: "不适" };
  // Wingers / Wingbacks / AMs are natural hybrids between MID & FWD or DEF & MID
  if (
    (slot.roleGroup === "W" && (playerPos === "MID" || playerPos === "FWD")) ||
    (slot.roleGroup === "WB" && (playerPos === "DEF" || playerPos === "MID"))
  ) {
    return { level: "ok", label: "" };
  }
  const order = { GK: 0, DEF: 1, MID: 2, FWD: 3 };
  const dist = Math.abs((order[playerPos] ?? 2) - (order[slot.pos] ?? 2));
  if (dist === 1) return { level: "warn", label: "客串" };
  return { level: "bad", label: "不适" };
}

function getRoleObj(slot, roleCode) {
  const opts = ROLE_CATALOG[slot.roleGroup] || ROLE_CATALOG.CM;
  return opts.find((r) => r.code === roleCode) || opts[0];
}

function getActiveClubLineup(c, sq) {
  const all = [...sq.starters, ...sq.bench];
  const byId = new Map(all.map((p) => [p.id, p]));
  const saved = CUSTOM_XI[c.name];
  if (
    saved &&
    FIXED_FORMATIONS[saved.fmtKey] &&
    Array.isArray(saved.xiIds) &&
    saved.xiIds.length === 11 &&
    saved.xiIds.every((id) => byId.has(id))
  ) {
    const slots = FIXED_FORMATIONS[saved.fmtKey];
    const roles =
      Array.isArray(saved.roles) && saved.roles.length === 11
        ? saved.roles
        : slots.map((s) => ROLE_CATALOG[s.roleGroup][0].code);
    return {
      xi: saved.xiIds.map((id) => byId.get(id)),
      slots,
      roles,
      label: saved.fmtKey,
      isCustom: true,
    };
  }
  const base = layoutPitchPlayers(sq, ACTIVE_FORMATION);
  return { ...base, isCustom: false };
}

function commitCustomLineup(clubName, xi, fmtKey, roles) {
  CUSTOM_XI[clubName] = {
    xiIds: xi.map((p) => p.id),
    fmtKey,
    roles: [...roles],
  };
  saveCustomXI();
}

function computeXiStrength(xi, slots, roles) {
  let att = 0;
  let cre = 0;
  let ovr = 0;
  let warnCount = 0;
  let badCount = 0;
  let injCount = 0;

  xi.forEach((p, idx) => {
    const slot = slots[idx];
    const role = getRoleObj(slot, roles[idx]);
    const fit = getSlotFit(p.pos, slot);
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

    att += (p.bars.threat + p.xg * 8) * mult * role.mult.att;
    cre += (p.bars.creativity + p.xa * 10) * mult * role.mult.cre;
    ovr += (0.55 * p.bars.bps + 0.45 * p.bars.influence) * mult * role.mult.ovr;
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

function renderXiStrengthPanel(c, sq, curXi, curSlots, curRoles) {
  const base = layoutPitchPlayers(sq, "auto");
  const baseStr = computeXiStrength(base.xi, base.slots, base.roles);
  const curStr = computeXiStrength(curXi, curSlots, curRoles);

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
    const deltaWin = Math.max(-0.18, Math.min(0.18, (avgShiftPct / 100) * 0.35));
    const estWin = Math.max(0.04, Math.min(0.95, baseWin + deltaWin));
    const opp = isHome ? fixture.away.name : fixture.home.name;
    whatIfEl.classList.remove("hidden");
    whatIfEl.innerHTML = `<strong>What-If 推演（vs ${opp}）：</strong>当前阵型与职责配置使综合战力变化 <strong>${avgShiftPct >= 0 ? "+" : ""}${avgShiftPct.toFixed(1)}%</strong>，预计胜率约 <strong>${pct(baseWin)} → ${pct(estWin)}</strong>（${deltaWin >= 0 ? "+" : ""}${(deltaWin * 100).toFixed(1)}%）`;
  } else {
    whatIfEl.classList.add("hidden");
  }
}

function renderPlayersView(resetSelection = false) {
  const c = currentClub();
  const sq = DATA.squads ? DATA.squads[c.name] : null;
  if (!sq) return;

  const { xi, slots, roles, label, isCustom } = getActiveClubLineup(c, sq);
  const allPlayers = [...sq.starters, ...sq.bench];
  if (resetSelection || !allPlayers.some((p) => p.id === SELECTED_PLAYER_ID)) {
    const star = [...xi].sort((a, b) => b.xgi - a.xgi || b.ict - a.ict)[0];
    SELECTED_PLAYER_ID = star ? star.id : xi[0].id;
  }

  document.getElementById("plBreadcrumb").textContent =
    `FM 固定槽位战术板 / 英超 ${DATA.meta.season} / ${isCustom ? "已自定义阵型与职责" : "默认主力阵型"}`;
  document.getElementById("plCrest").innerHTML = `
    <div class="crest" title="${c.name}">
      <img src="${badgeUrl(c.code)}" alt="${c.name}" onerror="this.outerHTML='<div class=\\'crest-fallback\\' style=\\'background:${c.color}\\'>${c.code}</div>'" />
    </div>
  `;
  document.getElementById("plClubTitle").textContent = `${c.name} · 战术板`;
  document.getElementById("plClubSub").textContent =
    `阵型 ${label} · 伤停/存疑 ${sq.injuries.length} 人`;

  // Render 11 FIXED tactical slot nodes (HTML5 drag-and-drop swap between slots ONLY, no free pixel dragging!)
  const nodesEl = document.getElementById("pitchNodes");
  nodesEl.innerHTML = xi
    .map((p, idx) => {
      const slot = slots[idx];
      const role = getRoleObj(slot, roles[idx]);
      const sel = p.id === SELECTED_PLAYER_ID;
      const fit = getSlotFit(p.pos, slot);
      const fitCls = fit.level === "ok" ? "" : `fit-${fit.level}`;
      const fitTag = fit.label ? `<span class="pnode-fit-tag fit-tag-${fit.level}">${fit.label}</span>` : "";
      return `
        <button class="pnode ${sel ? "selected" : ""} ${fitCls}" draggable="true" data-pid="${p.id}" data-slot="${idx}" style="left:${slot.x}%;top:${slot.y}%">
          <span class="pnode-circle" style="background:${c.color}">
            ${slot.code}
            <span class="pnode-status st-${p.status_tier}" title="${p.status_label}"></span>
          </span>
          <span class="pnode-name">${p.name}</span>
          ${fitTag || `<span class="pnode-role">${role.name}</span>`}
        </button>
      `;
    })
    .join("");

  // Render Bench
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
            <button type="button" class="swap-mini-btn" data-sub-pid="${p.id}" title="替换当前选中的首发槽位">换上</button>
          </span>
        </div>
      `;
    })
    .join("");

  // Fixed-slot drag-and-drop swap (slot <-> slot, or bench -> slot)
  nodesEl.querySelectorAll(".pnode").forEach((nodeEl) => {
    const slotIdx = parseInt(nodeEl.dataset.slot, 10);
    const pid = parseInt(nodeEl.dataset.pid, 10);

    nodeEl.addEventListener("click", () => {
      SELECTED_PLAYER_ID = pid;
      renderPlayersView(false);
    });

    nodeEl.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", JSON.stringify({ from: "pitch", slotIdx, pid }));
    });

    nodeEl.addEventListener("dragover", (e) => {
      e.preventDefault();
      nodeEl.classList.add("drop-target");
    });

    nodeEl.addEventListener("dragleave", () => nodeEl.classList.remove("drop-target"));

    nodeEl.addEventListener("drop", (e) => {
      e.preventDefault();
      nodeEl.classList.remove("drop-target");
      let payload;
      try {
        payload = JSON.parse(e.dataTransfer.getData("text/plain"));
      } catch (_) {
        return;
      }
      const nextXi = [...xi];
      if (payload.from === "pitch" && payload.slotIdx !== slotIdx) {
        const tmp = nextXi[slotIdx];
        nextXi[slotIdx] = nextXi[payload.slotIdx];
        nextXi[payload.slotIdx] = tmp;
        commitCustomLineup(c.name, nextXi, label, roles);
        SELECTED_PLAYER_ID = payload.pid;
        renderPlayersView(false);
      } else if (payload.from === "bench") {
        const subPlayer = allPlayers.find((x) => x.id === payload.pid);
        if (subPlayer && !xiIds.has(subPlayer.id)) {
          nextXi[slotIdx] = subPlayer;
          commitCustomLineup(c.name, nextXi, label, roles);
          SELECTED_PLAYER_ID = subPlayer.id;
          renderPlayersView(false);
        }
      }
    });
  });

  // Bench dragstart, click, and 1-click "换上"
  document.querySelectorAll("#benchGrid .bench-btn").forEach((el) => {
    const pid = parseInt(el.dataset.pid, 10);
    el.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", JSON.stringify({ from: "bench", pid }));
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
      let targetSlot = selectedSlotIdx;
      if (targetSlot < 0) {
        targetSlot = slots.findIndex((s) => s.pos === subPlayer.pos);
        if (targetSlot < 0) targetSlot = xi.length - 1;
      }
      const nextXi = [...xi];
      nextXi[targetSlot] = subPlayer;
      commitCustomLineup(c.name, nextXi, label, roles);
      SELECTED_PLAYER_ID = subPlayer.id;
      renderPlayersView(false);
    });
  });

  renderXiStrengthPanel(c, sq, xi, slots, roles);
  const selectedPlayer = allPlayers.find((p) => p.id === SELECTED_PLAYER_ID) || xi[0];
  const activeSlotIdx = xi.findIndex((p) => p.id === selectedPlayer.id);
  renderPlayerProfileCard(
    sq,
    selectedPlayer,
    activeSlotIdx >= 0 ? { slotIdx: activeSlotIdx, slot: slots[activeSlotIdx], roleCode: roles[activeSlotIdx], xi, roles, fmtKey: label } : null
  );
}

function renderPlayerProfileCard(sq, p, slotCtx = null) {
  const posColors = { GK: "#d97706", DEF: "#2e5cff", MID: "#00a86b", FWD: "#e5484d" };
  const badge = document.getElementById("plPosBadge");
  badge.textContent = slotCtx ? slotCtx.slot.code : p.pos;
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

  // Render Fixed Slot Role & Duty Selector for starters
  const roleBox = document.getElementById("plRoleBox");
  if (slotCtx) {
    const opts = ROLE_CATALOG[slotCtx.slot.roleGroup] || ROLE_CATALOG.CM;
    const curRole = getRoleObj(slotCtx.slot, slotCtx.roleCode);
    const fit = getSlotFit(p.pos, slotCtx.slot);
    const fitText = fit.level === "ok" ? "本职适配" : fit.level === "warn" ? "客串位置" : "位置不适";
    const fitCls = fit.level === "ok" ? "c-home" : fit.level === "warn" ? "c-draw" : "v-red";
    roleBox.classList.remove("hidden");
    roleBox.innerHTML = `
      <div class="pl-role-top">
        <span class="pl-role-slot">当前槽位：${slotCtx.slot.code} · ${curRole.name} (${curRole.code})</span>
        <span class="pl-role-fit ${fitCls}">${fitText}</span>
      </div>
      <div class="pl-role-pills">
        ${opts
          .map(
            (r) =>
              `<button type="button" class="role-pill-btn ${r.code === curRole.code ? "active" : ""}" data-role="${r.code}">${r.name} (${r.code})</button>`
          )
          .join("")}
      </div>
      <div class="pl-role-desc">${curRole.desc}</div>
    `;
    roleBox.querySelectorAll(".role-pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextRoles = [...slotCtx.roles];
        nextRoles[slotCtx.slotIdx] = btn.dataset.role;
        commitCustomLineup(sq.name, slotCtx.xi, slotCtx.fmtKey, nextRoles);
        renderPlayersView(false);
      });
    });
  } else {
    roleBox.classList.add("hidden");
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
        <article class="rev-card" data-mkey="${m.key}">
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
              <span class="rev-open-hint">详情 →</span>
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

  listEl.querySelectorAll(".rev-card").forEach((card) => {
    card.addEventListener("click", () => {
      const m = rd.matches.find((x) => x.key === card.dataset.mkey);
      if (m) openReviewDrawer(m);
    });
  });
}

function openReviewDrawer(m) {
  document.getElementById("revDrawerBackdrop").classList.remove("hidden");
  document.getElementById("revDrawer").classList.remove("hidden");
  document.getElementById("revDrawerMeta").textContent = `${m.date} · 英超赛后详细复盘`;
  document.getElementById("revDrawerTitle").textContent = `${m.home.name} ${m.score} ${m.away.name}`;

  const htScore = m.stats && m.stats.ht_score ? m.stats.ht_score : null;
  const htText = htScore ? `半场 ${htScore}` : "完场";

  // 1. Vertical Minute-by-Minute Match Timeline
  const tl = m.timeline || [];
  let timelineHtml = `<div class="market-desc">暂无该场逐分钟时间轴数据。</div>`;
  if (tl.length) {
    const iconMap = {
      goal: "⚽",
      own_goal: "💥",
      pen_saved: "🧤",
      pen_missed: "❌",
      red: "🟥",
      yellow: "🟨",
    };
    const rows = [];
    let insertedHT = false;
    tl.forEach((ev) => {
      if (!insertedHT && ev.minute > 45 && htScore) {
        insertedHT = true;
        rows.push(`
          <div class="tl-row">
            <div class="tl-side-l"></div>
            <div class="tl-clock is-ht">HT ${htScore}</div>
            <div class="tl-side-r"></div>
          </div>
        `);
      }
      const ico = iconMap[ev.kind] || "•";
      const clkCls = ev.kind === "goal" || ev.kind === "own_goal" ? "is-goal" : ev.kind === "red" ? "is-red" : "";
      const kndCls = ev.kind === "goal" || ev.kind === "own_goal" ? "tl-kind-goal" : ev.kind === "red" ? "tl-kind-red" : "";
      const content = `<div class="tl-player">${ico} ${ev.player}</div><div class="tl-kind ${kndCls}">${ev.label}</div>`;
      rows.push(`
        <div class="tl-row">
          <div class="tl-side-l">${ev.side === "H" ? content : ""}</div>
          <div class="tl-clock ${clkCls}">${ev.clock}</div>
          <div class="tl-side-r">${ev.side === "A" ? content : ""}</div>
        </div>
      `);
    });
    timelineHtml = `<div class="dr-timeline">${rows.join("")}</div>`;
  }

  // 2. Position-Tailored MVP Top 3 Cards
  const mvps = m.mvp_top3 || [];
  let mvpHtml = `<div class="market-desc">暂无全场最佳数据。</div>`;
  if (mvps.length) {
    mvpHtml = `
      <div class="dr-mvp-list">
        ${mvps
          .map(
            (p, idx) => `
            <div class="dr-mvp-row">
              <div class="dr-mvp-top">
                <div class="dr-mvp-left">
                  <span class="dr-mvp-rank-pill">#${idx + 1}</span>
                  <span class="pos-mini">${p.pos}</span>
                  <span class="dr-mvp-name">${p.name}</span>
                  <span class="dr-mvp-team">· ${p.team}</span>
                </div>
                <span class="dr-mvp-score">BPS ${p.bps}${p.bonus > 0 ? ` (+${p.bonus} Bonus)` : ""}</span>
              </div>
              <div class="dr-mvp-chips">
                ${(p.highlights || []).map((h) => `<span class="mvp-chip">${h}</span>`).join("")}
              </div>
            </div>
          `
          )
          .join("")}
      </div>
    `;
  }

  // 3. Full Match Stats Bidirectional Bars
  let statsHtml = `<div class="market-desc">暂无全场技术统计。</div>`;
  if (m.stats && m.stats.home_shots !== null) {
    const s = m.stats;
    const statItems = [
      { label: "射门 (Shots)", h: s.home_shots, a: s.away_shots },
      { label: "射正 (On Target)", h: s.home_sot, a: s.away_sot },
      { label: "门将扑救 (Saves)", h: s.home_saves ?? 0, a: s.away_saves ?? 0 },
      { label: "角球 (Corners)", h: s.home_corners ?? 0, a: s.away_corners ?? 0 },
      { label: "犯规 (Fouls)", h: s.home_fouls ?? 0, a: s.away_fouls ?? 0 },
      { label: "黄牌 (Yellow)", h: s.home_yellow ?? 0, a: s.away_yellow ?? 0 },
      { label: "红牌 (Red)", h: s.home_red ?? 0, a: s.away_red ?? 0 },
    ].filter((x) => !(x.label.includes("红牌") && x.h === 0 && x.a === 0));

    statsHtml = `
      <div class="dr-stats-list">
        ${statItems
          .map((it) => {
            const maxV = Math.max(it.h, it.a, 1);
            const hw = Math.round((it.h / maxV) * 100);
            const aw = Math.round((it.a / maxV) * 100);
            return `
              <div class="dr-stat-row">
                <div class="dr-stat-nums">
                  <strong>${it.h}</strong>
                  <span class="lbl">${it.label}</span>
                  <strong>${it.a}</strong>
                </div>
                <div class="dr-bar-pair">
                  <div class="dr-bar-l"><div class="dr-bar-fill" style="width:${hw}%;background:${m.home.color}"></div></div>
                  <div class="dr-bar-r"><div class="dr-bar-fill" style="width:${aw}%;background:${m.away.color}"></div></div>
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    `;
  }

  document.getElementById("revDrawerBody").innerHTML = `
    <div class="dr-scoreboard">
      <div class="dr-team">${crestImgHtml(m.home, "")}<span>${m.home.name}</span></div>
      <div class="dr-score-center">
        <div class="dr-score-big">${m.score}</div>
        <div class="dr-ht">${htText}</div>
        <div style="margin-top:6px;display:flex;gap:6px;justify-content:center">
          <span class="edge-tag ${m.hit ? "edge-pos" : "edge-neg"}">${m.hit ? "预测命中" : "预测失手"}</span>
          <span class="pos-mini">LL ${m.log_loss.toFixed(3)}</span>
        </div>
      </div>
      <div class="dr-team">${crestImgHtml(m.away, "")}<span>${m.away.name}</span></div>
    </div>

    <div>
      <div class="dr-section-title">比赛进程时间轴</div>
      ${timelineHtml}
    </div>

    <div>
      <div class="dr-section-title">⭐ 全场最佳球员 Top 3（位置关键表现）</div>
      ${mvpHtml}
    </div>

    <div>
      <div class="dr-section-title">全场技术统计对比</div>
      ${statsHtml}
    </div>
  `;
}

function closeReviewDrawer() {
  document.getElementById("revDrawerBackdrop").classList.add("hidden");
  document.getElementById("revDrawer").classList.add("hidden");
}

const revCloseBtn = document.getElementById("revDrawerClose");
const revBackdrop = document.getElementById("revDrawerBackdrop");
if (revCloseBtn) revCloseBtn.addEventListener("click", closeReviewDrawer);
if (revBackdrop) revBackdrop.addEventListener("click", closeReviewDrawer);
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeReviewDrawer();
});

document.querySelectorAll("#reviewFilter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#reviewFilter .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    REVIEW_FILTER = btn.dataset.rf;
    renderReviewView();
  });
});

/* ---------------- V9 PAPER TRADING & STRATEGY ARENA ---------------- */
function getActivePaperData() {
  if (!DATA || !DATA.paper_trading) return null;
  return DATA.paper_trading[PAPER_MODE] || DATA.paper_trading.live || DATA.paper_trading.backtest;
}

function renderPaperChart() {
  const pt = getActivePaperData();
  const el = document.getElementById("paperEquityChart");
  if (!pt || !el) return;
  if (!PAPER_CHART) {
    PAPER_CHART = echarts.init(el);
    window.addEventListener("resize", () => PAPER_CHART && PAPER_CHART.resize());
  }
  const tc = getThemeColors();
  const strats = pt.strategies || [];
  const isLive = PAPER_MODE === "live";
  const refCurve = strats.length ? strats[0].curve || [] : [];

  // Synchronized x-axis: live mode uses #1..#N with short date; backtest uses YYYY-MM
  const xLabels = refCurve.map((p, idx) => {
    if (idx === 0) return "初始";
    if (isLive) return `#${idx} (${String(p.label || "").slice(5)})`;
    return String(p.label || "").slice(0, 7);
  });

  const series = strats.map((s) => {
    const c = s.curve || [];
    const vals = c.map((p) => p.equity);
    const isDim = PAPER_STRAT_FILTER !== "all" && PAPER_STRAT_FILTER !== s.key;
    return {
      name: s.short_name,
      type: "line",
      data: vals,
      smooth: isLive ? false : 0.15,
      showSymbol: isLive,
      symbolSize: isLive ? 6 : 4,
      lineStyle: {
        width: isDim ? 1.3 : 2.5,
        color: s.color,
        opacity: isDim ? 0.2 : 1,
        type: s.key.includes("benchmark") ? "dashed" : "solid",
      },
      itemStyle: { color: s.color, opacity: isDim ? 0.2 : 1 },
    };
  });

  if (series.length) {
    series[0].markLine = {
      silent: true,
      symbol: "none",
      lineStyle: { color: tc.muted, type: "dotted", width: 1.2 },
      label: {
        formatter: "初始 $10,000",
        color: tc.muted,
        fontSize: 11,
        position: "insideStartTop",
        backgroundColor: document.body.classList.contains("dark") ? "rgba(22,31,41,0.85)" : "rgba(255,255,255,0.88)",
        padding: [2, 5],
        borderRadius: 4,
      },
      data: [{ yAxis: pt.initial_bankroll }],
    };
  }

  PAPER_CHART.setOption(
    {
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: document.body.classList.contains("dark") ? "#161f29" : "#ffffff",
        borderColor: tc.grid,
        textStyle: { color: tc.text, fontSize: 12 },
        formatter: (params) => {
          if (!params || !params.length) return "";
          const idx = params[0].dataIndex;
          const refPt = refCurve[idx] || {};
          const head =
            idx === 0
              ? "初始虚拟资金"
              : isLive && refPt.match
                ? `${refPt.label} · <b>${refPt.match}</b>`
                : `时间：<b>${refPt.label || xLabels[idx]}</b>`;
          const rows = params
            .map((p) => {
              const st = strats[p.seriesIndex];
              const ptObj = st && st.curve ? st.curve[idx] : null;
              const eqStr = `$${Number(p.value).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
              let deltaHtml = "";
              if (isLive && idx > 0 && ptObj) {
                if (ptObj.delta > 0) {
                  deltaHtml = ` <span style="color:#10b981;font-weight:700">+$${Math.round(ptObj.delta)}</span> <span style="color:${tc.muted}">(${ptObj.note || ""})</span>`;
                } else if (ptObj.delta < 0) {
                  deltaHtml = ` <span style="color:#e5484d;font-weight:700">-$${Math.round(Math.abs(ptObj.delta))}</span> <span style="color:${tc.muted}">(${ptObj.note || ""})</span>`;
                } else {
                  deltaHtml = ` <span style="color:${tc.muted}">未出手</span>`;
                }
              }
              return `<div style="display:flex;align-items:center;gap:6px;margin-top:4px">${p.marker}<span>${p.seriesName}</span><b style="margin-left:auto">${eqStr}</b>${deltaHtml}</div>`;
            })
            .join("");
          return `<div style="min-width:210px"><div style="margin-bottom:5px;padding-bottom:4px;border-bottom:1px solid ${tc.grid}">${head}</div>${rows}</div>`;
        },
      },
      legend: {
        bottom: 2,
        textStyle: { color: tc.muted, fontSize: 12 },
        icon: "circle",
        itemWidth: 9,
        itemHeight: 9,
        itemGap: 14,
      },
      grid: { left: 66, right: 18, top: 20, bottom: 56 },
      xAxis: {
        type: "category",
        data: xLabels,
        axisLine: { lineStyle: { color: tc.grid } },
        axisLabel: {
          color: tc.muted,
          fontSize: 11,
          margin: 10,
          interval: isLive ? Math.max(0, Math.floor(xLabels.length / 5)) : Math.max(0, Math.floor(xLabels.length / 6)),
        },
      },
      yAxis: {
        type: "value",
        scale: true,
        splitLine: { lineStyle: { color: tc.grid } },
        axisLabel: {
          color: tc.muted,
          fontSize: 11,
          formatter: (v) => `$${Math.round(v).toLocaleString()}`,
        },
      },
      series,
    },
    true
  );
}

function renderPaperView() {
  const pt = getActivePaperData();
  if (!pt) return;

  const isBT = PAPER_MODE !== "live";
  const titleMap = {
    backtest: `1X2 单一 Pinnacle 回测 · ${pt.n_matches.toLocaleString()} 场`,
    backtest_max: `1X2 全市场比价回测 · ${pt.n_matches.toLocaleString()} 场`,
    backtest_ou25: `大小球 O/U 2.5 回测 · ${pt.n_matches.toLocaleString()} 场`,
    backtest_ah: `亚洲让球盘 AH 回测 · ${pt.n_matches.toLocaleString()} 场`,
    live: `英超实盘模拟追踪 · 已结算 ${pt.n_matches} 场`,
  };
  document.getElementById("paperTitle").textContent = titleMap[PAPER_MODE] || titleMap.backtest;
  document.getElementById("paperSub").textContent = `${pt.period || ""} · ${pt.odds_source || ""}`;
  document.getElementById("paperTakeaway").textContent = pt.takeaway || "";
  document.getElementById("paperChartTitle").textContent = `${(pt.strategies || []).length} 策略净值曲线（初始 $10,000）`;
  document.getElementById("paperOddsSource").textContent = isBT
    ? "时间顺序严格样本外 · 零未来泄漏"
    : `悬停曲线节点可查看每场盈亏原因 · 待结算 ${pt.pending_positions ? pt.pending_positions.length : 0} 笔`;

  renderPaperChart();

  // Right-hand Leaderboard sorted by final equity (clean 3-metric layout)
  const ranked = [...pt.strategies].sort((a, b) => b.final_equity - a.final_equity);
  document.getElementById("paperLeaderboard").innerHTML = ranked
    .map((s, idx) => {
      const retCls = s.bankroll_return >= 0 ? "pos" : "neg";
      const roiCls = s.roi >= 0 ? "pos" : "neg";
      const clvPill =
        s.avg_clv !== null && s.avg_clv !== undefined
          ? `<span class="paper-clv-tag">CLV ${s.avg_clv >= 0 ? "+" : ""}${s.avg_clv.toFixed(1)}%</span>`
          : "";
      return `
        <div class="paper-lb-card ${PAPER_STRAT_FILTER === s.key ? "is-focus" : ""}">
          <div class="paper-lb-top">
            <div class="paper-lb-name">
              <span class="paper-rank">#${idx + 1}</span>
              <span class="paper-dot" style="background:${s.color}"></span>
              <span>${s.name}</span>
            </div>
            <div class="paper-lb-eq ${retCls}">
              $${s.final_equity.toLocaleString("en-US", { maximumFractionDigits: 0 })}
              <small>(${s.bankroll_return >= 0 ? "+" : ""}${s.bankroll_return.toFixed(1)}%)</small>
            </div>
          </div>
          <div class="paper-lb-metrics-clean">
            <span>ROI <b class="${roiCls}">${s.roi >= 0 ? "+" : ""}${s.roi.toFixed(2)}%</b></span>
            <span>胜率 <b>${s.win_rate.toFixed(1)}%</b> (${s.wins}/${s.bets})</span>
            <span>回撤 <b>-${s.max_drawdown.toFixed(1)}%</b></span>
            ${clvPill}
          </div>
        </div>
      `;
    })
    .join("");

  // Bottom section: Backtest => 4 strategy cards; Live => pending + settled trades log
  const bottomEl = document.getElementById("paperBottomContent");
  const filterBar = document.getElementById("paperStratFilter");
  if (isBT) {
    document.getElementById("paperBottomTitle").textContent = "策略规则与 7 赛季量化指标拆解";
    filterBar.classList.add("hidden");
    bottomEl.innerHTML = `<div class="paper-rules-grid">${pt.strategies
      .map(
        (s) => `
          <div class="paper-rule-card">
            <div class="paper-rule-head">
              <span class="paper-dot" style="background:${s.color}"></span>
              <b>${s.name}</b>
              <span class="paper-rule-tag">${s.bets} 笔交易</span>
            </div>
            <p class="paper-rule-desc">${s.description}</p>
            <div class="paper-rule-stats">
              <span>总流水 $${Math.round(s.total_staked).toLocaleString()}</span>
              <span>均期望 EV ${s.avg_edge >= 0 ? "+" : ""}${s.avg_edge.toFixed(1)}%</span>
              <span>夏普 ${s.sharpe.toFixed(2)}</span>
            </div>
          </div>
        `
      )
      .join("")}</div>`;
  } else {
    document.getElementById("paperBottomTitle").textContent = "实盘虚拟交易流水（自动同步每周赛果）";
    filterBar.classList.remove("hidden");
    let allTrades = [];
    pt.strategies.forEach((s) => {
      if (PAPER_STRAT_FILTER === "all" || PAPER_STRAT_FILTER === s.key) {
        allTrades = allTrades.concat(s.trades || []);
      }
    });
    allTrades.sort((a, b) => (b.date > a.date ? 1 : b.date < a.date ? -1 : 0));

    const pending = (pt.pending_positions || []).filter(
      (p) => PAPER_STRAT_FILTER === "all" || PAPER_STRAT_FILTER === p.strategy
    );

    const pendingHtml = pending.length
      ? `<div class="paper-pending-box">
          <div class="paper-sub-label">待结算虚拟持仓（${pending.length} 笔）</div>
          ${pending
            .map(
              (p) => `
              <div class="paper-trade-row">
                <span class="paper-strat-pill" style="border-color:${p.color};color:${p.color}">${p.strategy_name}</span>
                <span class="paper-trade-match">${p.date} · <b>${p.match}</b></span>
                <span class="paper-trade-pick">${p.side_cn} @ ${p.odds.toFixed(2)} · 下注 $${p.stake.toFixed(0)}</span>
                <span class="paper-trade-pnl pending">待开赛</span>
              </div>
            `
            )
            .join("")}
        </div>`
      : "";

    const settledHtml = allTrades.length
      ? `<div class="paper-trades-list">${allTrades
          .slice(0, 60)
          .map((t) => {
            const pnlCls = t.pnl >= 0 ? "pos" : "neg";
            const pnlStr = `${t.pnl >= 0 ? "+" : "-"}$${Math.abs(t.pnl).toFixed(0)}`;
            return `
              <div class="paper-trade-row">
                <span class="paper-strat-pill" style="border-color:${t.color};color:${t.color}">${t.strategy_name}</span>
                <span class="paper-trade-match">${t.date} · <b>${t.match}</b> (${t.score})</span>
                <span class="paper-trade-pick">${t.side_cn} @ ${t.odds.toFixed(2)} · $${t.stake.toFixed(0)}</span>
                <span class="paper-trade-pnl ${pnlCls}">${pnlStr}</span>
              </div>
            `;
          })
          .join("")}</div>`
      : `<div class="empty-note">当前筛选条件下暂无已结算交易。</div>`;

    bottomEl.innerHTML = pendingHtml + settledHtml;
  }
}

document.querySelectorAll("#paperModeSwitch .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#paperModeSwitch .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    PAPER_MODE = btn.dataset.pm;
    PAPER_STRAT_FILTER = "all";
    document.querySelectorAll("#paperStratFilter .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.sf === "all");
    });
    renderTicker();
    renderPaperView();
  });
});

document.querySelectorAll("#paperStratFilter .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#paperStratFilter .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    PAPER_STRAT_FILTER = btn.dataset.sf;
    renderTicker();
    renderPaperView();
  });
});

/* ---------------- V10 OPTA-STYLE SEASON SUPERCOMPUTER ---------------- */
function getSelectedSeasonClub() {
  const sc = DATA && DATA.supercomputer;
  if (!sc || !sc.table || !sc.table.length) return null;
  return sc.table.find((r) => r.name === ACTIVE_SEASON_CLUB) || sc.table[0];
}

function renderSeasonPosChart() {
  const club = getSelectedSeasonClub();
  const el = document.getElementById("scPosChart");
  if (!club || !el) return;
  if (!SC_POS_CHART) {
    SC_POS_CHART = echarts.init(el);
    window.addEventListener("resize", () => SC_POS_CHART && SC_POS_CHART.resize());
  }
  const tc = getThemeColors();
  const labels = Array.from({ length: 20 }, (_, i) => `${i + 1}`);
  const data = (club.pos_probs || []).map((val, idx) => {
    let color = "#94a3b8";
    if (idx === 0) color = "#f59e0b";
    else if (idx <= 3) color = "#2e5cff";
    else if (idx <= 6) color = "#10b981";
    else if (idx >= 17) color = "#e5484d";
    return { value: val, itemStyle: { color, borderRadius: [3, 3, 0, 0] } };
  });

  SC_POS_CHART.setOption(
    {
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: document.body.classList.contains("dark") ? "#161f29" : "#ffffff",
        borderColor: tc.grid,
        textStyle: { color: tc.text, fontSize: 12 },
        formatter: (params) => {
          const p = params[0];
          return `<b>${club.name}</b> 最终第 <b>${p.name}</b> 名概率：<b>${Number(p.value).toFixed(1)}%</b>`;
        },
      },
      grid: { left: 36, right: 10, top: 14, bottom: 26 },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: tc.grid } },
        axisLabel: { color: tc.muted, fontSize: 10.5 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: tc.grid } },
        axisLabel: { color: tc.muted, fontSize: 10.5, formatter: (v) => `${v}%` },
      },
      series: [{ type: "bar", data, barMaxWidth: 14 }],
    },
    true
  );
}

function renderSeasonView() {
  const sc = DATA && DATA.supercomputer;
  if (!sc || !sc.table || !sc.table.length) return;
  if (!ACTIVE_SEASON_CLUB) ACTIVE_SEASON_CLUB = sc.table[0].name;

  document.getElementById("seasonTitle").textContent = `${sc.season} 英超超级计算机`;
  document.getElementById("seasonSub").textContent =
    `${sc.n_sims.toLocaleString()} 次蒙特卡洛模拟 · 已赛 ${sc.matches_played} 场（第 ${sc.matchweek_played} 轮）/ 剩余 ${sc.matches_remaining} 场`;
  document.getElementById("seasonSummary").textContent = sc.summary || "";

  let rows = sc.table;
  if (SEASON_FILTER === "top") rows = sc.table.slice(0, 8);
  else if (SEASON_FILTER === "bottom") rows = sc.table.slice(-8);

  const fmtPct = (v) => (v >= 0.1 ? `${v.toFixed(1)}%` : v > 0 ? "<0.1%" : "—");

  document.getElementById("scTableBody").innerHTML = rows
    .map((r) => {
      const zoneCls =
        r.sim_rank === 1
          ? "zone-title"
          : r.sim_rank <= 4
            ? "zone-ucl"
            : r.sim_rank <= 7
              ? "zone-eur"
              : r.sim_rank >= 18
                ? "zone-rel"
                : "";
      const activeCls = r.name === ACTIVE_SEASON_CLUB ? "is-selected" : "";
      const titleBar = Math.min(100, r.p_title);
      const uclBar = Math.min(100, r.p_top4);
      const relBar = Math.min(100, r.p_relegation);
      return `
        <div class="sc-row ${zoneCls} ${activeCls}" data-scclub="${r.name}">
          <span class="sc-rank">${r.sim_rank}</span>
          <span class="sc-club">
            ${crestImgHtml(r, "sc-crest")}
            <span class="sc-club-text">
              <b>${r.name}</b>
              <small>现第${r.current_rank} · ${r.w}胜${r.d}平${r.l}负 · 净胜${r.gd >= 0 ? "+" : ""}${r.gd}</small>
            </span>
          </span>
          <span class="num sc-pts">${r.pts}</span>
          <span class="num sc-xpts">${r.xpts.toFixed(1)}</span>
          <span class="num sc-prob-cell">
            <span class="sc-prob-val ${r.p_title >= 10 ? "gold" : ""}">${fmtPct(r.p_title)}</span>
            <i class="sc-bar"><em style="width:${titleBar}%;background:#f59e0b"></em></i>
          </span>
          <span class="num sc-prob-cell">
            <span class="sc-prob-val ${r.p_top4 >= 50 ? "blue" : ""}">${fmtPct(r.p_top4)}</span>
            <i class="sc-bar"><em style="width:${uclBar}%;background:#2e5cff"></em></i>
          </span>
          <span class="num sc-prob-cell">
            <span class="sc-prob-val ${r.p_relegation >= 25 ? "red" : ""}">${fmtPct(r.p_relegation)}</span>
            <i class="sc-bar"><em style="width:${relBar}%;background:#e5484d"></em></i>
          </span>
        </div>
      `;
    })
    .join("");

  document.querySelectorAll("#scTableBody .sc-row").forEach((el) => {
    el.addEventListener("click", () => {
      ACTIVE_SEASON_CLUB = el.dataset.scclub;
      renderTicker();
      renderSeasonView();
    });
  });

  // Right-hand Spotlight Card
  const club = getSelectedSeasonClub();
  if (!club) return;
  const diffLabel =
    club.run_in_rank <= 5 ? "偏难" : club.run_in_rank >= 16 ? "偏轻松" : "中等";

  document.getElementById("scSpotHead").innerHTML = `
    <div class="sc-spot-club">
      ${crestImgHtml(club, "sc-spot-crest")}
      <div>
        <div class="market-name">${club.name}</div>
        <div class="market-desc">当前第 ${club.current_rank}（${club.pts} 分）→ 模拟预测第 <b>${club.sim_rank}</b></div>
      </div>
    </div>
  `;

  document.getElementById("scSpotXpts").innerHTML = `
    <div class="sc-xpts-main">
      <div class="sc-xpts-num">${club.xpts.toFixed(1)}</div>
      <div class="sc-xpts-sub">预期最终积分（80% 区间：${club.xpts_p10} – ${club.xpts_p90} 分）</div>
    </div>
    <div class="sc-runin-chip">
      剩余 ${club.remaining} 场 · 赛程难度 <b>#${club.run_in_rank}/20</b>（${diffLabel}）
    </div>
  `;

  document.getElementById("scSpotProbs").innerHTML = `
    <div class="sc-chip"><small>夺冠概率</small><b class="gold">${fmtPct(club.p_title)}</b></div>
    <div class="sc-chip"><small>欧冠 Top 4</small><b class="blue">${fmtPct(club.p_top4)}</b></div>
    <div class="sc-chip"><small>欧战 Top 7</small><b class="green">${fmtPct(club.p_top7)}</b></div>
    <div class="sc-chip"><small>降级风险</small><b class="red">${fmtPct(club.p_relegation)}</b></div>
  `;

  renderSeasonPosChart();
}

document.querySelectorAll("#seasonFilterSwitch .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#seasonFilterSwitch .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    SEASON_FILTER = btn.dataset.sf;
    renderSeasonView();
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
