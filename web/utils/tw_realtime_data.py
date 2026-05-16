"""
台股即時行情工具 — 盤中使用 mis.twse.com.tw，盤後使用 openapi.twse.com.tw
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path
from statistics import median
from typing import Any

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "twse_openapi"

_MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={}"

_INDEX_SYMBOLS = "tse_t00.tw|otc_o00.tw"

_OPEN = time(9, 0)
_CLOSE = time(13, 30)

INDUSTRY_CODE_MAP = {
    "1": "水泥工業", "2": "食品工業", "3": "塑膠工業", "4": "紡織纖維",
    "5": "電機機械", "6": "電器電纜", "8": "玻璃陶瓷", "9": "造紙工業",
    "10": "鋼鐵工業", "11": "橡膠工業", "12": "汽車工業", "14": "建材營造",
    "15": "航運業", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨",
    "19": "綜合", "20": "其他", "21": "化學工業", "22": "生技醫療",
    "23": "油電燃氣", "24": "半導體業", "25": "電腦及週邊設備業", "26": "光電業",
    "27": "通信網路業", "28": "電子零組件業", "29": "電子通路業", "30": "資訊服務業",
    "31": "其他電子業", "32": "文化創意業", "33": "農業科技業", "34": "電子商務",
    "35": "綠能環保", "36": "數位雲端", "37": "運動休閒", "38": "居家生活",
    "80": "管理股票",
}


def is_trading_hours() -> tuple[bool, str]:
    """回傳 (是否盤中, 狀態說明)"""
    import zoneinfo
    tz = zoneinfo.ZoneInfo("Asia/Taipei")
    now = datetime.now(tz)
    if now.weekday() >= 5:
        return False, f"休市（{['週一','週二','週三','週四','週五','週六','週日'][now.weekday()]}）"
    t = now.time()
    if _OPEN <= t <= _CLOSE:
        return True, f"盤中  {now.strftime('%H:%M:%S')}"
    if t < _OPEN:
        return False, f"開盤前  {now.strftime('%H:%M:%S')}"
    return False, f"盤後  {now.strftime('%H:%M:%S')}"


def _fetch_mis(symbols: str) -> list[dict]:
    url = _MIS_URL.format(urllib.parse.quote(symbols, safe="|_"))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read()).get("msgArray", [])
    except Exception:
        return []


def _safe_float(v: Any) -> float | None:
    try:
        f = float(str(v).replace(",", ""))
        return f if f != 0 else None
    except Exception:
        return None


def _parse_row(r: dict) -> dict:
    y = _safe_float(r.get("y"))
    z = _safe_float(r.get("z"))
    chg = (z - y) if (z is not None and y is not None) else None
    chg_pct = round(chg / y * 100, 2) if (chg is not None and y) else None
    return {
        "code": r.get("c", ""),
        "name": r.get("n", ""),
        "market": r.get("ex", ""),
        "price": z,
        "prev_close": y,
        "change": round(chg, 2) if chg is not None else None,
        "change_pct": chg_pct,
        "high": _safe_float(r.get("h")),
        "low": _safe_float(r.get("l")),
        "open": _safe_float(r.get("o")),
        "time": r.get("t", ""),
        "ask1": (_safe_float(r.get("a", "").split("_")[0]) if r.get("a") else None),
        "bid1": (_safe_float(r.get("b", "").split("_")[0]) if r.get("b") else None),
        "volume": _safe_float(r.get("v")),  # 累積成交量（張）
    }


def fetch_realtime_indices() -> dict:
    rows = _fetch_mis(_INDEX_SYMBOLS)
    result = {}
    for r in rows:
        key = "weighted" if r.get("ex") == "tse" else "otc"
        y = _safe_float(r.get("y"))
        z = _safe_float(r.get("z"))
        chg = (z - y) if (z is not None and y is not None) else None
        chg_pct = round(chg / y * 100, 2) if (chg is not None and y) else None
        result[key] = {
            "name": r.get("n", ""),
            "price": z,
            "prev_close": y,
            "change": round(chg, 2) if chg is not None else None,
            "change_pct": chg_pct,
            "high": _safe_float(r.get("h")),
            "low": _safe_float(r.get("l")),
            "open": _safe_float(r.get("o")),
            "time": r.get("t", ""),
        }
    return result


def fetch_realtime_stocks(symbols: list[str], market: str = "tse") -> list[dict]:
    """一次批次抓取同市場股票"""
    if not symbols:
        return []
    ex_ch = "|".join(f"{market}_{s}.tw" for s in symbols)
    return [_parse_row(r) for r in _fetch_mis(ex_ch)]


def fetch_realtime_quotes(entries: list[tuple[str, str]], chunk_size: int = 120) -> list[dict]:
    """跨市場批次抓取即時報價。entries = [(market, code), ...]"""
    if not entries:
        return []

    quotes: list[dict] = []
    for i in range(0, len(entries), chunk_size):
        chunk = entries[i:i + chunk_size]
        ex_ch = "|".join(f"{market}_{code}.tw" for market, code in chunk)
        quotes.extend(_parse_row(r) for r in _fetch_mis(ex_ch))
    return quotes


def get_top_stock_codes(n: int = 150) -> list[str]:
    """從本地最新 stock_day_all 取成交量前 n 名（純數字代號）"""
    folder = DATA_ROOT / "stock_day_all"
    files = sorted(folder.glob("*.json"))
    if not files:
        return []
    try:
        data = json.loads(files[-1].read_text())
    except Exception:
        return []

    def safe_int(v):
        try:
            return int(str(v).replace(",", ""))
        except Exception:
            return 0

    ranked = sorted(data, key=lambda x: safe_int(x.get("TradeVolume", 0)), reverse=True)
    return [s["Code"] for s in ranked if str(s.get("Code", "")).isdigit()][:n]


def get_company_industry_map() -> dict[str, str]:
    """回傳 {股票代號: 產業名稱}，從 company_basic 讀取"""
    folder = DATA_ROOT / "company_basic"
    files = sorted(folder.glob("*.json"))
    if not files:
        return {}
    try:
        data = json.loads(files[-1].read_text())
    except Exception:
        return {}
    result = {}
    for row in data:
        code = str(row.get("公司代號", "")).strip()
        raw_ind = str(row.get("產業別", "")).strip().lstrip("0") or "0"
        industry = INDUSTRY_CODE_MAP.get(raw_ind, "其他")
        result[code] = industry
    return result


def get_realtime_universe(limit: int | None = None) -> list[tuple[str, str, str]]:
    """回傳可即時查詢的股票 universe：[(market, code, industry), ...]"""
    folder = DATA_ROOT / "company_basic"
    files = sorted(folder.glob("*.json"))
    if not files:
        return []
    try:
        data = json.loads(files[-1].read_text())
    except Exception:
        return []

    universe: list[tuple[str, str, str]] = []
    for row in data:
        code = str(row.get("公司代號", "")).strip()
        if not (code.isdigit() and len(code) == 4):
            continue

        market_raw = str(row.get("市場別", "")).strip()
        if "上市" in market_raw:
            market = "tse"
        elif "上櫃" in market_raw:
            market = "otc"
        elif market_raw == "":
            # t187ap03_L 上市端點無市場別欄位，預設 tse
            market = "tse"
        else:
            continue

        raw_ind = str(row.get("產業別", "")).strip().lstrip("0") or "0"
        industry = INDUSTRY_CODE_MAP.get(raw_ind, "其他")
        universe.append((market, code, industry))

    if limit:
        return universe[:limit]
    return universe


def _get_otc_codes() -> list[str]:
    """從 TPEX openapi 取得上櫃 4 位數股票代號"""
    try:
        req = urllib.request.Request(
            "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read())
        return [d["SecuritiesCompanyCode"] for d in data
                if str(d.get("SecuritiesCompanyCode", "")).isdigit()
                and len(str(d.get("SecuritiesCompanyCode", ""))) == 4]
    except Exception:
        return []


def _resolve_pct(q: dict) -> float | None:
    """從 quote 取漲跌幅；無成交時用 bid vs prev_close 估算。"""
    pct = q.get("change_pct")
    if pct is not None:
        return pct
    bid  = q.get("bid1")
    prev = q.get("prev_close")
    if bid is None or prev is None or prev == 0:
        return None
    diff = bid - prev
    if diff > 0.001:
        return round(diff / prev * 100, 2)
    if diff < -0.001:
        return round(diff / prev * 100, 2)
    return 0.0


def _fetch_all_quotes() -> list[dict]:
    """取上市＋上櫃全市場即時報價"""
    tse_universe = get_realtime_universe()
    otc_codes    = _get_otc_codes()
    entries = [(m, c) for m, c, _ in tse_universe] + [("otc", c) for c in otc_codes]
    return fetch_realtime_quotes(entries)


def fetch_realtime_breadth() -> dict:
    """回傳全市場漲跌家數 {up, down, flat, total}"""
    quotes = _fetch_all_quotes()
    up = down = flat = 0
    for q in quotes:
        pct = _resolve_pct(q)
        if pct is None:
            continue
        if pct > 0:
            up += 1
        elif pct < 0:
            down += 1
        else:
            flat += 1
    return {"up": up, "down": down, "flat": flat, "total": up + down + flat}


def fetch_realtime_distribution() -> dict:
    """漲跌幅分布柱狀圖資料
    回傳 {buckets: [label, count, color], up: int, down: int, flat: int, total: int}
    """
    BUCKETS = [
        (5,   None,  ">5%",    "#7F1D1D"),
        (3,   5,     "3~5%",   "#B91C1C"),
        (2,   3,     "2~3%",   "#DC2626"),
        (1,   2,     "1~2%",   "#EF4444"),
        (0,   1,     "0~1%",   "#FCA5A5"),
        (0,   0,     "0",      "#9CA3AF"),
        (-1,  0,     "0~-1%",  "#86EFAC"),
        (-2,  -1,    "-1~-2%", "#22C55E"),
        (-3,  -2,    "-2~-3%", "#16A34A"),
        (-5,  -3,    "-3~-5%", "#15803D"),
        (None,-5,    "<-5%",   "#14532D"),
    ]
    quotes  = _fetch_all_quotes()
    counts  = {label: 0 for _, _, label, _ in BUCKETS}
    up = down = flat = 0

    for q in quotes:
        pct = _resolve_pct(q)
        if pct is None:
            continue
        if   pct  > 5:   counts[">5%"]    += 1
        elif pct  > 3:   counts["3~5%"]   += 1
        elif pct  > 2:   counts["2~3%"]   += 1
        elif pct  > 1:   counts["1~2%"]   += 1
        elif pct  > 0:   counts["0~1%"]   += 1
        elif pct == 0:   counts["0"]      += 1
        elif pct >= -1:  counts["0~-1%"]  += 1
        elif pct >= -2:  counts["-1~-2%"] += 1
        elif pct >= -3:  counts["-2~-3%"] += 1
        elif pct >= -5:  counts["-3~-5%"] += 1
        else:            counts["<-5%"]   += 1
        if pct > 0:   up += 1
        elif pct < 0: down += 1
        else:         flat += 1

    buckets = [(label, counts[label], color) for _, _, label, color in BUCKETS]
    return {"buckets": buckets, "up": up, "down": down, "flat": flat, "total": up + down + flat}


def fetch_realtime_top_gainers(n: int = 20) -> list[dict]:
    """即時漲幅前 n 名（上市＋上櫃全市場四位數股票）"""
    universe = get_realtime_universe()
    quotes = fetch_realtime_quotes([(market, code) for market, code, _ in universe])
    quote_map = {q.get("code"): q for q in quotes if q.get("code")}

    ranked: list[dict] = []
    for market, code, _ in universe:
        q = quote_map.get(code)
        if not q:
            continue
        pct = q.get("change_pct")
        price = q.get("price")
        if pct is None or price is None or price <= 0:
            continue
        if abs(pct) > 11.5:
            continue
        ranked.append(q)

    return sorted(ranked, key=lambda s: (s.get("change_pct") or -999, s.get("change") or -999), reverse=True)[:n]


def fetch_realtime_heatmap(sample: int = 150) -> list[dict]:
    """
    即時產業熱力圖（格式與 load_market_heatmap 相容）
    sample: 回傳的族群數量上限
    """
    universe = get_realtime_universe()
    quotes = fetch_realtime_quotes([(market, code) for market, code, _ in universe])
    industry_map = {code: industry for _, code, industry in universe}

    groups: dict[str, dict[str, Any]] = defaultdict(lambda: {"pcts": [], "members": [], "trade_value": 0.0})
    for s in quotes:
        pct = s.get("change_pct")
        if pct is None or abs(pct) > 11.5:
            continue
        ind = industry_map.get(s["code"], "其他")
        groups[ind]["pcts"].append(pct)
        groups[ind]["members"].append(s)
        vol = s.get("volume") or 0
        price = s.get("price") or 0
        groups[ind]["trade_value"] += vol * price * 1000  # 張 × 股價 × 1000股/張

    result = []
    for ind, payload in groups.items():
        pcts = payload["pcts"]
        if not pcts:
            continue
        count = len(pcts)
        if count < 2:
            continue
        med = float(median(pcts))
        avg = sum(pcts) / count
        up = sum(1 for p in pcts if p > 0)
        down = sum(1 for p in pcts if p < 0)
        flat = count - up - down
        tv = payload["trade_value"]
        import math as _math
        score = abs(med) * 0.55 + abs(avg) * 0.25 + min(count / 8, 1.5) + _math.log10((tv or 1) / 100_000_000 + 1) * 0.8
        result.append({
            "industry": ind,
            "avg_change": round(avg, 2),
            "median_change": round(med, 2),
            "up_count": up,
            "down_count": down,
            "flat_count": flat,
            "count": count,
            "up_ratio": round(up / count * 100, 1),
            "total_trade_value": tv,
            "heat_score": round(score, 2),
            "top_gainers": sorted(payload["members"], key=lambda item: item.get("change_pct") or -999, reverse=True)[:5],
            "top_losers": sorted(payload["members"], key=lambda item: item.get("change_pct") or 999)[:5],
            "top_value": [],
        })

    ranked = sorted(result, key=lambda x: (x.get("heat_score", 0), x.get("count", 0)), reverse=True)
    if sample and sample > 0:
        return ranked[: min(sample, 18)]
    return ranked
