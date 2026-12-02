# 现金流选股研究 · 自由现金流筛选器

> 目的：参照中证800自由现金流指数（932368）的编制口径，用免费数据接口在本地筛选 A 股，为 `data/watchlist.json` 的扩充提供可复核的候选集。
> 首次建立：2026-11-30。

## 一、口径

严格按 932368 编制方案：

1. 样本空间：中证800指数样本。
2. 剔除金融、房地产（中证一级行业）。
3. 自由现金流（FCF）与企业价值（EV）均为正：
   - FCF = 过去一年经营活动现金流量净额 − 过去一年购建固定资产、无形资产和其他长期资产支付的现金
   - EV = 总市值 + 总负债 − 货币资金
4. 连续 5 年经营活动现金流量净额为正。
5. 盈利质量 =（过去一年 OCF − 过去一年营业利润）/ 总资产，排名位于样本空间前 80%。
6. 按 FCF/EV 从高到低取前 50；自由现金流加权，单只权重≤10%；季度调样。

在指数口径之外，脚本另做一版**全 A 扩展观察池**：剔除 ST、金融地产、上市不足 5 年，保留同一套现金流门槛，再叠加现金回报（股息率/派息率/连续分红）、经营稳定性（OCF 波动率/OCF-NP）、资产质量（负债率/现金厚度）打分，输出 Top N。

## 二、快速使用

```bash
# 首次安装（本机 Python 3.9）
pip3 install --user pandas numpy akshare

# 全量刷新（约 8–10 分钟；数据缓存到 ~/.cache/trae_cashflow/）
python3 现金流选股研究/scripts/screen_cashflow.py --mode all --top 30 --refresh

# 用缓存重跑（秒级）
python3 现金流选股研究/scripts/screen_cashflow.py --mode all --top 30

# 重新生成 HTML 报告
python3 现金流选股研究/scripts/build_report.py
```

参数：

- `--mode csi800`：只保存中证800/指数成分相关的面板；`all` 保存全 A 面板（默认）。
- `--top N`：扩展观察池数量（默认 30）。
- `--refresh`：忽略本地缓存，重新抓取全部数据。

## 三、输出文件

| 文件 | 内容 |
|---|---|
| `data/cashflow_panel_YYYYMMDD.csv` | 全 A 面板（行情 + 三表 + 分红 + 派生指标） |
| `data/cashflow_index50_fy_YYYYMMDD.csv` | 指数复刻 50 只（2025 年报口径） |
| `data/cashflow_index50_ttm_YYYYMMDD.csv` | 指数复刻 50 只（TTM 口径） |
| `data/cashflow_watchlist_YYYYMMDD.csv` | 扩展观察池 Top N |
| `YYYYMMDD_*.html` | 当期报告（由 `build_report.py` 生成） |

## 四、数据源

- 行情：东方财富 `push2.eastmoney.com`（总市值、PE、PB、行业）。
- 财报：东方财富 `datacenter-web.eastmoney.com` 批量接口（RPT_DMSK_FN_BALANCE / INCOME / CASHFLOW）。
- 分红：akshare `stock_fhps_em`（2023–2025 年度）。
- 指数成分：akshare `index_stock_cons_csindex`（000906、932368）。

## 五、已知限制

- 盈利质量公式对高利润率、利息收入高的公司不友好（如贵州茅台、凌霄泵业会出现负值），指数实际成分与"从零重排"结果因此存在差异。
- 指数季度调样可能有缓冲区/换手约束（公开方案未披露），复刻结果与实际成分的重叠率约 26–31/50，不能当作正确率。
- 单年 FCF 受营运资金、票据贴现、资本开支周期扰动；周期股高 FCF 率需结合商品价格位置复核。
- 东财批量数据以最新公告为准，可能存在重述；市值使用总市值，未做自由流通调整。
- 本工具只做初筛，不构成投资建议；进入观察池前需回到年报/公告核对。

## 六、更新节奏

- 每季财报后（4 月底 / 8 月 / 10 月底）重跑 `--refresh`，重点看 FCF 率排名变化、OCF/NP 是否跌破 0.6、资本开支是否异常放大。
- 连续两个季度跌出前 50 的标的移出观察池；新进入前 20 且通过 A 级门槛的，进入深度研究队列。
