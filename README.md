# EPL Match Prediction (`Football_Prediction`)

一个面向长期演进的**英格兰超级联赛（EPL）胜/平/负概率预测项目**。项目以博彩市场赔率（Wisdom of the Crowd）作为最强基线，通过严格防时间穿越的按赛季滚动验证（Walk-Forward Validation），逐步从 **V1（市场基准）** 演进至 **V2（Elo/状态 + 先验残差融合）** 和 **V3（时间衰减 Dixon-Coles 攻防模型 + 市场分歧与 CLV 价值分析）**。

---

## 核心特性

- **严格零数据泄露**：所有历史统计（Elo、近期射正/状态、休整天数、Dixon-Coles 攻防参数）均严格按比赛时间戳滚动计算，只使用开赛日之前的历史赛果；回测采用按赛季时间顺序滚动验证（`2019/20` – `2026/27`，共 2,810 场样本外比赛）。
- **模块化可扩展架构**：数据采集、特征工程（`BaseFeatureBuilder`）、模型训练（`BaseMatchModel`）、回测评估与赛前推理完全解耦，通过 YAML 配置驱动实验迭代。
- **概率导向评估体系**：相比容易误导的单一胜率，核心采用 **Log-Loss**、**RPS（Ranked Probability Score）**、**Brier Score** 与 **ECE（校准误差）**，并配套 **Closing Line Value（CLV）** 与模拟收益分析。
- **开箱即用的赛前预测**：支持单场赔率预测与整轮 10 场英超赛前周报生成（含 V3 融合概率、0 赔率纯足球概率、Dixon-Coles 预期进球、Top 2 最可能比分与市场分歧高亮）。

---

## 演进路线与实证回测结果（2,810 场样本外英超，19/20 – 26/27）

数据源：[football-data.co.uk](https://www.football-data.co.uk/englandm.php) 2015/16 – 2026/27 共 12 个赛季（4,330 场英超），前 4 个赛季作为最小训练窗口，后续 8 个赛季逐季滚动测试。

| 版本 | 模型 | 核心特征与方法 | Log-Loss ↓ | RPS ↓ | Brier ↓ | Accuracy ↑ | ECE ↓ |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 参考上限 | `baseline_closing` | Pinnacle **临场盘** Power 去水（赛前 ~1h） | **0.9687** | **0.1975** | **0.5750** | **54.20%** | **0.0061** |
| **V5 (主干默认)** | **`v5_fpl_blend_open`** | **多源市场 + Real-xG Dixon-Coles + FPL 球员级 xG/ICT/BPS** | **0.9720** *(xG 期 0.9718)* | **0.1988** *(0.1974)* | **0.5776** | 53.70% | **0.0062** |
| V3 | `baseline_avg_open` | 全市场均值初盘 Power 去水（多庄家共识） | 0.9721 | 0.1988 | 0.5776 | **54.06%** | 0.0104 |
| V1 | `baseline_open` | Pinnacle 单庄初盘 Power 去水 | 0.9723 | 0.1988 | 0.5777 | 53.88% | 0.0100 |
| V2 | `v2_blend_open` | 初盘市场 + Elo/状态纯基本面动态融合 | 0.9723 | 0.1988 | 0.5776 | 53.91% | 0.0103 |
| V3 | `v3_super_blend_open` | 多源市场 + 合成 xG Dixon-Coles + 基本面对数池融合 | 0.9724 | 0.1989 | 0.5778 | 53.74% | 0.0085 |
| V2 | `v2_residual_open` | 市场先验残差 Logit + 基本面/亚盘 | 0.9737 | 0.1991 | 0.5783 | 54.06% | 0.0144 |
| V1 | `logreg` / `gbdt` | 仅市场特征从零拟合（容易轻微过拟合） | 0.9802 / 0.9872 | 0.2006 / 0.2011 | 0.5827 / 0.5858 | 53.17% / 51.64% | 0.0143 / 0.0193 |
| **V5** | **`v5_fpl_fundamental`** | **0 赔率纯足球（Real-xG Dixon-Coles + FPL xG/ICT/BPS）** | **0.9815** *(xG 期)* | **0.2009** | 0.5855 | **52.99%** *(xG 期)* | 0.0106 |
| V3 | `v3_fundamental_only` | 0 赔率纯足球模型（合成 xG Dixon-Coles + Elo + 射正） | 0.9825 | 0.2020 | 0.5841 | 52.53% | 0.0126 |
| V2 | `fundamental_only` | 0 赔率纯足球模型（仅 Elo + 射正/状态） | 0.9850 | 0.2025 | 0.5859 | 52.99% | 0.0103 |

### V5 实验分支横向评估记录（Merge Gate）
- ✅ **`exp/v5-fpl-player-xg`（已合并至 `main`）**：接入 FPL 球员级真实 Opta xG / xA / ICT / BPS，首次在全量 2,810 场（`0.9720`）和真实 xG 覆盖期 1,670 场（`0.9718`）全面击败所有开盘基准，并将校准误差 ECE 压低至 `0.62%`（追平临场盘 `0.61%`）。
- ⚠️ **`exp/v5-context-fatigue`（分支存档，未合并）**：赛程密度、欧战疲劳代理、主客场分拆与战意特征；融合模型 `0.9722` 略优于单庄初盘但未打败均盘基准。
- ❌ **`exp/v5-ou25-submarket`（分支存档，未合并）**：大小球 O/U 2.5 子市场独立建模；总进球噪声极高，未能击败大小球盘口基准（`0.6754` vs `0.6751`）。

### 关键实验结论
1. **市场效率极高**：直接用原始特征从零训练 ML 模型往往跑不赢专业庄家的 Power Method 去水概率；改为**市场先验残差**或**多源对数概率融合**后，校准误差可压低至 `0.85%`。
2. **Dixon-Coles 显著强化了独立足球引擎**：引入时间衰减的进球版 + 合成 xG 版双泊松攻防模型后，完全不看赔率的纯足球模型 Log-Loss 从 `0.9850` 降至 `0.9825`，并在部分赛季（如 19/20、26/27）单独跑赢开盘市场。
3. **高分歧筛选更有意义**：在 2,810 场样本外测试中，小分歧区间市场几乎不可战胜；而在 `v3_super_blend_open` 期望收益 `EV > 8%`（290 场）和 `EV > 12%`（189 场）的高分歧子集中，呈现出正向模拟 ROI 与正向 CLV 信号（注：样本量有限且赔率较高，仅作研究观测，不构成投注建议）。

---

## 项目结构

```text
Football_Prediction/
├── configs/
│   ├── v1_market.yaml           # V1：纯市场基准配置
│   ├── v2_hybrid.yaml           # V2：市场 + Elo + 状态 + 残差/融合配置
│   └── v3_dixon_coles.yaml      # V3：多源市场 + Dixon-Coles + 基本面融合配置
├── data/
│   ├── raw/football_data/       # 原始下载的英超各赛季 CSV（已 gitignore）
│   ├── processed/               # 清洗对齐后的标准数据表（已 gitignore）
│   └── gw16_2026_fixtures.csv   # 示例：英超单轮待预测赛程表
├── artifacts/                   # 回测报告与序列化模型（已 gitignore）
├── src/
│   ├── config.py                # YAML 配置与路径解析
│   ├── data/
│   │   └── football_data.py     # football-data.co.uk 下载器与字段标准化
│   ├── features/
│   │   ├── base.py              # BaseFeatureBuilder & FeaturePipeline
│   │   ├── market.py            # Power/Multiplicative 去水、亚盘、大小球、离散度
│   │   ├── elo.py               # 动态 Elo（含净胜球加权与赛季均值回归）
│   │   ├── form.py              # 滚动积分/净胜球/射正/射门占比与休整天数
│   │   ├── dixon_coles_features.py # 滚动重训进球版 + 合成 xG 版 Dixon-Coles
│   │   └── line_movement.py     # 开盘 -> 临场盘口异动（Steam）
│   ├── models/
│   │   ├── base.py              # 统一 BaseMatchModel 接口
│   │   ├── baseline.py          # 去水市场概率 / 纯 Dixon-Coles 基准
│   │   ├── tabular.py           # 正则化逻辑回归 & HistGBDT
│   │   ├── residual.py          # 市场先验残差 Logit & 多源概率融合模型
│   │   └── dixon_coles.py       # 时间衰减 Dixon-Coles 双泊松核心实现
│   ├── evaluation/
│   │   ├── metrics.py           # Log-Loss / RPS / Brier / Accuracy / ECE
│   │   └── walk_forward.py      # 严格按赛季时间滚动验证器
│   └── inference/
│       └── predictor.py         # 模型打包、加载与单场预测封装
└── scripts/
    ├── download_data.py         # 下载并清洗历史英超数据
    ├── run_backtest.py          # 运行时间滚动回测
    ├── inspect_baseline.py      # 导出全量测试集逐场明细与校准诊断
    ├── analyze_v3_value.py      # 市场分歧、CLV 与平注模拟 ROI 分析
    ├── train_model.py           # 全量训练并导出模型 bundle
    ├── predict_match.py         # 单场比赛 CLI 预测
    └── predict_round.py         # 整轮 10 场赛前预测周报（含比分预测）
```

---

## 快速开始

### 1. 环境准备
需要 Python 3.10+：

```bash
pip install -r requirements.txt
```

### 2. 下载数据并运行 V3 回测
```bash
# 下载 2015/16 - 2026/27 英超历史数据并生成标准表
python scripts/download_data.py --config configs/v3_dixon_coles.yaml

# 运行严格按赛季滚动回测（对比 V1/V2/V3 各模型）
python scripts/run_backtest.py --config configs/v3_dixon_coles.yaml

# 运行市场分歧、CLV 与模拟 ROI 分析
python scripts/analyze_v3_value.py
```

### 3. 训练模型并做赛前预测
```bash
# 导出 V3 融合模型与纯足球模型
python scripts/train_model.py --config configs/v3_dixon_coles.yaml --model v3_super_blend_open
python scripts/train_model.py --config configs/v3_dixon_coles.yaml --model v3_fundamental_only

# 预测整轮英超（输出融合概率、纯足球概率、预期进球与 Top 2 比分）
python scripts/predict_round.py --fixtures data/gw16_2026_fixtures.csv

# 或直接用 V1 市场模型快速预测单场比赛
python scripts/train_model.py --config configs/v1_market.yaml
python scripts/predict_match.py --home "Arsenal" --away "Liverpool" --odds-h 2.15 --odds-d 3.50 --odds-a 3.30
```

### 4. V4 一键自动化周报与赛后复盘
```bash
# 赛前：自动拉最新赛果、重训 V3、拉取下轮对阵与盘口，生成 Markdown 周报并写入跟踪账本
python scripts/v4_pipeline.py preview --refresh-data --retrain

# （若需手动指定赛程表，如周中早盘测试）
python scripts/v4_pipeline.py preview --fixtures data/gw16_2026_fixtures.csv

# 赛后：自动拉取最新完赛比分，给账本中所有已完赛场次打分并生成累计复盘报告
python scripts/v4_pipeline.py review --refresh-data
```
- **GitHub Actions 自动调度**：仓库内置 [.github/workflows/weekly_epl.yml](.github/workflows/weekly_epl.yml)，每周五 `14:00 UTC` 自动生成赛前预测周报，每周二 `08:00 UTC` 自动完成赛后复盘打分（也支持在 GitHub Actions 页面手动触发 `workflow_dispatch`）。如需接入实时多庄家赔率，可在仓库 Secrets 中可选配置 `ODDS_API_KEY`（[The Odds API](https://the-odds-api.com/) 免费额度）；未配置时自动免费回退至 `football-data.co.uk/fixtures.csv`。

---

## 长期 Roadmap

- [x] **V1 — 市场基准闭环**：多赛季英超数据标准化、Power Method 去水、按赛季滚动验证与单场预测 CLI。
- [x] **V2 — 独立基本面与先验残差**：动态 Elo、滚动射正/状态、休整天数、亚盘、市场先验残差与动态融合模型。
- [x] **V3 — Dixon-Coles 攻防引擎与价值分析**：时间衰减双泊松攻防模型（进球 + 合成 xG）、精确比分预测、CLV 与分歧度分析。
- [x] **V4 — 自动化实战闭环**：实时赛程/赔率拉取（The Odds API / football-data 自动回退）、每周 Markdown 预测周报（含 O/U 2.5、BTTS、Top 2 比分、分歧预警）、前向跟踪账本与赛后自动打分、GitHub Actions 定时调度。
- [x] **V5 — 数据升维（FPL 球员级真实 xG）**：接入 FPL 球员级 Opta xG / xA / ICT / BPS 与 Real-xG Dixon-Coles，首次全面超越开盘市场基准，已合并至主干并接入每周自动化周报。
- [ ] **V6 — 可视化看板与实盘追踪**：搭建轻量 Web 看板展示球队实时 Elo/攻防象限图、每轮预测与历史实盘复盘曲线。

---

## 免责声明
本项目仅用于体育数据分析、概率建模与机器学习工程研究，所有预测概率与模拟回测结果均不构成任何形式的投资或博彩建议。
