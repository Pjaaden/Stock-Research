#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自由现金流选股器（参照中证800自由现金流指数 932368 编制口径）

指数口径（来源：中证指数有限公司 932368 编制方案 / 基金招募说明书）：
  样本空间：中证800指数样本
  剔除：中证一级行业中的金融、房地产
  条件1：自由现金流 > 0 且 企业价值 > 0
         自由现金流 = 过去一年经营活动现金流量净额 − 过去一年购建固定资产、无形资产和其他长期资产支付的现金
         企业价值   = 总市值 + 总负债 − 货币资金
  条件2：连续 5 年经营活动现金流量净额为正
  条件3：盈利质量 =(过去一年经营活动现金流量净额 − 过去一年营业利润)/ 总资产，排名位于样本空间前 80%
  选样：按自由现金流率（自由现金流/企业价值）从高到低取前 50
  加权：自由现金流加权，单只权重上限 10%

本脚本在指数口径之外，增加“扩展观察池”：
  全 A（剔除 ST、金融地产、上市不足 5 年）→ 同一套现金流门槛 + 现金回报/经营稳定性打分 → Top N

数据源（免费）：
  行情：东方财富 push2 行情快照（总市值/PE/PB/行业）
  财报：东方财富 datacenter RPT_DMSK_FN_BALANCE / RPT_DMSK_FN_INCOME / RPT_DMSK_FN_CASHFLOW
  分红：akshare stock_fhps_em（东方财富分红送配）
  指数成分：akshare index_stock_cons_csindex（中证指数）

用法：
  python3 screen_cashflow.py --mode all --top 30 --refresh
  python3 screen_cashflow.py --mode csi800 --top 50
"""

import argparse
import os
import pickle
import re
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd
import requests

try:
    import akshare as ak
except Exception:  # pragma: no cover
    ak = None

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE, "data")
CACHE_DIR = os.path.expanduser("~/.cache/trae_cashflow")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}
DATACENTER = "https://datacenter-web.eastmoney.com/api/data/v1/get"
PUSH2 = "https://push2.eastmoney.com/api/qt/clist/get"

# 报告期
FY = ["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]
Q3 = "2026-09-30"
Q3_PREV = "2025-09-30"
LATEST_BS = Q3
FY_BS = "2025-12-31"

FIN_REALESTATE_KW = ["银行", "保险", "证券", "多元金融", "房地产"]


# ---------------------------------------------------------------- 工具
def _cache_path(key):
    safe = re.sub(r"[^0-9A-Za-z_\-]", "_", key)
    return os.path.join(CACHE_DIR, safe + ".pkl")


def cached(key, fn, refresh=False):
    path = _cache_path(key)
    if not refresh and os.path.exists(path):
        with open(path, "rb") as f:
            return pickle.load(f)
    obj = fn()
    with open(path, "wb") as f:
        pickle.dump(obj, f)
    return obj


def http_json(url, params, retries=4, timeout=30):
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=HDR, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"request failed after {retries}: {last}")


# ---------------------------------------------------------------- 行情
def fetch_quotes():
    """全 A 行情快照：代码、名称、现价、总市值、流通市值、PE、PB、行业。"""
    rows, page = [], 1
    while True:
        params = {
            "pn": page, "pz": 100, "po": 1, "np": 1, "fltt": 2, "invt": 2,
            "fid": "f12",
            "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048",
            "fields": "f12,f14,f2,f20,f21,f9,f23,f100",
        }
        j = http_json(PUSH2, params)
        data = j.get("data") or {}
        diff = data.get("diff") or []
        if not diff:
            break
        rows.extend(diff)
        total = data.get("total", 0)
        if len(rows) >= total:
            break
        page += 1
        time.sleep(0.12)
    df = pd.DataFrame(rows).rename(columns={
        "f12": "code", "f14": "name", "f2": "price", "f20": "mcap",
        "f21": "float_mcap", "f9": "pe", "f23": "pb", "f100": "industry",
    })
    for c in ["price", "mcap", "float_mcap", "pe", "pb"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("code")


# ---------------------------------------------------------------- 财报（东财 datacenter 批量）
def _bulk(report_name, report_date):
    rows, page = [], 1
    while True:
        params = {
            "sortColumns": "NOTICE_DATE,SECURITY_CODE",
            "sortTypes": "-1,-1",
            "pageSize": 500,
            "pageNumber": page,
            "reportName": report_name,
            "columns": "ALL",
            "filter": f'(REPORT_DATE=\'{report_date}\')',
        }
        j = http_json(DATACENTER, params)
        result = j.get("result") or {}
        data = result.get("data") or []
        if not data:
            break
        rows.extend(data)
        pages = result.get("pages", 1)
        if page >= pages:
            break
        page += 1
        time.sleep(0.1)
    return pd.DataFrame(rows)


def fetch_cashflow(report_date):
    df = _bulk("RPT_DMSK_FN_CASHFLOW", report_date)
    keep = ["SECURITY_CODE", "SECURITY_NAME_ABBR", "INDUSTRY_NAME",
            "NETCASH_OPERATE", "CONSTRUCT_LONG_ASSET", "NOTICE_DATE"]
    df = df[[c for c in keep if c in df.columns]].copy()
    df = df.rename(columns={
        "SECURITY_CODE": "code", "SECURITY_NAME_ABBR": "name_cf",
        "INDUSTRY_NAME": "industry_cf", "NETCASH_OPERATE": "ocf",
        "CONSTRUCT_LONG_ASSET": "capex",
    })
    for c in ["ocf", "capex"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("code")


def fetch_balance(report_date):
    df = _bulk("RPT_DMSK_FN_BALANCE", report_date)
    keep = ["SECURITY_CODE", "SECURITY_NAME_ABBR", "INDUSTRY_NAME",
            "TOTAL_ASSETS", "TOTAL_LIABILITIES", "MONETARYFUNDS",
            "DEBT_ASSET_RATIO", "NOTICE_DATE"]
    df = df[[c for c in keep if c in df.columns]].copy()
    df = df.rename(columns={
        "SECURITY_CODE": "code", "SECURITY_NAME_ABBR": "name_bs",
        "INDUSTRY_NAME": "industry_bs", "TOTAL_ASSETS": "assets",
        "TOTAL_LIABILITIES": "liab", "MONETARYFUNDS": "cash",
        "DEBT_ASSET_RATIO": "debt_ratio",
    })
    for c in ["assets", "liab", "cash", "debt_ratio"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("code")


def fetch_income(report_date):
    df = _bulk("RPT_DMSK_FN_INCOME", report_date)
    keep = ["SECURITY_CODE", "SECURITY_NAME_ABBR", "INDUSTRY_NAME",
            "TOTAL_OPERATE_INCOME", "OPERATE_PROFIT", "PARENT_NETPROFIT", "NOTICE_DATE"]
    df = df[[c for c in keep if c in df.columns]].copy()
    df = df.rename(columns={
        "SECURITY_CODE": "code", "SECURITY_NAME_ABBR": "name_is",
        "INDUSTRY_NAME": "industry_is", "TOTAL_OPERATE_INCOME": "revenue",
        "OPERATE_PROFIT": "op_profit", "PARENT_NETPROFIT": "np",
    })
    for c in ["revenue", "op_profit", "np"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.drop_duplicates("code")


# ---------------------------------------------------------------- 分红
def fetch_dividends():
    """2023-2025 年度分红：每10股派息 → DPS、派息率。"""
    frames = []
    for year in ["2023", "2024", "2025"]:
        if ak is None:
            raise RuntimeError("akshare 未安装")
        df = ak.stock_fhps_em(date=f"{year}1231")
        df = df.copy()
        df["年报年度"] = year
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["code"] = df["代码"].astype(str).str.zfill(6)
    for c in ["现金分红-现金分红比例", "每股收益"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dps"] = df["现金分红-现金分红比例"].fillna(0) / 10.0
    df["payout"] = np.where(df["每股收益"] > 0, df["dps"] / df["每股收益"], np.nan)
    # 同一年度可能多行（中期+年度），按年度求和后重算派息率
    g = df.groupby(["code", "年报年度"], as_index=False).agg(
        dps=("dps", "sum"), eps=("每股收益", "max"))
    g["payout"] = np.where(g["eps"] > 0, g["dps"] / g["eps"], np.nan)
    return g


# ---------------------------------------------------------------- 指数成分
def fetch_index_cons(index_code):
    if ak is None:
        raise RuntimeError("akshare 未安装")
    df = ak.index_stock_cons_csindex(symbol=index_code)
    df = df.copy()
    df["code"] = df["成分券代码"].astype(str).str.zfill(6)
    return df[["code", "成分券名称", "日期"]].rename(columns={"成分券名称": "index_name"})


# ---------------------------------------------------------------- 计算与筛选
def build_panel(refresh=False):
    print("[1/5] 行情快照 ...")
    quotes = cached("quotes", fetch_quotes, refresh)
    print(f"      全A {len(quotes)} 只")

    print("[2/5] 现金流量表（2021-2025 年报 + 2025Q3/2026Q3）...")
    cf = {}
    for d in FY:
        cf[d] = cached(f"cf_{d}", lambda d=d: fetch_cashflow(d), refresh)
    cf[Q3] = cached(f"cf_{Q3}", lambda: fetch_cashflow(Q3), refresh)
    cf[Q3_PREV] = cached(f"cf_{Q3_PREV}", lambda: fetch_cashflow(Q3_PREV), refresh)

    print("[3/5] 资产负债表（2025 年报 + 2026Q3）...")
    bs_fy = cached(f"bs_{FY_BS}", lambda: fetch_balance(FY_BS), refresh)
    bs_latest = cached(f"bs_{LATEST_BS}", lambda: fetch_balance(LATEST_BS), refresh)

    print("[4/5] 利润表（2025 年报 + 2026Q3）...")
    is_fy = cached(f"is_{FY_BS}", lambda: fetch_income(FY_BS), refresh)
    is_latest = cached(f"is_{LATEST_BS}", lambda: fetch_income(LATEST_BS), refresh)

    print("[5/5] 分红与指数成分 ...")
    div = cached("div_2023_2025", fetch_dividends, refresh)
    csi800 = cached("cons_000906", lambda: fetch_index_cons("000906"), refresh)
    idx_cf = cached("cons_932368", lambda: fetch_index_cons("932368"), refresh)

    # 合并
    df = quotes.copy()
    df["industry"] = df["industry"].fillna("")
    df = df.merge(bs_fy[["code", "assets", "liab", "cash", "debt_ratio"]], on="code", how="left")
    df = df.merge(bs_latest[["code", "assets", "liab", "cash", "debt_ratio"]],
                  on="code", how="left", suffixes=("_fy", "_q3"))
    df = df.merge(is_fy[["code", "op_profit", "np", "revenue"]], on="code", how="left")
    df = df.merge(is_latest[["code", "op_profit", "np", "revenue"]],
                  on="code", how="left", suffixes=("_fy", "_q3"))

    for i, d in enumerate(FY):
        df = df.merge(cf[d][["code", "ocf", "capex"]].rename(
            columns={"ocf": f"ocf_{2021+i}", "capex": f"capex_{2021+i}"}), on="code", how="left")
    df = df.merge(cf[Q3][["code", "ocf", "capex"]].rename(
        columns={"ocf": "ocf_q3", "capex": "capex_q3"}), on="code", how="left")
    df = df.merge(cf[Q3_PREV][["code", "ocf", "capex"]].rename(
        columns={"ocf": "ocf_q3_prev", "capex": "capex_q3_prev"}), on="code", how="left")

    # 分红
    d25 = div[div["年报年度"] == "2025"][["code", "dps", "payout"]].rename(
        columns={"dps": "dps25", "payout": "payout25"})
    d24 = div[div["年报年度"] == "2024"][["code", "dps", "payout"]].rename(
        columns={"dps": "dps24", "payout": "payout24"})
    d23 = div[div["年报年度"] == "2023"][["code", "dps", "payout"]].rename(
        columns={"dps": "dps23", "payout": "payout23"})
    df = df.merge(d25, on="code", how="left").merge(d24, on="code", how="left").merge(d23, on="code", how="left")
    df["payout_3y"] = df[["payout23", "payout24", "payout25"]].mean(axis=1, skipna=True)
    df["div_years"] = (df[["dps23", "dps24", "dps25"]].fillna(0) > 0).sum(axis=1)

    # 派生指标
    df["fcf25"] = df["ocf_2025"] - df["capex_2025"]
    df["ev25"] = df["mcap"] + df["liab_fy"] - df["cash_fy"]
    df["fcf_yield25"] = np.where(df["ev25"] > 0, df["fcf25"] / df["ev25"], np.nan)

    df["fcf23"] = df["ocf_2023"] - df["capex_2023"]
    df["fcf24"] = df["ocf_2024"] - df["capex_2024"]
    df["fcf_pos_3y"] = (df[["fcf23", "fcf24", "fcf25"]] > 0).all(axis=1)

    df["ocf_ttm"] = df["ocf_2025"] + df["ocf_q3"] - df["ocf_q3_prev"]
    df["capex_ttm"] = df["capex_2025"] + df["capex_q3"] - df["capex_q3_prev"]
    df["fcf_ttm"] = df["ocf_ttm"] - df["capex_ttm"]
    df["ev_latest"] = df["mcap"] + df["liab_q3"] - df["cash_q3"]
    df["fcf_yield_ttm"] = np.where(df["ev_latest"] > 0, df["fcf_ttm"] / df["ev_latest"], np.nan)
    df["fcf_ocf"] = np.where(df["ocf_ttm"] > 0, df["fcf_ttm"] / df["ocf_ttm"], np.nan)

    df["ocf_pos_5y"] = (df[[f"ocf_{y}" for y in range(2021, 2026)]] > 0).all(axis=1)
    df["profit_quality"] = np.where(df["assets_fy"] > 0,
                                    (df["ocf_2025"] - df["op_profit_fy"]) / df["assets_fy"], np.nan)
    df["pq_rank"] = df["profit_quality"].rank(pct=True)

    np_ = df["np_fy"].replace(0, np.nan)
    df["ocf_np25"] = df["ocf_2025"] / np_
    df["roa"] = np.where(df["assets_fy"] > 0, df["np_fy"] / df["assets_fy"], np.nan)
    ocf_cols = [f"ocf_{y}" for y in range(2021, 2026)]
    df["ocf_cv"] = df[ocf_cols].std(axis=1) / df[ocf_cols].mean(axis=1).abs()
    df["div_yield"] = np.where(df["price"] > 0, df["dps25"].fillna(0) / df["price"], np.nan)
    df["cash_ratio"] = np.where(df["assets_fy"] > 0, df["cash_fy"] / df["assets_fy"], np.nan)

    df["is_fin_re"] = df["industry"].apply(
        lambda x: any(k in str(x) for k in FIN_REALESTATE_KW))
    df["is_st"] = df["name"].str.contains("ST|退", na=False)
    df["is_csi800"] = df["code"].isin(set(csi800["code"]))
    df["is_index_cf"] = df["code"].isin(set(idx_cf["code"]))

    return df, csi800, idx_cf


def percentile_score(s):
    return s.rank(pct=True) * 100


CYCLE_KW = ["煤炭", "航运港口", "水泥", "钢铁", "特钢", "冶钢", "有色", "工业金属",
            "小金属", "贵金属", "能源金属", "化学原料", "化学制品", "化学纤维",
            "光伏设备", "农牧饲渔", "石油行业", "燃气", "玻璃玻纤", "工程建设"]

COVERED = {
    "600007": "中国国贸", "601058": "赛轮集团", "002884": "凌霄泵业",
    "002154": "报喜鸟", "600814": "杭州解百", "601156": "东航物流",
}


def add_scores(df):
    out = df.copy()
    out["s_fcf"] = percentile_score(out["fcf_yield_ttm"])
    out["s_fcf_ocf"] = percentile_score(out["fcf_ocf"].clip(0, 1))
    out["s_div"] = percentile_score(out["div_yield"].fillna(0))
    out["s_payout"] = percentile_score(out["payout_3y"].fillna(0).clip(0, 1.5))
    out["s_divyears"] = percentile_score(out["div_years"].fillna(0))
    out["s_ocf_np"] = percentile_score(out["ocf_np25"].clip(0, 3))
    out["s_stable"] = percentile_score((-out["ocf_cv"]).clip(-5, 0))
    out["s_debt"] = percentile_score((-out["debt_ratio_fy"]).clip(-120, 0))
    out["s_cash"] = percentile_score(out["cash_ratio"].clip(0, 0.8))
    out["score"] = (
        out["s_fcf"] * 0.25 + out["s_fcf_ocf"] * 0.10 +
        out["s_div"] * 0.15 + out["s_payout"] * 0.10 + out["s_divyears"] * 0.05 +
        out["s_stable"] * 0.15 + out["s_ocf_np"] * 0.10 +
        out["s_debt"] * 0.07 + out["s_cash"] * 0.03
    )
    return out


def screen_index(df):
    """严格复刻 932368（2025 年报口径）。"""
    x = df[df["is_csi800"] & ~df["is_fin_re"]].copy()
    x["pq"] = x["profit_quality"].rank(pct=True)
    x = x[(x["fcf25"] > 0) & (x["ev25"] > 0) & x["ocf_pos_5y"] & (x["pq"] >= 0.20)]
    x = x.sort_values("fcf_yield25", ascending=False)
    return x.head(50).copy()


def screen_index_ttm(df):
    """TTM 口径变体，用于验证指数最新成分。"""
    x = df[df["is_csi800"] & ~df["is_fin_re"]].copy()
    x["pq"] = x["profit_quality"].rank(pct=True)
    x = x[(x["fcf_ttm"] > 0) & (x["ev_latest"] > 0) & x["ocf_pos_5y"] & (x["pq"] >= 0.20)]
    x = x.sort_values("fcf_yield_ttm", ascending=False)
    return x.head(50).copy()


def screen_watchlist(df, top=30):
    """扩展观察池：全 A，现金流门槛 + 综合打分。"""
    x = df[~df["is_st"] & ~df["is_fin_re"]].copy()
    x["pq"] = x["profit_quality"].rank(pct=True)
    x = x[
        (x["mcap"] >= 5e9) &
        (x["fcf_ttm"] > 0) & (x["fcf25"] > 0) & x["fcf_pos_3y"] &
        x["ocf_pos_5y"] &
        (x["fcf_yield_ttm"] >= 0.03) &
        (x["debt_ratio_fy"] <= 65) &
        (x["ocf_np25"] >= 0.6) & (x["ocf_np25"] <= 3.0) &
        (x["roa"] >= 0.03) &
        (x["ocf_cv"] <= 0.6) &
        (x["fcf_ocf"] >= 0.2) & (x["fcf_ocf"] <= 1.0) &
        (x["div_years"] >= 2)
    ]
    x["pq_pass"] = x["pq"] >= 0.20
    x = add_scores(x)
    x["is_cycle"] = x["industry"].apply(lambda s: any(k in str(s) for k in CYCLE_KW))
    x["coverage"] = x["code"].map(COVERED).fillna("")
    x = x.sort_values("score", ascending=False)
    x["tier"] = np.where(x["score"] >= 78, "A", np.where(x["score"] >= 70, "B", "C"))
    return x.head(top).copy()


def save(df, name):
    path = os.path.join(DATA_DIR, name)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"  saved {path} ({len(df)} rows)")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["csi800", "all"], default="all")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d")
    df, csi800, idx_cf = build_panel(args.refresh)
    df = add_scores(df)

    out_full = df[df["is_csi800"] | df["is_index_cf"]].copy() if args.mode == "csi800" else df
    save(out_full, f"cashflow_panel_{stamp}.csv")

    idx50 = screen_index(df)
    idx50_ttm = screen_index_ttm(df)
    save(idx50, f"cashflow_index50_fy_{stamp}.csv")
    save(idx50_ttm, f"cashflow_index50_ttm_{stamp}.csv")

    actual = set(idx_cf["code"])
    ov_fy = len(set(idx50["code"]) & actual)
    ov_ttm = len(set(idx50_ttm["code"]) & actual)
    print(f"\n指数复刻 vs 932368 实际成分：FY2025 重叠 {ov_fy}/50，TTM 重叠 {ov_ttm}/50")

    wl = screen_watchlist(df, args.top)
    cols = ["code", "name", "industry", "mcap", "price", "pe", "pb",
            "fcf25", "fcf_ttm", "fcf_yield25", "fcf_yield_ttm", "fcf_ocf",
            "div_yield", "payout_3y", "div_years", "ocf_np25", "roa",
            "ocf_cv", "debt_ratio_fy", "cash_ratio", "score", "tier",
            "pq_pass", "is_cycle", "is_csi800", "is_index_cf", "coverage"]
    wl_out = wl[cols].copy()
    wl_out["mcap_yi"] = (wl_out["mcap"] / 1e8).round(1)
    wl_out["fcf25_yi"] = (wl_out["fcf25"] / 1e8).round(2)
    wl_out["fcf_ttm_yi"] = (wl_out["fcf_ttm"] / 1e8).round(2)
    wl_out["fcf_yield25"] = (wl_out["fcf_yield25"] * 100).round(2)
    wl_out["fcf_yield_ttm"] = (wl_out["fcf_yield_ttm"] * 100).round(2)
    wl_out["fcf_ocf"] = (wl_out["fcf_ocf"] * 100).round(1)
    wl_out["div_yield"] = (wl_out["div_yield"] * 100).round(2)
    wl_out["payout_3y"] = (wl_out["payout_3y"] * 100).round(1)
    wl_out["ocf_np25"] = wl_out["ocf_np25"].round(2)
    wl_out["roa"] = (wl_out["roa"] * 100).round(1)
    wl_out["ocf_cv"] = wl_out["ocf_cv"].round(2)
    wl_out["debt_ratio_fy"] = wl_out["debt_ratio_fy"].round(1)
    wl_out["cash_ratio"] = (wl_out["cash_ratio"] * 100).round(1)
    wl_out["score"] = wl_out["score"].round(1)
    save(wl_out, f"cashflow_watchlist_{stamp}.csv")

    print("\nTop 15 观察池：")
    print(wl_out.head(15)[["code", "name", "industry", "mcap_yi", "fcf_yield_ttm",
                           "div_yield", "ocf_np25", "score", "tier", "is_cycle",
                           "is_index_cf", "coverage"]].to_string(index=False))
    print("\n数据快照时间：", datetime.now().strftime("%Y-%m-%d %H:%M"))


if __name__ == "__main__":
    main()
