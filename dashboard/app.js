/* EPL Quant V6 Dashboard Application */

let STATE = null;
let CURRENT_FILTER = "all";
let SELECTED_ELO_TEAMS = new Set(["Arsenal", "Liverpool", "Man City", "Chelsea", "Hull"]);
const CHARTS = {};

const COLORS = {
  home: "#10b981",
  draw: "#f59e0b",
  away: "#38bdf8",
  alert: "#fb7185",
  text: "#f3f5f8",
  muted: "#8b98a8",
  grid: "rgba(255,255,255,0.08)",
};

function pct(v) {
  return `${(v * 100).toFixed(1)}%`;
}

function getChart(id) {
  const el = document.getElementById(id);
  if (!el) return null;
  if (!CHARTS[id]) {
    CHARTS[id] = echarts.init(el);
  }
  return CHARTS[id];
}

function resizeVisibleCharts() {
  Object.values(CHARTS).forEach((c) => {
    try {
      c.resize();
    } catch (_) {}
  });
}

window.addEventListener("resize", resizeVisibleCharts);

/* ---------------- TAB NAVIGATION ---------------- */
document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.dataset.tab;
    document.getElementById(`tab-${tab}`).classList.add("active");

    // Lazy-render charts on tab switch so ECharts gets exact container dimensions
    if (tab === "power") {
      renderQuadrantChart();
      renderEloChart();
    } else if (tab === "benchmark") {
      renderBenchmarkCharts();
    }
    setTimeout(resizeVisibleCharts, 30);
  });
});

/* ---------------- TAB 1: MATCHWEEK ---------------- */
function renderMatchweek() {
  const matches = STATE.matchweek;
  const highCount = matches.filter((m) => m.confidence >= 0.65).length;
  const divCount = matches.filter((m) => m.abs_div >= 0.06).length;
  const avgGoals = matches.length
    ? (matches.reduce((s, m) => s + m.exp_home + m.exp_away, 0) / matches.length).toFixed(2)
    : "0.00";

  document.getElementById("mwKpiStrip").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">本轮覆盖场次</div>
      <div class="kpi-value">${matches.length}</div>
      <div class="kpi-sub">2026/27 赛季 · V5 Real-xG 模型</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">高信心精选 (&ge;65%)</div>
      <div class="kpi-value c-home">${highCount}</div>
      <div class="kpi-sub">市场与基本面高把握场次</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">分歧预警 (&ge;6%)</div>
      <div class="kpi-value" style="color:${COLORS.alert}">${divCount}</div>
      <div class="kpi-sub">纯足球与市场明显分歧</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">场均预期总进球</div>
      <div class="kpi-value">${avgGoals}</div>
      <div class="kpi-sub">基于 Dixon-Coles 攻防矩阵</div>
    </div>
  `;

  renderMatchCards();
}

function renderMatchCards() {
  const grid = document.getElementById("matchGrid");
  const filtered = STATE.matchweek.filter((m) => {
    if (CURRENT_FILTER === "high") return m.confidence >= 0.65;
    if (CURRENT_FILTER === "div") return m.abs_div >= 0.06;
    return true;
  });

  grid.innerHTML = filtered
    .map((m) => {
      const divBadge =
        m.abs_div >= 0.06
          ? `<span class="badge badge-alert">分歧 ${m.max_fund_vs_mkt}</span>`
          : `<span class="badge badge-neutral">${m.max_fund_vs_mkt}</span>`;
      const pickLabel = m.top_pick === "H" ? "主胜" : m.top_pick === "D" ? "平局" : "客胜";
      return `
        <article class="match-card" data-key="${m.match_key}">
          <div class="match-top">
            <span>${m.date}</span>
            <div class="badges">
              <span class="badge badge-pick">${pickLabel} ${pct(m.confidence)}</span>
              ${divBadge}
            </div>
          </div>
          <div class="match-teams">
            <div class="team-names">${m.home_team}<span class="vs">vs</span>${m.away_team}</div>
            <div class="exp-goals">xG ${m.exp_home.toFixed(2)} - ${m.exp_away.toFixed(2)}</div>
          </div>
          <div class="prob-bar">
            <div class="prob-seg-h" style="width:${(m.hybrid.H * 100).toFixed(1)}%"></div>
            <div class="prob-seg-d" style="width:${(m.hybrid.D * 100).toFixed(1)}%"></div>
            <div class="prob-seg-a" style="width:${(m.hybrid.A * 100).toFixed(1)}%"></div>
          </div>
          <div class="prob-legend">
            <span class="c-home">主 ${pct(m.hybrid.H)}</span>
            <span class="c-draw">平 ${pct(m.hybrid.D)}</span>
            <span class="c-away">客 ${pct(m.hybrid.A)}</span>
          </div>
          <div class="match-foot">
            <span>纯足球: ${pct(m.fundamental.H)} / ${pct(m.fundamental.D)} / ${pct(m.fundamental.A)}</span>
            <span>O2.5 ${pct(m.p_over25)} · BTTS ${pct(m.p_btts)}</span>
          </div>
        </article>
      `;
    })
    .join("");

  grid.querySelectorAll(".match-card").forEach((card) => {
    card.addEventListener("click", () => {
      const m = STATE.matchweek.find((x) => x.match_key === card.dataset.key);
      if (m) openDrawer(m);
    });
  });
}

document.querySelectorAll("#mwFilters .filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#mwFilters .filter-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    CURRENT_FILTER = btn.dataset.filter;
    renderMatchCards();
  });
});

/* ---------------- MATCH DETAIL DRAWER ---------------- */
function openDrawer(m) {
  document.getElementById("drawerBackdrop").classList.remove("hidden");
  document.getElementById("matchDrawer").classList.remove("hidden");
  document.getElementById("drawerDate").textContent = `${m.date} · Premier League`;
  document.getElementById("drawerTitle").textContent = `${m.home_team} vs ${m.away_team}`;

  document.getElementById("drawerStats").innerHTML = `
    <div class="mini-stat"><div class="k">预期进球 (DC)</div><div class="v">${m.exp_home.toFixed(2)} - ${m.exp_away.toFixed(2)}</div></div>
    <div class="mini-stat"><div class="k">大 2.5 球概率</div><div class="v">${pct(m.p_over25)}</div></div>
    <div class="mini-stat"><div class="k">双方进球 (BTTS)</div><div class="v">${pct(m.p_btts)}</div></div>
  `;

  // Compare bar chart
  const cComp = getChart("chartDrawerCompare");
  cComp.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis", valueFormatter: (v) => `${v.toFixed(1)}%` },
    legend: { top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    grid: { left: 38, right: 16, top: 34, bottom: 26 },
    xAxis: {
      type: "category",
      data: ["主胜 (H)", "平局 (D)", "客胜 (A)"],
      axisLabel: { color: COLORS.muted },
      axisLine: { lineStyle: { color: COLORS.grid } },
    },
    yAxis: {
      type: "value",
      max: 100,
      axisLabel: { color: COLORS.muted, formatter: "{value}%" },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    series: [
      { name: "市场去水", type: "bar", data: [m.mkt.H * 100, m.mkt.D * 100, m.mkt.A * 100], itemStyle: { color: "#64748b", borderRadius: [4, 4, 0, 0] } },
      { name: "V5 融合", type: "bar", data: [m.hybrid.H * 100, m.hybrid.D * 100, m.hybrid.A * 100], itemStyle: { color: COLORS.home, borderRadius: [4, 4, 0, 0] } },
      { name: "V5 纯足球", type: "bar", data: [m.fundamental.H * 100, m.fundamental.D * 100, m.fundamental.A * 100], itemStyle: { color: COLORS.away, borderRadius: [4, 4, 0, 0] } },
    ],
  });

  // 5x5 Scoreline Heatmap
  const heatData = [];
  let maxP = 0.01;
  for (let h = 0; h < 5; h++) {
    for (let a = 0; a < 5; a++) {
      const val = +(m.score_matrix[h][a] * 100).toFixed(1);
      if (val > maxP) maxP = val;
      heatData.push([a, h, val]);
    }
  }
  const cHeat = getChart("chartScoreHeatmap");
  cHeat.setOption({
    backgroundColor: "transparent",
    tooltip: {
      position: "top",
      formatter: (p) => `${m.home_team} ${p.value[1]} - ${p.value[0]} ${m.away_team}: <b>${p.value[2]}%</b>`,
    },
    grid: { left: 54, right: 18, top: 18, bottom: 44 },
    xAxis: {
      type: "category",
      name: `${m.away_team} 进球`,
      nameLocation: "middle",
      nameGap: 26,
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      data: ["0", "1", "2", "3", "4"],
      axisLabel: { color: COLORS.muted },
      axisLine: { lineStyle: { color: COLORS.grid } },
    },
    yAxis: {
      type: "category",
      name: `${m.home_team}`,
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      data: ["0", "1", "2", "3", "4"],
      axisLabel: { color: COLORS.muted },
      axisLine: { lineStyle: { color: COLORS.grid } },
    },
    visualMap: {
      min: 0,
      max: maxP,
      show: false,
      inRange: { color: ["#121821", "#0f3d33", "#10b981", "#34d399"] },
    },
    series: [
      {
        type: "heatmap",
        data: heatData,
        label: { show: true, formatter: (p) => `${p.value[2]}%`, color: "#f8fafc", fontSize: 11 },
        itemStyle: { borderColor: "#0b0f14", borderWidth: 2, borderRadius: 4 },
      },
    ],
  });

  setTimeout(resizeVisibleCharts, 40);
}

function closeDrawer() {
  document.getElementById("drawerBackdrop").classList.add("hidden");
  document.getElementById("matchDrawer").classList.add("hidden");
}
document.getElementById("drawerClose").addEventListener("click", closeDrawer);
document.getElementById("drawerBackdrop").addEventListener("click", closeDrawer);

/* ---------------- LIVE CALCULATOR ---------------- */
function initCalculator() {
  const teams = STATE.power.teams.map((t) => t.team).sort();
  const selH = document.getElementById("calcHome");
  const selA = document.getElementById("calcAway");
  const opts = teams.map((t) => `<option value="${t}">${t}</option>`).join("");
  selH.innerHTML = opts;
  selA.innerHTML = opts;
  selH.value = teams.includes("Arsenal") ? "Arsenal" : teams[0];
  selA.value = teams.includes("Liverpool") ? "Liverpool" : teams[1];

  document.getElementById("calcForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("calcBtn");
    btn.disabled = true;
    btn.textContent = "计算中...";
    try {
      const resp = await fetch("/api/predict", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          home_team: selH.value,
          away_team: selA.value,
          odds_h: parseFloat(document.getElementById("calcOddsH").value),
          odds_d: parseFloat(document.getElementById("calcOddsD").value),
          odds_a: parseFloat(document.getElementById("calcOddsA").value),
        }),
      });
      const data = await resp.json();
      if (data.error) throw new Error(data.error);

      const box = document.getElementById("calcResult");
      box.classList.remove("hidden");
      box.innerHTML = `
        <div>
          <div class="kpi-label">V5 融合概率 (H / D / A)</div>
          <div style="margin-top:6px;font-family:'JetBrains Mono',monospace;font-size:15px">
            <span class="c-home">${pct(data.hybrid.H)}</span> /
            <span class="c-draw">${pct(data.hybrid.D)}</span> /
            <span class="c-away">${pct(data.hybrid.A)}</span>
          </div>
          <div class="kpi-sub">公平赔率: ${data.fair_odds.H} / ${data.fair_odds.D} / ${data.fair_odds.A}</div>
        </div>
        <div>
          <div class="kpi-label">V5 纯足球 (0 赔率)</div>
          <div style="margin-top:6px;font-family:'JetBrains Mono',monospace;font-size:15px">
            ${pct(data.fundamental.H)} / ${pct(data.fundamental.D)} / ${pct(data.fundamental.A)}
          </div>
          <div class="kpi-sub">市场抽水 Vig: ${(data.vig * 100).toFixed(2)}%</div>
        </div>
        <div>
          <div class="kpi-label">Dixon-Coles 预期进球</div>
          <div style="margin-top:6px;font-family:'JetBrains Mono',monospace;font-size:15px">${data.exp_home.toFixed(2)} - ${data.exp_away.toFixed(2)}</div>
          <div class="kpi-sub">O2.5 ${pct(data.p_over25)} · BTTS ${pct(data.p_btts)}</div>
        </div>
        <div>
          <div class="kpi-label">模型推荐倾向</div>
          <div style="margin-top:6px;font-size:16px;font-weight:700" class="c-home">${data.top_pick} (${pct(data.confidence)})</div>
          <div class="kpi-sub">${data.home_team} vs ${data.away_team}</div>
        </div>
      `;
    } catch (err) {
      alert("预测失败: " + err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "立即测算";
    }
  });
}

/* ---------------- TAB 2: TEAM POWER & ELO ---------------- */
function renderPowerSection() {
  const tbody = document.querySelector("#teamPowerTable tbody");
  tbody.innerHTML = STATE.power.teams
    .map(
      (t, idx) => `
      <tr>
        <td>${idx + 1}</td>
        <td><strong>${t.team}</strong></td>
        <td class="num">${t.elo.toFixed(1)}</td>
        <td class="num ${t.attack >= 0 ? "c-home" : ""}">${t.attack >= 0 ? "+" : ""}${t.attack.toFixed(3)}</td>
        <td class="num ${t.defense >= 0 ? "c-away" : ""}">${t.defense >= 0 ? "+" : ""}${t.defense.toFixed(3)}</td>
        <td class="num">${t.ppg5.toFixed(2)}</td>
        <td class="num">${t.gd5 >= 0 ? "+" : ""}${t.gd5}</td>
      </tr>
    `
    )
    .join("");

  const chipBar = document.getElementById("eloTeamChips");
  chipBar.innerHTML = STATE.power.teams
    .map(
      (t) =>
        `<button class="chip ${SELECTED_ELO_TEAMS.has(t.team) ? "active" : ""}" data-team="${t.team}">${t.team}</button>`
    )
    .join("");
  chipBar.querySelectorAll(".chip").forEach((c) => {
    c.addEventListener("click", () => {
      const team = c.dataset.team;
      if (SELECTED_ELO_TEAMS.has(team)) {
        if (SELECTED_ELO_TEAMS.size > 1) SELECTED_ELO_TEAMS.delete(team);
      } else {
        SELECTED_ELO_TEAMS.add(team);
      }
      c.classList.toggle("active", SELECTED_ELO_TEAMS.has(team));
      renderEloChart();
    });
  });
}

function renderQuadrantChart() {
  const chart = getChart("chartQuadrant");
  const teams = STATE.power.teams;
  const data = teams.map((t) => ({
    name: t.team,
    value: [t.attack, t.defense, t.elo, t.ppg5],
    itemStyle: {
      color: t.attack >= 0 && t.defense >= 0 ? COLORS.home : t.attack < 0 && t.defense < 0 ? COLORS.alert : COLORS.away,
    },
  }));

  chart.setOption({
    backgroundColor: "transparent",
    tooltip: {
      formatter: (p) =>
        `<b>${p.data.name}</b><br/>Elo: ${p.data.value[2]}<br/>进攻: ${p.data.value[0]}<br/>防守: ${p.data.value[1]}<br/>近5场场均分: ${p.data.value[3]}`,
    },
    grid: { left: 52, right: 28, top: 28, bottom: 44 },
    xAxis: {
      type: "value",
      name: "Dixon-Coles 进攻强度 →",
      nameLocation: "middle",
      nameGap: 26,
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      axisLabel: { color: COLORS.muted },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    yAxis: {
      type: "value",
      name: "防守强度 →",
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      axisLabel: { color: COLORS.muted },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    series: [
      {
        type: "scatter",
        symbolSize: (val) => Math.max(12, Math.min(30, (val[2] - 1350) / 14)),
        data,
        label: { show: true, formatter: (p) => p.data.name, position: "top", color: COLORS.text, fontSize: 11 },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { type: "dashed", color: "rgba(255,255,255,0.22)" },
          data: [{ xAxis: 0 }, { yAxis: 0 }],
        },
      },
    ],
  });
}

function renderEloChart() {
  const chart = getChart("chartElo");
  const traj = STATE.power.elo_trajectories;
  const palette = ["#10b981", "#38bdf8", "#f59e0b", "#fb7185", "#a78bfa", "#2dd4bf", "#f97316", "#e879f9"];

  const selected = Array.from(SELECTED_ELO_TEAMS).filter((t) => traj[t]);
  const maxLen = Math.max(...selected.map((t) => traj[t].length), 1);
  const xLabels = Array.from({ length: maxLen }, (_, i) => `GW${i + 1}`);

  const series = selected.map((team, idx) => ({
    name: team,
    type: "line",
    smooth: true,
    showSymbol: false,
    lineStyle: { width: 2.2, color: palette[idx % palette.length] },
    itemStyle: { color: palette[idx % palette.length] },
    data: traj[team].map((pt) => pt.elo),
  }));

  chart.setOption(
    {
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: { top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
      grid: { left: 48, right: 18, top: 36, bottom: 28 },
      xAxis: { type: "category", data: xLabels, axisLabel: { color: COLORS.muted }, axisLine: { lineStyle: { color: COLORS.grid } } },
      yAxis: { type: "value", scale: true, axisLabel: { color: COLORS.muted }, splitLine: { lineStyle: { color: COLORS.grid } } },
      series,
    },
    true
  );
}

/* ---------------- TAB 3: BENCHMARK ---------------- */
function renderBenchmarkCharts() {
  const comp = STATE.benchmark.comparison;
  const cBar = getChart("chartBenchBar");
  cBar.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    grid: { left: 145, right: 24, top: 34, bottom: 28 },
    xAxis: {
      type: "value",
      min: 0.96,
      max: 0.99,
      axisLabel: { color: COLORS.muted },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    yAxis: {
      type: "category",
      inverse: true,
      data: comp.map((x) => x.model),
      axisLabel: { color: COLORS.text, fontSize: 11 },
      axisLine: { lineStyle: { color: COLORS.grid } },
    },
    series: [
      {
        name: "Log-Loss (越低越好)",
        type: "bar",
        data: comp.map((x) => ({
          value: x.log_loss,
          itemStyle: {
            color: x.model.includes("V5 FPL") ? COLORS.home : x.model.includes("Closing") ? "#64748b" : "#334155",
            borderRadius: [0, 5, 5, 0],
          },
        })),
        label: { show: true, position: "right", color: COLORS.text, fontSize: 11, formatter: (p) => p.value.toFixed(4) },
      },
    ],
  });

  // Calibration curve
  const cal = STATE.benchmark.calibration;
  const cCal = getChart("chartCalibration");
  cCal.setOption({
    backgroundColor: "transparent",
    tooltip: {
      formatter: (p) =>
        p.seriesName === "实测频率"
          ? `预测概率: ${(p.value[0] * 100).toFixed(1)}%<br/>实际发生: ${(p.value[1] * 100).toFixed(1)}%`
          : "完美校准参考线",
    },
    grid: { left: 48, right: 20, top: 24, bottom: 40 },
    xAxis: {
      type: "value",
      min: 0,
      max: 1,
      name: "预测概率",
      nameLocation: "middle",
      nameGap: 24,
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      axisLabel: { color: COLORS.muted, formatter: (v) => `${v * 100}%` },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 1,
      name: "实际命中率",
      nameTextStyle: { color: COLORS.muted, fontSize: 11 },
      axisLabel: { color: COLORS.muted, formatter: (v) => `${v * 100}%` },
      splitLine: { lineStyle: { color: COLORS.grid } },
    },
    series: [
      {
        name: "完美校准",
        type: "line",
        symbol: "none",
        lineStyle: { type: "dashed", color: "rgba(255,255,255,0.3)", width: 1.5 },
        data: [[0, 0], [1, 1]],
      },
      {
        name: "实测频率",
        type: "line",
        smooth: false,
        symbolSize: 8,
        lineStyle: { color: COLORS.home, width: 2.2 },
        itemStyle: { color: COLORS.home },
        data: cal.map((pt) => [pt.predicted, pt.actual]),
      },
    ],
  });

  // Per-season trend
  const ps = STATE.benchmark.per_season;
  const cTrend = getChart("chartSeasonTrend");
  const lineColors = {
    "V5 Real-xG Blend": COLORS.home,
    "V1 Pinnacle Open": "#94a3b8",
    "Closing Odds": COLORS.away,
    "V5 Pure Football": COLORS.draw,
  };
  cTrend.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { color: COLORS.muted, fontSize: 11 } },
    grid: { left: 50, right: 20, top: 36, bottom: 28 },
    xAxis: { type: "category", data: ps.seasons, axisLabel: { color: COLORS.muted }, axisLine: { lineStyle: { color: COLORS.grid } } },
    yAxis: { type: "value", scale: true, axisLabel: { color: COLORS.muted }, splitLine: { lineStyle: { color: COLORS.grid } } },
    series: Object.entries(ps.series).map(([name, vals]) => ({
      name,
      type: "line",
      smooth: false,
      symbolSize: 6,
      lineStyle: { width: name === "V5 Real-xG Blend" ? 2.8 : 1.8, color: lineColors[name] },
      itemStyle: { color: lineColors[name] },
      data: vals,
    })),
  });
}

/* ---------------- TAB 4: LEDGER ---------------- */
function renderLedger() {
  const led = STATE.ledger;
  const v5Sum = led.summary.find((x) => x.model === "v3_hybrid");
  document.getElementById("ledgerKpiStrip").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">账本总记录</div>
      <div class="kpi-value">${led.total}</div>
      <div class="kpi-sub">已完赛 ${led.graded} · 待开赛 ${led.pending}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">实盘累计胜率</div>
      <div class="kpi-value c-home">${v5Sum ? pct(v5Sum.accuracy) : "待赛果"}</div>
      <div class="kpi-sub">V5 融合模型前向跟踪</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">实盘累计 Log-Loss</div>
      <div class="kpi-value">${v5Sum ? v5Sum.log_loss.toFixed(4) : "待赛果"}</div>
      <div class="kpi-sub">越低越准确</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">待复盘场次</div>
      <div class="kpi-value c-draw">${led.pending}</div>
      <div class="kpi-sub">第 16 周完赛后自动打分</div>
    </div>
  `;

  const tbody = document.querySelector("#ledgerTable tbody");
  tbody.innerHTML = led.rows
    .map((r) => {
      const statusBadge =
        r.status === "graded"
          ? `<span class="badge badge-pick">已复盘</span>`
          : `<span class="badge badge-neutral">待开赛</span>`;
      const hitCell = r.hit === null ? "-" : r.hit ? `<span class="c-home">OK</span>` : `<span style="color:${COLORS.alert}">MISS</span>`;
      return `
        <tr>
          <td>${r.match_date}</td>
          <td><strong>${r.home_team}</strong> vs ${r.away_team}</td>
          <td class="num">${pct(r.hybrid_H)} / ${pct(r.hybrid_D)} / ${pct(r.hybrid_A)}</td>
          <td><span class="badge badge-pick">${r.top_pick} (${pct(r.confidence)})</span></td>
          <td>${statusBadge}</td>
          <td class="num">${r.score}</td>
          <td>${hitCell}</td>
          <td class="num">${r.log_loss !== null ? r.log_loss.toFixed(3) : "-"}</td>
        </tr>
      `;
    })
    .join("");
}

/* ---------------- BOOTSTRAP ---------------- */
async function bootstrap() {
  const resp = await fetch("/api/overview");
  STATE = await resp.json();

  document.getElementById("metaSubtitle").textContent =
    `${STATE.meta.model_version} · ${STATE.meta.total_matches.toLocaleString()} 场历史数据`;
  document.getElementById("pillLogLoss").textContent = `Log-Loss ${STATE.meta.v5_log_loss.toFixed(4)}`;
  document.getElementById("pillEce").textContent = `ECE ${(STATE.meta.v5_ece * 100).toFixed(2)}%`;

  renderMatchweek();
  initCalculator();
  renderPowerSection();
  renderLedger();
}

bootstrap().catch((err) => {
  console.error(err);
  document.getElementById("metaSubtitle").textContent = "加载失败，请检查本地服务";
});
