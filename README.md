# EPL Match Prediction & Tactical Hub (`Football_Prediction`)

> **在线常驻页面（GitHub Pages · 每周五自动更新）**：👉 **https://fei218.github.io/Football_Prediction/**

一个面向长期演进的**英格兰超级联赛（EPL）胜平负概率预测、每周自动化周报与 FM 风格战术数据分析项目**。项目以博彩市场赔率（Wisdom of the Crowd）作为最强基线，通过严格防时间穿越的按赛季滚动验证（Walk-Forward Validation），从 **V1（市场基准）** 逐步演进至 **V5（FPL 球员级真实 Opta xG 融合）**，并配套 **GitHub Actions 每周自动化闭环**与 **Polymarket + Football Manager 风格常驻交互网页**。

---

## 在线网页 4 大核心视图

访问 https://fei218.github.io/Football_Prediction/ （内置英超官方狮子头全屏开场动效、支持手机与桌面端、浅/深色一键切换、20 支球队官方高清队徽本地托管）：

1. **盘口预测（Polymarket 风格动态交互）**
   - 顶部 10 场英超赛程切换条 + **16 周实力概率演变折线图**（鼠标悬停实时联动上方大字胜率，且随视角切换实时重绘）。
   - 一键在 **`V5 融合`** / **`市场去水`** / **`V5 纯足球（0 赔率）`** 之间动画切换，覆盖 **胜平负 1X2、大/小 2.5 球、双方进球 BTTS、Top 5 精确比分**，并基于 2,810 场实证阈值（50% 稳健线 / 35% 反转线）自动给出**一句话直觉结论**（如“主队稳健占优 / 容易爆冷 / 大热防冷”）。
   - 右侧悬浮 **EV 与公允赔率模拟器** + 两队近 5 场战绩脉搏圆点。
2. **球队数据（单队 FM 数据中心）**
   - 英超 20 队独立切换，展示单队 **FM 六维战术雷达（含联赛均值参考线）**、FM 战术流派与心态识别。
   - **21 项真实战术与攻防数据**（进攻射门 / 控场创造 / 防守纪律三大分组），每项直接标出**英超 20 队实时排名（`#1/20` – `#20/20`）**与分位色条。
   - 右侧附带主客场数据拆分、本赛季 Elo 动态走势图与近 5 场状态。
3. **球员 & 战术板（FM 固定槽位交互式战术板 + 实时伤停）**
   - 接入英超官方 FPL 实时接口（683 名现役球员），提供 **`4-3-3 / 4-2-3-1 / 4-4-2 / 3-4-3 / 5-4-1`** 标准固定战术槽位（支持槽位间拖拽互换、替补席一键「换上」与本地持久化保存）。
   - 每个固定槽位配备专属 **FM 位置职责切换**（如突前前锋 `AF` / 伪九号 `F9`、内锋 `IF` / 传统边锋 `W`、全能中场 `BBM` / 拖后组织核心 `DLP`、进攻边卫 `WB` / 内收边卫 `IWB`、出球中卫 `BPD`、清道夫门将 `SK` 等）与位置适配提示。
   - 右侧实时联动 **当前首发 11 人战力变化（进攻/创造/综合）与本轮 What-If 胜率推演**、个人 FM 数据档案卡及**球队实时伤停观察室**。
4. **每周复盘（实盘打分与归因分析）**
   - 每周二赛后由 GitHub Actions 自动更新：呈现每轮 **综合评级与百分制打分**（如第 16 周 `A+ · 94/100`，Log-Loss `0.8698` 跑赢市场）、三套模型同轮对比与 BTTS/O2.5 副盘战绩。
   - 支持按 `全部 / 命中 / 失手` 筛选，每场结合真实赛后射门与射正数据，自动给出**命中或失手原因拆解**。

---

## 模型演进与实证回测结果（2,810 场样本外英超，2019/20 – 2026/27）

数据源：[football-data.co.uk](https://www.football-data.co.uk/englandm.php) 2015/16 – 2026/27 共 12 个赛季（4,330 场英超）+ [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League) 球员级真实 Opta xG/xA/ICT/BPS。前 4 个赛季作为最小训练窗口，后续 8 个赛季严格按时间顺序滚动评估（零未来数据泄露）。

| 版本 | 模型 | 核心特征与方法 | Log-Loss ↓ | RPS ↓ | Brier ↓ | Accuracy ↑ | ECE ↓ |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 参考上限 | `baseline_closing` | Pinnacle **临场盘** Power 去水（赛前 ~1h） | **0.9687** | **0.1975** | **0.5750** | **54.20%** | **0.0061** |
| **V5（主干默认）** | **`v5_fpl_blend_open`** | **多源市场 + Real-xG Dixon-Coles + FPL 真实 xG/ICT/BPS** | **0.9720** *(xG 期 0.9718)* | **0.1988** *(0.1974)* | **0.5776** | 53.70% | **0.0062** |
| V3 | `baseline_avg_open` | 全市场均值初盘 Power 去水（多庄家共识） | 0.9721 | 0.1988 | 0.5776 | **54.06%** | 0.0104 |
| V1 | `baseline_open` | Pinnacle 单庄初盘 Power 去水 | 0.9723 | 0.1988 | 0.5777 | 53.88% | 0.0100 |
| V2 | `v2_blend_open` | 初盘市场 + Elo/状态纯基本面动态融合 | 0.9723 | 0.1988 | 0.5776 | 53.91% | 0.0103 |
| V3 | `v3_super_blend_open` | 多源市场 + 合成 xG Dixon-Coles + 基本面对数池融合 | 0.9724 | 0.1989 | 0.5778 | 53.74% | 0.0085 |
| V2 | `v2_residual_open` | 市场先验残差 Logit + 基本面/亚盘 | 0.9737 | 0.1991 | 0.5783 | 54.06% | 0.0144 |
| V1 | `logreg` / `gbdt` | 仅市场特征从零拟合（容易轻微过拟合） | 0.9802 / 0.9872 | 0.2006 / 0.2011 | 0.5827 / 0.5858 | 53.17% / 51.64% | 0.0143 / 0.0193 |
| **V5** | **`v5_fpl_fundamental`** | **0 赔率纯足球（Real-xG Dixon-Coles + FPL xG/ICT/BPS）** | **0.9815** *(xG 期)* | **0.2009** | 0.5855 | **52.99%** *(xG 期)* | 0.0106 |
| V3 | `v3_fundamental_only` | 0 赔率纯足球（合成 xG Dixon-Coles + Elo + 射正） | 0.9825 | 0.2020 | 0.5841 | 52.53% | 0.0126 |
| V2 | `fundamental_only` | 0 赔率纯足球（仅 Elo + 射正/状态） | 0.9850 | 0.2025 | 0.5859 | 52.99% | 0.0103 |

### V5 实验分支横向评估记录（Merge Gate）
- ✅ **`exp/v5-fpl-player-xg`（已合并至 `main`）**：接入 FPL 球员级真实 Opta xG/xA/ICT/BPS，首次在全量 2,810 场（`0.9720`）和真实 xG 覆盖期 1,670 场（`0.9718`）全面击败所有开盘基准，校准误差 ECE 压低至 **`0.62%`**（追平临场盘 `0.61%`）。
- ⚠️ **`exp/v5-context-fatigue`（远程分支存档）**：赛程密度、欧战疲劳代理、主客场分拆与战意特征；融合模型 `0.9722` 略优于单庄初盘但未过均盘基准。
- ❌ **`exp/v5-ou25-submarket`（远程分支存档）**：大小球 O/U 2.5 子市场独立建模；总进球随机噪声极高，未能击败大小球盘口基准（`0.6754` vs `0.6751`）。

---

## 项目结构

```text
Football_Prediction/
├── .github/workflows/
│   └── weekly_epl.yml            # 每周五赛前自动预测并发布 Pages / 每周二自动复盘打分
├── configs/
│   ├── v1_market.yaml            # V1：纯市场基准配置
│   ├── v2_hybrid.yaml            # V2：市场 + Elo + 状态 + 先验残差/融合配置
│   ├── v3_dixon_coles.yaml       # V3：多源市场 + Dixon-Coles 攻防模型配置
│   └── v5_fpl_xg.yaml            # V5：生产默认配置（含 FPL 真实 xG/ICT/BPS）
├── dashboard/                    # 前端源码（HTML/CSS/JS + 20 队官方 PNG 队徽）
├── docs/                         # GitHub Pages 静态发布目录（由 export_static_site.py 生成）
├── data/
│   ├── raw/                      # 原始历史 CSV 与 FPL 缓存（已 gitignore）
│   ├── processed/                # 清洗对齐后的标准比赛表（已 gitignore）
│   └── gw16_2026_fixtures.csv    # 示例：单轮待预测赛程表
├── artifacts/                    # 回测报告、训练模型与前向跟踪账本（已 gitignore）
├── src/
│   ├── config.py                 # YAML 配置与路径解析
│   ├── data/
│   │   ├── football_data.py      # football-data.co.uk 下载器与全字段标准化
│   │   ├── fpl_data.py           # FPL 球员级历史数据聚合与对齐
│   │   └── live_fixtures.py      # 赛程与实时赔率拉取（The Odds API / football-data 回退）
│   ├── features/                 # 模块化防泄露特征（market, elo, form, fpl, dixon_coles, line_movement）
│   ├── models/                   # 统一模型接口（baseline, tabular, residual, dixon_coles）
│   ├── evaluation/               # Log-Loss / RPS / Brier / ECE 与按赛季滚动验证器
│   ├── inference/                # 模型打包与赛前预测封装
│   ├── tracking/                 # 前向实盘账本、Markdown 周报与赛后归因引擎（review_engine.py）
│   ├── tactics/
│   │   ├── fm_analyzer.py        # 单队 FM 六维战术雷达与 21 项联赛排名指标引擎
│   │   └── squad_board.py        # 实时 FPL 683 名球员数据、主力阵型与伤停观察室引擎
│   └── dashboard/
│       └── api.py                # 聚合 JSON 数据引擎（同时支撑本地服务与静态站点导出）
└── scripts/
    ├── download_data.py          # 下载并清洗历史英超数据
    ├── build_v5_fpl_dataset.py   # 下载并合并 FPL 球员级真实 xG 数据
    ├── run_backtest.py           # 按赛季时间滚动回测
    ├── inspect_baseline.py       # 导出全量测试集逐场明细与校准诊断
    ├── analyze_v3_value.py       # 市场分歧、CLV 与平注模拟 ROI 分析
    ├── train_model.py            # 全量训练并导出模型 bundle
    ├── predict_match.py          # 单场比赛 CLI 预测
    ├── predict_round.py          # 整轮 10 场赛前预测脚本
    ├── v4_pipeline.py            # 每周自动化 preview / review 总控入口
    ├── run_dashboard.py          # 启动本地动态预览服务 (http://127.0.0.1:8050)
    └── export_static_site.py     # 导出静态网页到 docs/ 以供 GitHub Pages 发布
```

---

## 快速开始

### 1. 环境准备
需要 Python 3.10+：

```bash
pip install -r requirements.txt
```

### 2. 数据准备与 V5 回测
```bash
# 下载 2015/16 - 2026/27 英超历史数据并合并 FPL 球员级真实 xG
python scripts/download_data.py --config configs/v2_hybrid.yaml
python scripts/build_v5_fpl_dataset.py

# 运行 V5 按赛季滚动回测
python scripts/run_backtest.py --config configs/v5_fpl_xg.yaml
```

### 3. 每周自动化周报、赛后复盘与静态网页发布
```bash
# 赛前：自动更新最新赛果、重训 V5、拉取下轮盘口，生成周报并写入账本
python scripts/v4_pipeline.py preview --refresh-data --retrain

# 导出最新静态网页（含实时 683 名球员与伤停）到 docs/
python scripts/export_static_site.py --refresh-squads

# 赛后：自动拉取最新完赛比分，给账本中所有已完赛场次打分并生成复盘报告
python scripts/v4_pipeline.py review --refresh-data

# 如需在本地实时预览网页
python scripts/run_dashboard.py
```

### 4. 云端全自动调度（GitHub Actions）
仓库内置 [.github/workflows/weekly_epl.yml](.github/workflows/weekly_epl.yml)：
- **每周五 22:00（北京时间 / 14:00 UTC）**：自动刷新赛果、重训 V5、拉取下轮盘口与实时球员伤停，生成 Markdown 周报并自动推送更新 `docs/`，GitHub Pages 随之刷新。
- **每周二 16:00（北京时间 / 08:00 UTC）**：自动拉取完赛比分，对账本进行赛后复盘打分，并同步推送更新网页端「每周复盘」视图。
- 可选增强：在仓库 `Settings -> Secrets and variables -> Actions` 中添加 `ODDS_API_KEY`（[The Odds API](https://the-odds-api.com/) 免费额度），即可优先使用实时多庄家赔率；未配置时自动免费回退至 `football-data.co.uk/fixtures.csv`。

---

## 阶段性里程碑（Roadmap）

- [x] **V1 — 市场基准闭环**：多赛季英超数据标准化、Power Method 去水、按赛季滚动验证与单场预测 CLI。
- [x] **V2 — 独立基本面与先验残差**：动态 Elo、滚动射正/状态、休整天数、亚盘、市场先验残差与动态融合模型。
- [x] **V3 — Dixon-Coles 攻防引擎与价值分析**：时间衰减双泊松攻防模型（进球 + 合成 xG）、精确比分预测、CLV 与分歧度分析。
- [x] **V4 — 自动化实战闭环**：实时赛程/赔率拉取、每周 Markdown 周报、前向跟踪账本与赛后自动打分、GitHub Actions 定时调度。
- [x] **V5 — 数据升维（FPL 真实 xG）**：3 条实验分支严格横向对比，`exp/v5-fpl-player-xg` 全面击败开盘基准并合并至主干。
- [x] **V6 — 常驻交互网页**：Polymarket 风格极简动态概率走势页、20 队官方高清队徽、GitHub Pages 永久常驻与每周自动刷新。
- [x] **V7 — FM 球队数据中心与每周复盘**：单队 21 项 FM 指标与联赛排名（`#/20`）、英超狮子头开场动效、一句话结论，以及每周二自动发布的「每周复盘」打分与归因页面。
- [x] **V8 — FM 固定槽位交互式战术板**：11 个标准位置槽位拖拽换位/一键换人、位置专属 FM 职责切换（`AF/F9/IF/BBM/DLP/IWB/BPD/SK` 等）、位置适配提示、实时首发 11 人战力评估与 What-If 胜率推演。

---

## 免责声明
本项目仅用于足球战术数据分析、概率建模与机器学习工程研究，所有预测概率与模拟回测结果均不构成任何形式的投资或博彩建议。
