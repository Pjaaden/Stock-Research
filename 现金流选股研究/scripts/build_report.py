#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据 screen_cashflow.py 的输出 CSV 生成 HTML 报告（不重新取数）。"""

import os
from datetime import datetime
import json

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
STAMP = "20261130"
OUT = os.path.join(BASE, f"现金流800筛选与观察池_{STAMP}.html")

panel = pd.read_csv(os.path.join(DATA, f"cashflow_panel_{STAMP}.csv"), dtype={"code": str})
for f in [panel]:
    f["code"] = f["code"].str.zfill(6)
idx_fy = pd.read_csv(os.path.join(DATA, f"cashflow_index50_fy_{STAMP}.csv"), dtype={"code": str})
idx_ttm = pd.read_csv(os.path.join(DATA, f"cashflow_index50_ttm_{STAMP}.csv"), dtype={"code": str})
wl = pd.read_csv(os.path.join(DATA, f"cashflow_watchlist_{STAMP}.csv"), dtype={"code": str})
for f in [idx_fy, idx_ttm, wl]:
    f["code"] = f["code"].str.zfill(6)

# ---------------- 统计 ----------------
csi = panel[panel["is_csi800"]]
ex = csi[~csi["is_fin_re"]]
ex = ex.copy()
ex["pq"] = ex["profit_quality"].rank(pct=True)
fy1 = ex[(ex["fcf25"] > 0) & (ex["ev25"] > 0)]
fy2 = fy1[fy1["ocf_pos_5y"]]
fy3 = fy2[fy2["pq"] >= 0.2]
tt1 = ex[(ex["fcf_ttm"] > 0) & (ex["ev_latest"] > 0)]
tt2 = tt1[tt1["ocf_pos_5y"]]
tt3 = tt2[tt2["pq"] >= 0.2]

z = panel[~panel["is_st"] & ~panel["is_fin_re"]]
z1 = z[z["mcap"] >= 5e9]
z2 = z1[(z1["fcf_ttm"] > 0) & (z1["fcf25"] > 0) & z1["fcf_pos_3y"] & z1["ocf_pos_5y"]]
z3 = z2[(z2["fcf_yield_ttm"] >= 0.03) & (z2["debt_ratio_fy"] <= 65) &
        (z2["ocf_np25"] >= 0.6) & (z2["ocf_np25"] <= 3.0) & (z2["roa"] >= 0.03) &
        (z2["ocf_cv"] <= 0.6) & (z2["fcf_ocf"] >= 0.2) & (z2["fcf_ocf"] <= 1.0)]
z4 = z3[z3["div_years"] >= 2]

actual = set(panel[panel["is_index_cf"]]["code"])
ov_fy = len(set(idx_fy["code"]) & actual)
ov_ttm = len(set(idx_ttm["code"]) & actual)

# 前十大权重（FCF 加权，10% 上限迭代）
w = idx_fy[["code", "name", "fcf25"]].copy()
w["wt"] = w["fcf25"] / w["fcf25"].sum()
for _ in range(20):
    over = w["wt"] > 0.10
    if not over.any():
        break
    excess = (w.loc[over, "wt"] - 0.10).sum()
    w.loc[over, "wt"] = 0.10
    free = ~over
    w.loc[free, "wt"] += excess * w.loc[free, "wt"] / w.loc[free, "wt"].sum()
w = w.sort_values("wt", ascending=False)

# 已覆盖标的
COVERED = {"600007": "中国国贸", "601058": "赛轮集团", "002884": "凌霄泵业",
           "002154": "报喜鸟", "600814": "杭州解百", "601156": "东航物流"}
cov_rows = panel[panel["code"].isin(COVERED)].copy()
cov_rows["rank"] = cov_rows["code"].map(
    {c: i + 1 for i, c in enumerate(wl["code"].tolist())})
cov_rows = cov_rows.sort_values(["rank"])

wl_tier = wl["tier"].value_counts().to_dict()
n_index_in_wl = int(wl["is_index_cf"].sum())
n_cycle = int(wl["is_cycle"].sum())
med_mcap = wl["mcap_yi"].median()
med_fcf = wl["fcf_yield_ttm"].median()
med_div = wl["div_yield"].median()

# ---------------- 格式化工具 ----------------
def yi(x):
    return f"{x/1e8:,.1f}"


def pct(x, d=2):
    return f"{x:.{d}f}%"


def table_index(df):
    rows = []
    for _, r in df.iterrows():
        rows.append(
            f"<tr><td class='num'>{r['fcf_yield25']*100:.2f}%</td>"
            f"<td class='mono'>{r['code']}</td><td>{r['name']}</td>"
            f"<td class='dim'>{r['industry']}</td>"
            f"<td class='num'>{r['mcap']/1e8:,.0f}</td>"
            f"<td class='num'>{r['fcf25']/1e8:,.1f}</td>"
            f"<td class='num'>{r['div_yield']*100:.2f}%</td>"
            f"<td class='num'>{r['ocf_np25']:.2f}</td></tr>")
    return "\n".join(rows)


def table_wl(df):
    rows = []
    for i, (_, r) in enumerate(df.iterrows(), 1):
        flag = []
        if r["is_cycle"]:
            flag.append("<span class='tag tag-warn'>周期</span>")
        if r["is_index_cf"]:
            flag.append("<span class='tag tag-green'>指数成分</span>")
        if isinstance(r["coverage"], str) and r["coverage"]:
            flag.append(f"<span class='tag tag-gold'>{r['coverage']}</span>")
        if not r["pq_pass"]:
            flag.append("<span class='tag tag-blue'>盈利质量未过</span>")
        rows.append(
            f"<tr><td class='num'>{i}</td><td class='mono'>{r['code']}</td>"
            f"<td><strong>{r['name']}</strong></td><td class='dim'>{r['industry']}</td>"
            f"<td class='num'>{r['mcap_yi']:,.0f}</td>"
            f"<td class='num'>{r['fcf_yield_ttm']:.2f}%</td>"
            f"<td class='num'>{r['fcf_ttm_yi']:.1f}</td>"
            f"<td class='num'>{r['div_yield']:.2f}%</td>"
            f"<td class='num'>{r['payout_3y']:.0f}%</td>"
            f"<td class='num'>{r['ocf_np25']:.2f}</td>"
            f"<td class='num'>{r['ocf_cv']:.2f}</td>"
            f"<td class='num'>{r['debt_ratio_fy']:.0f}%</td>"
            f"<td class='num'><strong>{r['score']:.1f}</strong></td>"
            f"<td>{r['tier']}</td><td class='flags'>{''.join(flag)}</td></tr>")
    return "\n".join(rows)


def table_weights(df):
    rows = []
    for i, (_, r) in enumerate(df.head(10).iterrows(), 1):
        rows.append(f"<tr><td class='num'>{i}</td><td class='mono'>{r['code']}</td>"
                    f"<td>{r['name']}</td><td class='num'>{r['wt']*100:.2f}%</td></tr>")
    return "\n".join(rows)


def table_covered(df):
    rows = []
    for _, r in df.iterrows():
        rank = f"#{int(r['rank'])}" if pd.notna(r["rank"]) else "口径外"
        note = ""
        if r["code"] == "600007":
            note = "房地产，按指数规则剔除；REIT 型现金流"
        elif r["code"] == "601058":
            note = "FCF 为负（资本开支周期）"
        elif r["code"] == "600814":
            note = "ROA 2.6%，低于扩展池 3% 门槛"
        elif r["code"] == "002154":
            note = "市值 49.2 亿，略低于 50 亿门槛"
        elif r["code"] == "002884":
            note = "盈利质量未过指数门槛（OCF<营业利润），但现金回报高"
        elif r["code"] == "601156":
            note = "指数成分，FCF 率 20%"
        rows.append(
            f"<tr><td class='mono'>{r['code']}</td><td>{r['name']}</td>"
            f"<td class='dim'>{r['industry']}</td>"
            f"<td class='num'>{r['mcap']/1e8:,.0f}</td>"
            f"<td class='num'>{r['fcf_yield_ttm']*100:.2f}%</td>"
            f"<td class='num'>{r['div_yield']*100:.2f}%</td>"
            f"<td class='num'>{r['ocf_np25']:.2f}</td>"
            f"<td class='num'>{r['roa']*100:.1f}%</td>"
            f"<td class='num'>{r['ocf_cv']:.2f}</td>"
            f"<td class='num'>{r['debt_ratio_fy']:.0f}%</td>"
            f"<td class='num'>{rank}</td><td class='dim'>{note}</td></tr>")
    return "\n".join(rows)


# 图表数据
funnel_labels = ["A股（非ST、非金融地产）", "市值≥50亿", "FCF>0 且 5年OCF为正", "质量门槛", "连续分红≥2年", "观察池 Top30"]
funnel_values = [len(z), len(z1), len(z2), len(z3), len(z4), len(wl)]

ind = wl["industry"].value_counts().head(10)
industry_labels = ind.index.tolist()
industry_values = ind.values.tolist()

scatter = [
    {"x": round(float(r["fcf_yield_ttm"]), 2), "y": round(float(r["div_yield"]), 2),
     "r": int(max(4, min(14, (float(r["score"]) - 55) / 2.2))),
     "n": r["name"], "c": bool(r["is_cycle"])}
    for _, r in wl.iterrows()
]

now = datetime.now().strftime("%Y-%m-%d %H:%M")
html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>自由现金流选股 · 参照中证800自由现金流指数 · {STAMP}</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Noto+Serif+SC:wght@300;400;600;700&family=Syne:wght@400;600;700;800&display=swap" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  :root {{
    --bg:#faf8f5; --surface:#fff; --surface2:#f4f1ec; --border:#e2ddd6;
    --text:#1a1714; --text2:#5a534a; --text3:#8c8078;
    --accent:#2d5a27; --accent2:#4a8f40; --accent-light:#e8f2e6;
    --warn:#8b4513; --warn-light:#fdf0e8; --neutral:#3d4a6b; --neutral-light:#edf0f7;
    --gold:#c9a84c; --gold-light:#fdf6e3; --red:#c0392b; --red-light:#fdecea;
  }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ background:var(--bg); color:var(--text); font-family:'Noto Serif SC',serif; font-size:14px; line-height:1.7; }}
  .report-header {{ background:var(--surface); border-bottom:2px solid var(--border); padding:44px 60px 32px; position:relative; }}
  .report-header::before {{ content:''; position:absolute; top:0; left:0; right:0; height:4px;
    background:linear-gradient(90deg,var(--accent) 0%,var(--accent2) 45%,var(--gold) 100%); }}
  .header-meta {{ font-family:'IBM Plex Mono',monospace; font-size:11px; color:var(--text3); letter-spacing:.06em;
    margin-bottom:14px; display:flex; gap:18px; flex-wrap:wrap; }}
  .header-meta .hl {{ color:var(--accent); }}
  .company-name {{ font-family:'Syne',sans-serif; font-size:30px; font-weight:800; line-height:1.15; margin-bottom:4px; }}
  .company-sub {{ font-family:'IBM Plex Mono',monospace; font-size:12.5px; color:var(--text3); margin-bottom:18px; }}
  .header-tags {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:24px; }}
  .tag {{ display:inline-block; padding:3px 9px; border-radius:20px; font-family:'IBM Plex Mono',monospace;
    font-size:10px; font-weight:500; letter-spacing:.03em; white-space:nowrap; }}
  .tag-green {{ background:var(--accent-light); color:var(--accent); }}
  .tag-gold {{ background:var(--gold-light); color:#8a6d1a; }}
  .tag-blue {{ background:var(--neutral-light); color:var(--neutral); }}
  .tag-warn {{ background:var(--warn-light); color:var(--warn); }}
  .header-kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:1px; background:var(--border);
    border:1px solid var(--border); border-radius:8px; overflow:hidden; }}
  .kpi-cell {{ background:var(--surface); padding:13px 15px; }}
  .kpi-label {{ font-family:'IBM Plex Mono',monospace; font-size:9.5px; color:var(--text3); letter-spacing:.05em; margin-bottom:3px; }}
  .kpi-value {{ font-family:'IBM Plex Mono',monospace; font-size:18px; font-weight:600; line-height:1.15; }}
  .kpi-change {{ font-family:'IBM Plex Mono',monospace; font-size:10px; margin-top:2px; color:var(--text3); }}
  .content {{ max-width:1140px; margin:0 auto; padding:38px 40px; }}
  .section {{ margin-bottom:44px; }}
  .section-title {{ font-family:'Syne',sans-serif; font-size:18px; font-weight:700; margin-bottom:18px;
    padding-bottom:9px; border-bottom:1.5px solid var(--border); display:flex; align-items:center; gap:10px; }}
  .section-title .num {{ font-family:'IBM Plex Mono',monospace; font-size:11px; color:var(--accent);
    background:var(--accent-light); padding:2px 8px; border-radius:4px; font-weight:600; }}
  .card {{ background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:20px 22px; margin-bottom:15px; }}
  .card-title {{ font-family:'Syne',sans-serif; font-size:13.5px; font-weight:700; margin-bottom:10px; }}
  .summary-banner {{ background:linear-gradient(135deg,#2d5a27 0%,#3d7a35 100%); color:#fff;
    border-radius:10px; padding:22px 26px; margin-bottom:26px; }}
  .summary-banner h3 {{ font-family:'Syne',sans-serif; font-size:16px; font-weight:700; margin-bottom:7px; line-height:1.45; }}
  .summary-banner p {{ font-size:12.8px; opacity:.9; line-height:1.7; }}
  .summary-banner p + p {{ margin-top:6px; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; }}
  th {{ background:var(--surface2); font-family:'IBM Plex Mono',monospace; font-size:9.5px; font-weight:500;
    color:var(--text3); letter-spacing:.04em; padding:7px 7px; text-align:left; border-bottom:1.5px solid var(--border); white-space:nowrap; }}
  td {{ padding:6px 7px; border-bottom:1px solid var(--border); vertical-align:middle; }}
  tr:last-child td {{ border-bottom:none; }}
  tr:hover td {{ background:var(--surface2); }}
  .num {{ font-family:'IBM Plex Mono',monospace; text-align:right; white-space:nowrap; }}
  .mono {{ font-family:'IBM Plex Mono',monospace; color:var(--text2); }}
  .dim {{ color:var(--text3); font-size:11px; }}
  .flags {{ min-width:120px; }}
  .grid-2 {{ display:grid; grid-template-columns:1fr 1fr; gap:15px; }}
  .grid-3 {{ display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }}
  .chart-wrap {{ position:relative; height:250px; }}
  .callout {{ border-radius:8px; padding:14px 18px; margin-bottom:10px; border-left:3px solid; }}
  .callout-green {{ background:var(--accent-light); border-color:var(--accent2); }}
  .callout-warn {{ background:var(--warn-light); border-color:var(--warn); }}
  .callout-blue {{ background:var(--neutral-light); border-color:var(--neutral); }}
  .callout-gold {{ background:var(--gold-light); border-color:var(--gold); }}
  .callout-title {{ font-family:'Syne',sans-serif; font-weight:700; font-size:12.5px; margin-bottom:5px; }}
  .callout p {{ font-size:12.5px; line-height:1.65; color:var(--text2); }}
  .callout p + p {{ margin-top:5px; }}
  .mono-inline {{ font-family:'IBM Plex Mono',monospace; font-size:12px; background:var(--surface2); padding:1px 5px; border-radius:3px; }}
  .formula {{ font-family:'IBM Plex Mono',monospace; font-size:11.5px; background:var(--surface2);
    border:1px dashed var(--border); border-radius:6px; padding:10px 13px; color:var(--text2); line-height:1.8; }}
  .report-footer {{ background:var(--surface2); border-top:1px solid var(--border); padding:24px 60px; margin-top:36px;
    font-family:'IBM Plex Mono',monospace; font-size:10.5px; color:var(--text3); display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
  .source-list {{ font-size:11.5px; color:var(--text3); line-height:1.9; }}
  .source-list a {{ color:var(--neutral); text-decoration:none; border-bottom:1px dotted var(--border); }}
  @media (max-width:900px) {{
    .report-header {{ padding:30px 22px; }} .content {{ padding:22px; }}
    .grid-2, .grid-3, .header-kpis {{ grid-template-columns:1fr; }}
    .table-scroll {{ overflow-x:auto; }}
  .table-scroll table {{ min-width: 980px; }}
  }}
</style>
</head>
<body>

<div class="report-header">
  <div class="header-meta">
    <span>策略工具 · 自由现金流选股</span><span style="color:var(--text3)">|</span>
    报告日期：<span class="hl">{now}</span><span style="color:var(--text3)">|</span>
    口径：<span>中证800自由现金流指数（932368）</span><span style="color:var(--text3)">|</span>
    数据：<span>东方财富 / 中证指数 · 免费接口</span>
  </div>
  <div class="company-name">自由现金流选股 · 指数复刻与观察池</div>
  <div class="company-sub">中证800自由现金流指数口径 + 全 A 扩展筛选 · 为 watchlist 扩充提供可复核的候选集</div>
  <div class="header-tags">
    <span class="tag tag-green">剔除金融地产</span>
    <span class="tag tag-green">连续5年OCF为正</span>
    <span class="tag tag-gold">FCF/EV 选样</span>
    <span class="tag tag-gold">自由现金流加权（单只≤10%）</span>
    <span class="tag tag-blue">全A 5,931 只</span>
    <span class="tag tag-blue">免费数据接口</span>
    <span class="tag tag-warn">周期高FCF需人工复核</span>
  </div>
  <div class="header-kpis">
    <div class="kpi-cell"><div class="kpi-label">指数复刻（FY2025）</div><div class="kpi-value">{len(idx_fy)} 只</div><div class="kpi-change">FCF率门槛 {idx_fy['fcf_yield25'].min()*100:.2f}%</div></div>
    <div class="kpi-cell"><div class="kpi-label">指数复刻（TTM）</div><div class="kpi-value">{len(idx_ttm)} 只</div><div class="kpi-change">FCF率门槛 {idx_ttm['fcf_yield_ttm'].min()*100:.2f}%</div></div>
    <div class="kpi-cell"><div class="kpi-label">扩展观察池</div><div class="kpi-value">{len(wl)} 只</div><div class="kpi-change">A {wl_tier.get('A',0)} / B {wl_tier.get('B',0)} / C {wl_tier.get('C',0)} · 中位市值 {med_mcap:.0f}亿</div></div>
    <div class="kpi-cell"><div class="kpi-label">与实际指数重叠</div><div class="kpi-value">{ov_fy} / {ov_ttm}</div><div class="kpi-change">FY / TTM，共 50 只</div></div>
  </div>
</div>

<div class="content">

  <div class="summary-banner">
    <h3>把"现金创造力"变成可复核的候选集：50 只指数复刻 + 30 只扩展观察池</h3>
    <p>复刻口径按 932368 编制方案逐条执行：中证800 样本、剔除金融地产、FCF 与 EV 均为正、连续 5 年 OCF 为正、盈利质量前 80%、按 FCF/EV 取前 50、FCF 加权单只≤10%。以 2025 年报计算，入选门槛为 <strong>FCF 率 {idx_fy['fcf_yield25'].min()*100:.2f}%</strong>；以前三季度 TTM 计算，门槛为 <strong>{idx_ttm['fcf_yield_ttm'].min()*100:.2f}%</strong>。</p>
    <p>扩展池把同一套现金流门槛推广到全 A（剔除 ST、金融地产、上市不足 5 年），再叠加现金回报（股息率/派息率/连续分红）、经营稳定性（OCF 波动率/OCF-NP）、资产质量（负债率/现金厚度）打分。30 只中 A 级 {wl_tier.get('A',0)} 只、B 级 {wl_tier.get('B',0)} 只、C 级 {wl_tier.get('C',0)} 只；中位 FCF 率 {med_fcf:.2f}%、中位股息率 {med_div:.2f}%。</p>
    <p><strong>定位：这是候选集，不是买入清单。</strong>周期股的高 FCF 率常来自景气高点（煤炭、铝、航运），必须结合商品价格位置与资本开支周期复核；真正的"现金奶牛"应同时满足 FCF 率高、OCF 稳定、分红连续、负债低四个条件。</p>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">01</span> 口径：932368 编制方案逐条映射</div>
    <div class="card">
      <table>
        <thead><tr><th style="width:20%">规则</th><th style="width:36%">指数原文</th><th>本脚本实现</th></tr></thead>
        <tbody>
          <tr><td>样本空间</td><td>中证800指数样本</td><td>中证指数官网最新成分（2026-11-27，800 只）</td></tr>
          <tr><td>行业剔除</td><td>中证一级行业不属于金融或房地产</td><td>东财行业名含"银行/保险/证券/多元金融/房地产"即剔除</td></tr>
          <tr><td>FCF / EV</td><td>FCF=过去一年OCF−过去一年购建长期资产支付的现金；EV=总市值+总负债−货币资金</td><td>年报口径用 2025 年报；TTM 用 2025 年报+2026Q3−2025Q3</td></tr>
          <tr><td>连续 5 年 OCF</td><td>连续 5 年经营活动现金流量净额为正</td><td>2021–2025 五个年度 OCF 全部 &gt; 0</td></tr>
          <tr><td>盈利质量</td><td>(过去一年OCF−过去一年营业利润)/总资产，排名前 80%</td><td>按中证800非金融地产样本内百分位排名 ≥ 20%</td></tr>
          <tr><td>选样</td><td>按 FCF/EV 从高到低取前 50</td><td>年报与 TTM 两套排名，各取前 50</td></tr>
          <tr><td>加权</td><td>自由现金流加权，单只≤10%，季度调样</td><td>报告展示前十大权重（10% 上限迭代），未做历史调样模拟</td></tr>
        </tbody>
      </table>
      <div class="formula">
        FCF = 经营活动现金流量净额 − 购建固定资产、无形资产和其他长期资产支付的现金<br>
        EV = 总市值 + 总负债 − 货币资金；FCF 率 = FCF / EV<br>
        盈利质量 = (OCF − 营业利润) / 总资产
      </div>
    </div>
    <div class="callout callout-blue">
      <div class="callout-title">一个必须说明的差异：指数实际成分 ≠ 当期从零重排</div>
      <p>把我们的复刻结果与 932368 实际成分对照，年报口径重叠 <strong>{ov_fy}/50</strong>、TTM 口径 <strong>{ov_ttm}/50</strong>。实际成分里有贵州茅台、伊利股份、中国电信、上汽集团等 FCF 率仅 2%–6% 的公司，而按当期从零重排它们进不了前 50——这说明指数季度调样存在<strong>缓冲区/换手约束</strong>（公开编制方案未披露细节），或中证使用了自有口径的历史数据。我们的复刻是"每期从零重排"版本，比实际指数更偏当期高 FCF 率，不应把重叠率当作正确率。</p>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">02</span> 数据链路与复现方式</div>
    <div class="grid-2">
      <div class="card">
        <div class="card-title">免费数据源</div>
        <table>
          <thead><tr><th>数据</th><th>接口</th><th>用途</th></tr></thead>
          <tbody>
            <tr><td>全A行情</td><td class="mono">push2.eastmoney.com</td><td>市值、PE、PB、行业</td></tr>
            <tr><td>三大报表</td><td class="mono">datacenter-web.eastmoney.com</td><td>OCF、资本开支、总资产/负债、营业利润</td></tr>
            <tr><td>分红</td><td class="mono">akshare stock_fhps_em</td><td>每10股派息、EPS、派息率</td></tr>
            <tr><td>指数成分</td><td class="mono">akshare index_stock_cons_csindex</td><td>中证800、932368 成分</td></tr>
          </tbody>
        </table>
      </div>
      <div class="card">
        <div class="card-title">复现命令</div>
        <div class="formula">
          pip3 install --user pandas numpy akshare<br><br>
          # 全量刷新（首次约 8–10 分钟）<br>
          python3 现金流选股研究/scripts/screen_cashflow.py --mode all --top 30 --refresh<br><br>
          # 用缓存重跑（秒级）<br>
          python3 现金流选股研究/scripts/screen_cashflow.py --mode all --top 30<br><br>
          # 重新生成报告<br>
          python3 现金流选股研究/scripts/build_report.py
        </div>
        <p class="dim" style="margin-top:8px">缓存位于 <span class="mono-inline">~/.cache/trae_cashflow/</span>；JSON/CSV 输出在 <span class="mono-inline">现金流选股研究/data/</span>。</p>
      </div>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">03</span> 筛选漏斗：从 5,931 只到 30 只</div>
    <div class="card">
      <div class="chart-wrap" style="height:230px"><canvas id="funnelChart"></canvas></div>
      <p class="dim" style="margin-top:8px">扩展池漏斗。指数复刻漏斗：中证800 800 → 剔除金融地产 706 → FCF/EV 为正 482 → 连续5年OCF为正 398 → 盈利质量前80% 343 → 前50（门槛 {idx_fy['fcf_yield25'].min()*100:.2f}%）。</p>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">04</span> 结果 A：指数复刻 50 只（2025 年报口径）</div>
    <div class="card">
      <div class="table-scroll">
        <table>
          <thead><tr><th>FCF率</th><th>代码</th><th>名称</th><th>行业</th><th>市值(亿)</th><th>FCF(亿)</th><th>股息率</th><th>OCF/NP</th></tr></thead>
          <tbody>
{table_index(idx_fy)}
          </tbody>
        </table>
      </div>
      <p class="dim" style="margin-top:8px">按 FCF/EV 降序排列。股息率为 2025 年度每股派息 / 2026-11-30 现价；OCF/NP 为 2025 年经营现金流 / 归母净利润。完整字段见 CSV。</p>
    </div>
    <div class="grid-2">
      <div class="card">
        <div class="card-title">前十大权重（FCF 加权，单只 10% 上限）</div>
        <table>
          <thead><tr><th>#</th><th>代码</th><th>名称</th><th>权重</th></tr></thead>
          <tbody>
{table_weights(w)}
          </tbody>
        </table>
        <p class="dim" style="margin-top:8px">权重集中于格力、长城汽车、TCL科技、五粮液、中国铝业等 FCF 绝对额大的公司，单只上限 10%。</p>
      </div>
      <div class="card">
        <div class="card-title">TTM 口径前 10（景气高点样本）</div>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th>行业</th><th class="num">TTM FCF率</th></tr></thead>
          <tbody>
{''.join(f"<tr><td class='mono'>{r['code']}</td><td>{r['name']}</td><td class='dim'>{r['industry']}</td><td class='num'>{r['fcf_yield_ttm']*100:.2f}%</td></tr>" for _, r in idx_ttm.head(10).iterrows())}
          </tbody>
        </table>
        <p class="dim" style="margin-top:8px">TTM 榜前列出现云铝、中国铝业、神火等周期股，FCF 率 20%+ 多来自景气高点，不能线性外推。</p>
      </div>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">05</span> 结果 B：扩展观察池 Top30（全 A 口径）</div>
    <div class="card">
      <div class="table-scroll">
        <table>
          <thead><tr><th>#</th><th>代码</th><th>名称</th><th>行业</th><th>市值(亿)</th><th>FCF率</th><th>FCF(亿)</th><th>股息率</th><th>派息率3y</th><th>OCF/NP</th><th>OCF波动</th><th>负债率</th><th>得分</th><th>层</th><th>标记</th></tr></thead>
          <tbody>
{table_wl(wl)}
          </tbody>
        </table>
      </div>
      <p class="dim" style="margin-top:8px">FCF率、股息率、派息率、ROA 为百分比；OCF波动 = 2021–2025 年 OCF 标准差 / 均值，越低越稳；得分为现金创造力 35 + 现金回报 30 + 经营稳定性 25 + 资产质量 10 的百分位加权。</p>
    </div>
    <div class="grid-2">
      <div class="card">
        <div class="card-title">行业分布（Top10）</div>
        <div class="chart-wrap" style="height:240px"><canvas id="industryChart"></canvas></div>
      </div>
      <div class="card">
        <div class="card-title">FCF 率 vs 股息率（气泡=得分，橙色=周期）</div>
        <div class="chart-wrap" style="height:240px"><canvas id="scatterChart"></canvas></div>
      </div>
    </div>
    <div class="callout callout-gold">
      <div class="callout-title">怎么读这 30 只</div>
      <p><strong>A 级（3 只）：</strong>吉林高速、分众传媒、九强生物——高 FCF 率 + 高分红 + 低波动，优先进入深度研究队列。<strong>B 级（{wl_tier.get('B',0)} 只）：</strong>现金流与分红都合格，但各有瑕疵（周期属性、派息率偏低、OCF/NP 偏高），适合作为观察池第二层。<strong>C 级（{wl_tier.get('C',0)} 只）：</strong>单项指标突出但综合一般，仅作备选。</p>
      <p>标记说明：<span class="tag tag-warn">周期</span> 需结合商品价格位置；<span class="tag tag-green">指数成分</span> 已在 932368 内；<span class="tag tag-gold">已覆盖</span> 是项目现有研究标的；<span class="tag tag-blue">盈利质量未过</span> 表示按指数公式 (OCF−营业利润)/总资产 排名后 20%（如凌霄泵业、因利息收入抬高营业利润）。</p>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">06</span> 已覆盖标的在口径下的位置</div>
    <div class="card">
      <div class="table-scroll">
        <table>
          <thead><tr><th>代码</th><th>名称</th><th>行业</th><th>市值(亿)</th><th>FCF率</th><th>股息率</th><th>OCF/NP</th><th>ROA</th><th>OCF波动</th><th>负债率</th><th>扩展池排名</th><th>说明</th></tr></thead>
          <tbody>
{table_covered(cov_rows)}
          </tbody>
        </table>
      </div>
      <p class="dim" style="margin-top:8px">排名为扩展观察池中的名次；"口径外"表示被行业剔除或未通过硬门槛，不代表公司质地差。</p>
    </div>
    <div class="callout callout-green">
      <div class="callout-title">三个直接结论</div>
      <p>① <strong>凌霄泵业在扩展池排第 16</strong>（FCF 率 6.87%、股息率 5.98%、负债率 7.6%、OCF 波动 0.28），现金回报与资产质量都靠前；但它不通过指数的"盈利质量"门槛（OCF 低于营业利润约 0.7 亿元，主因利息收入与营运资金），说明指数口径与红利口径并不完全重合。</p>
      <p>② <strong>东航物流排第 26</strong>（FCF 率 20.0%、股息率 3.57%、OCF/NP 2.31），同时是 932368 实际成分——高 FCF 率来自航空货运景气与低资本开支，需跟踪运价周期。</p>
      <p>③ <strong>中国国贸、报喜鸟、杭州解百</strong>分别因"房地产行业剔除 / 市值 49.2 亿差 0.8 亿 / ROA 2.6% 低于 3%"落在门外；赛轮因资本开支周期导致 FCF 为负。这不是否定，而是说明筛选器是"现金创造力"的单维切片。</p>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">07</span> 交叉验证：与实际指数的差异</div>
    <div class="card">
      <table>
        <thead><tr><th>对照项</th><th class="num">结果</th><th>解释</th></tr></thead>
        <tbody>
          <tr><td>年报口径复刻 vs 实际成分</td><td class="num">{ov_fy}/50</td><td>复刻更偏当期高 FCF 率；实际成分含较多"存量"大盘股</td></tr>
          <tr><td>TTM 口径复刻 vs 实际成分</td><td class="num">{ov_ttm}/50</td><td>TTM 更接近调样时点，重叠率更高</td></tr>
          <tr><td>实际成分中未进入复刻的样本</td><td class="num">{50-ov_fy} 只</td><td>多为 FCF 率 2%–7% 的大盘蓝筹（茅台、伊利、电信、上汽、潍柴等）</td></tr>
          <tr><td>复刻中不在实际成分的样本</td><td class="num">{50-ov_fy} 只</td><td>多为当期 FCF 率 8%–20% 的中小盘/周期股</td></tr>
        </tbody>
      </table>
      <div class="callout callout-warn" style="margin-top:10px">
        <div class="callout-title">差异的三个来源（按重要性）</div>
        <p><strong>① 调样缓冲：</strong>指数季度调样通常设置缓冲区/换手约束，存量成分即使 FCF 率排名下滑也可能保留；公开方案未披露细节。<strong>② 数据口径：</strong>中证使用自有数据库与"过去一年"定义，我们用东财批量年报/TTM，个别科目（如营业利润、资本开支）存在重述差异。<strong>③ 盈利质量公式：</strong>该指标对高利润率、利息收入高的公司不友好（茅台、凌霄均为负值），实际成分却包含它们，说明指数执行中可能使用了不同数据或放宽了该条件。</p>
      </div>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">08</span> 使用建议：如何接入现有观察池</div>
    <div class="grid-3">
      <div class="card">
        <div class="card-title">第一步：先看 A 级 3 只</div>
        <p style="font-size:12.5px;color:var(--text2);line-height:1.8">吉林高速（22.3% FCF率、4.5% 股息率、OCF 波动 0.16）、分众传媒（9.4%、3.6%、指数成分）、九强生物（7.0%、5.8%、派息率 95%）。三只均满足"低负债 + 连续分红 + 现金流稳定"，适合进入深度研究。</p>
      </div>
      <div class="card">
        <div class="card-title">第二步：B 级按行业补充</div>
        <p style="font-size:12.5px;color:var(--text2);line-height:1.8">现有池偏消费/制造，可优先补充：高速公路（山西高速、福建高速）、公用事业（联美控股、宝新能源）、医药（丽珠集团、康恩贝）、传媒（中原传媒）。同一行业只选 1–2 只，避免行业集中。</p>
      </div>
      <div class="card">
        <div class="card-title">第三步：季度滚动</div>
        <p style="font-size:12.5px;color:var(--text2);line-height:1.8">每季财报后重跑脚本（缓存下秒级），重点看：FCF 率排名变化、OCF/NP 是否跌破 0.6、股息率是否被股价上涨压缩、资本开支是否突然放大。连续两个季度跌出前 50 的，移出观察池。</p>
      </div>
    </div>
    <div class="callout callout-blue">
      <div class="callout-title">与 watchlist.json 的衔接</div>
      <p>本次不改动 <span class="mono-inline">data/watchlist.json</span>，避免把"筛选结果"直接当成"研究结论"。建议先人工复核 A 级 3 只 + B 级中与现有持仓互补的 3–5 只，再把通过初筛的标的以 <span class="mono-inline">status: "screening"</span>、<span class="mono-inline">priority: "mid"</span> 写入候选池，并附上本次 CSV 的 FCF 率与股息率快照。</p>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">09</span> 风险与口径限制</div>
    <div class="card">
      <div class="risk-item" style="display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--border)">
        <span class="tag tag-warn" style="height:fit-content">高</span>
        <div style="font-size:12.5px;color:var(--text2)"><strong>周期股的高 FCF 陷阱：</strong>煤炭、铝、航运的 FCF 率在景气高点可到 20%+，但商品价格回落时 FCF 会快速转负；本报告用 5 年 OCF 波动率与 3 年 FCF 正负做部分过滤，仍不能替代商品价格判断。</div>
      </div>
      <div class="risk-item" style="display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--border)">
        <span class="tag tag-warn" style="height:fit-content">高</span>
        <div style="font-size:12.5px;color:var(--text2)"><strong>营运资金扰动：</strong>FCF = OCF − Capex，单年 OCF 可能因应收/存货/票据贴现大幅波动；本报告同时给年报与 TTM 两套，并要求 3 年 FCF 为正，但仍需看现金流量表附注。</div>
      </div>
      <div class="risk-item" style="display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--border)">
        <span class="tag tag-blue" style="height:fit-content">中</span>
        <div style="font-size:12.5px;color:var(--text2)"><strong>数据滞后与重述：</strong>东财批量数据以最新公告为准，可能存在重述；指数成分日为 2026-11-27，行情为 2026-11-30 盘中，跨日会有小幅偏差。</div>
      </div>
      <div class="risk-item" style="display:flex;gap:12px;padding:10px 0;border-bottom:1px solid var(--border)">
        <span class="tag tag-blue" style="height:fit-content">中</span>
        <div style="font-size:12.5px;color:var(--text2)"><strong>市值口径：</strong>EV 使用总市值（含限售），未做自由流通调整；大市值公司的 FCF 率会被稀释，指数实际加权也偏大盘。</div>
      </div>
      <div class="risk-item" style="display:flex;gap:12px;padding:10px 0">
        <span class="tag tag-green" style="height:fit-content">低</span>
        <div style="font-size:12.5px;color:var(--text2)"><strong>行业分类：</strong>东财行业名与中证一级不完全一致，金融地产剔除用关键词匹配，可能有边缘误杀（如"房地产服务"已覆盖）。</div>
      </div>
    </div>
  </div>

  <div class="section">
    <div class="section-title"><span class="num">10</span> 附录</div>
    <div class="card">
      <div class="card-title">字段定义</div>
      <table>
        <thead><tr><th>字段</th><th>定义</th></tr></thead>
        <tbody>
          <tr><td class="mono">fcf_yield_ttm</td><td>TTM FCF / EV（EV=总市值+2026Q3总负债−2026Q3货币资金）</td></tr>
          <tr><td class="mono">fcf_yield25</td><td>2025 年 FCF / EV（EV=总市值+2025年末总负债−货币资金）</td></tr>
          <tr><td class="mono">ocf_np25</td><td>2025 年经营现金流 / 归母净利润</td></tr>
          <tr><td class="mono">ocf_cv</td><td>2021–2025 年 OCF 标准差 / 均值（越低越稳）</td></tr>
          <tr><td class="mono">payout_3y</td><td>2023–2025 年派息率均值（每股派息/每股收益）</td></tr>
          <tr><td class="mono">score</td><td>现金创造力 35 + 现金回报 30 + 经营稳定性 25 + 资产质量 10（百分位加权）</td></tr>
        </tbody>
      </table>
    </div>
    <div class="card">
      <div class="card-title">输出文件</div>
      <p class="source-list">
        <span class="mono-inline">现金流选股研究/data/cashflow_panel_20261130.csv</span>：全 A 5931 只全字段面板<br>
        <span class="mono-inline">cashflow_index50_fy_20261130.csv</span>：指数复刻 50 只（2025 年报）<br>
        <span class="mono-inline">cashflow_index50_ttm_20261130.csv</span>：指数复刻 50 只（TTM）<br>
        <span class="mono-inline">cashflow_watchlist_20261130.csv</span>：扩展观察池 Top30<br>
        <span class="mono-inline">scripts/screen_cashflow.py</span>：取数 + 计算 + 打分 + 导出<br>
        <span class="mono-inline">scripts/build_report.py</span>：由 CSV 生成本报告
      </p>
    </div>
    <div class="card">
      <div class="card-title">来源</div>
      <p class="source-list">
        中证指数有限公司《中证800自由现金流指数编制方案》（932368，2024-12，V1.0）<br>
        鑫元/广发/富国/万家 中证800自由现金流指数基金招募说明书（指数编制方法转引）<br>
        东方财富行情与财报批量接口、akshare 1.18.88<br>
        本报告全部指标为自行计算，不构成投资建议；数据快照：{now}
      </p>
    </div>
  </div>

</div>

<div class="report-footer">
  <div>自由现金流选股 · 参照中证800自由现金流指数（932368）</div>
  <div style="color:var(--accent)">生成时间：{now}</div>
  <div>Stock-Research / 现金流选股研究</div>
</div>

<script>
new Chart(document.getElementById('funnelChart'), {{
  type: 'bar',
  data: {{
    labels: {json.dumps(funnel_labels, ensure_ascii=False)},
    datasets: [{{ label: '剩余数量', data: {json.dumps(funnel_values)},
      backgroundColor: ['#c9c2b8','#b9d8b4','#9ccb93','#78b56c','#4a8f40','#2d5a27'],
      borderRadius: 4 }}]
  }},
  options: {{ indexAxis: 'y', responsive: true, maintainAspectRatio: false,
    plugins: {{ legend: {{ display: false }},
      tooltip: {{ callbacks: {{ label: c => c.parsed.x + ' 只' }} }} }},
    scales: {{ x: {{ grid: {{ color: '#e2ddd6' }}, ticks: {{ font: {{ family: 'IBM Plex Mono', size: 10 }} }} }},
      y: {{ grid: {{ display: false }}, ticks: {{ font: {{ size: 10 }} }} }} }} }}
}});

new Chart(document.getElementById('industryChart'), {{
  type: 'bar',
  data: {{ labels: {json.dumps(industry_labels, ensure_ascii=False)},
    datasets: [{{ data: {json.dumps(industry_values)}, backgroundColor: '#4a8f40', borderRadius: 4 }}] }},
  options: {{ indexAxis: 'y', responsive: true, maintainAspectRatio: false,
    plugins: {{ legend: {{ display: false }} }},
    scales: {{ x: {{ grid: {{ color: '#e2ddd6' }}, ticks: {{ precision: 0, font: {{ family: 'IBM Plex Mono', size: 10 }} }} }},
      y: {{ grid: {{ display: false }}, ticks: {{ font: {{ size: 10 }} }} }} }} }}
}});

const sc = {json.dumps(scatter, ensure_ascii=False)};
new Chart(document.getElementById('scatterChart'), {{
  type: 'bubble',
  data: {{ datasets: [
    {{ label: '非周期', data: sc.filter(d => !d.c), backgroundColor: 'rgba(74,143,64,0.55)' }},
    {{ label: '周期', data: sc.filter(d => d.c), backgroundColor: 'rgba(201,168,76,0.6)' }}
  ] }},
  options: {{ responsive: true, maintainAspectRatio: false,
    plugins: {{ legend: {{ position: 'top', labels: {{ font: {{ size: 10 }}, boxWidth: 10 }} }},
      tooltip: {{ callbacks: {{ label: c => c.raw.n + '：FCF率 ' + c.raw.x + '% / 股息率 ' + c.raw.y + '%' }} }} }},
    scales: {{
      x: {{ title: {{ display: true, text: 'TTM FCF 率（%）', font: {{ size: 10 }} }},
        grid: {{ color: '#e2ddd6' }}, ticks: {{ font: {{ family: 'IBM Plex Mono', size: 10 }} }} }},
      y: {{ title: {{ display: true, text: '股息率（%）', font: {{ size: 10 }} }},
        grid: {{ color: '#e2ddd6' }}, ticks: {{ font: {{ family: 'IBM Plex Mono', size: 10 }} }} }} }} }}
}});
</script>
</body>
</html>
"""

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print("saved", OUT, len(html))
