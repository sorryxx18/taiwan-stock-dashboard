"""FastAPI trading dashboard."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger("dashboard")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(ROOT))

# Load path config from .env / config.py
from config import (  # noqa: E402
    STOCK_DAY_ALL_DIR, T86_DIR, BWIBBU_DIR, MI_INDEX_DIR,
    MONTHLY_REVENUE_DIR, REPORTS_DIR, OPENCLAW_REPORTS_DIR,
)

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

app = FastAPI(title="台股決策工作台")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


# ── Market data helpers ────────────────────────────────────────────────────────

def _get_market_status():
    try:
        from utils.tw_realtime_data import is_trading_hours
        trading, label = is_trading_hours()
        return trading, label
    except Exception:
        return False, "資料載入中"


def _get_indices():
    try:
        from utils.tw_realtime_data import fetch_realtime_indices
        data = fetch_realtime_indices() or {}
        # Returns dict {weighted: {...}, otc: {...}} → convert to list
        if isinstance(data, dict):
            order = ["weighted", "otc"]
            return [data[k] for k in order if k in data]
        return data or []
    except Exception:
        return []


def _get_breadth(date_str: str | None = None):
    today = _today_str()
    if date_str and date_str != today:
        # Compute from historical stock_day_all + otc_day_all cache
        try:
            import json as _json
            from pathlib import Path
            yr = int(date_str[:4]) - 1911
            mm, dd = date_str[5:7], date_str[8:10]
            roc = f"{yr}{mm}{dd}"
            base = STOCK_DAY_ALL_DIR.parent

            def _count(path, change_key):
                if not path.exists():
                    return 0, 0, 0
                rows = _json.loads(path.read_text())
                def _flt(s):
                    try: return float((s or "0").strip().replace(",",""))
                    except: return None
                u = sum(1 for r in rows if (_flt(r.get(change_key)) or 0) > 0)
                d = sum(1 for r in rows if (_flt(r.get(change_key)) or 0) < 0)
                f = sum(1 for r in rows if _flt(r.get(change_key)) == 0)
                return u, d, f

            u1, d1, f1 = _count(base / "stock_day_all" / f"{roc}.json", "Change")
            u2, d2, f2 = _count(base / "otc_day_all" / f"{roc}.json", "Change")
            up, dn, fl = u1 + u2, d1 + d2, f1 + f2
            if up + dn + fl == 0:
                return {}
            return {"up": up, "down": dn, "flat": fl, "total": up + dn + fl}
        except Exception:
            pass
        return {}
    # Today (real-time, works 盤中 and 盤後)
    try:
        from utils.tw_realtime_data import fetch_realtime_breadth
        return fetch_realtime_breadth() or {}
    except Exception:
        return {}


def _get_heatmap(date_str: str | None = None):
    # Today or no date → real-time API (works 盤中 and 盤後)
    if not date_str or date_str == _today_str():
        try:
            from utils.tw_realtime_data import fetch_realtime_heatmap
            return fetch_realtime_heatmap(20) or []
        except Exception:
            pass
    if date_str:
        try:
            from utils.tw_market_data import load_market_heatmap
            return load_market_heatmap(limit=20, date_str=date_str) or []
        except Exception:
            return []
    return []


def _get_distribution():
    try:
        from utils.tw_realtime_data import fetch_realtime_distribution
        return fetch_realtime_distribution() or {}
    except Exception:
        return {}


def _get_institutional(date_str: str | None = None):
    try:
        import json as _json
        from pathlib import Path

        def _flt(s):
            try: return float(str(s).replace(",","").strip())
            except: return 0.0

        def to_lots(shares):
            try: return int(float(shares) / 1000)
            except: return 0

        # Find T86 file for date
        t86_dir = T86_DIR
        if date_str and date_str != _today_str():
            yr = int(date_str[:4]) - 1911
            roc = f"{yr}{date_str[5:7]}{date_str[8:10]}"
            f = t86_dir / f"{roc}.json"
        else:
            files = sorted(t86_dir.glob("*.json"))
            f = files[-1] if files else None

        if not f or not f.exists():
            return {}

        rows = _json.loads(f.read_text())
        date_key = f.stem

        agg_foreign = agg_trust = agg_dealer = agg_total = 0.0
        stock_rows = []

        for row in rows:
            code = str(row.get("證券代號", row.get("Code", ""))).strip()
            # T86 fields (already converted to dict in our sync)
            foreign_net = _flt(row.get("外陸資買賣超股數(不含外資自營商)", 0)) + \
                          _flt(row.get("外資自營商買賣超股數", 0))
            trust_net   = _flt(row.get("投信買賣超股數", 0))
            dealer_net  = _flt(row.get("自營商買賣超股數", 0))  # total, don't add sub-components
            total_net   = _flt(row.get("三大法人買賣超股數", 0))

            agg_foreign += foreign_net
            agg_trust   += trust_net
            agg_dealer  += dealer_net
            agg_total   += total_net

            if code.isdigit() and len(code) == 4:
                stock_rows.append({
                    "代號": code,
                    "名稱": str(row.get("證券名稱", row.get("Name", ""))).strip(),
                    "買賣超": to_lots(total_net),
                    "外資": to_lots(foreign_net),
                    "投信": to_lots(trust_net),
                    "自營": to_lots(dealer_net),
                })

        stock_rows.sort(key=lambda r: r["買賣超"], reverse=True)
        top_buy  = [r for r in stock_rows if r["買賣超"] > 0][:10]
        top_sell = [r for r in stock_rows if r["買賣超"] < 0][-10:]
        top_sell.sort(key=lambda r: r["買賣超"])

        return {
            "date": date_key,
            "foreign": to_lots(agg_foreign),
            "trust":   to_lots(agg_trust),
            "dealer":  to_lots(agg_dealer),
            "total":   to_lots(agg_total),
            "top_buy":  top_buy,
            "top_sell": top_sell,
        }
    except Exception:
        return {}


def _today_str() -> str:
    from datetime import date
    from zoneinfo import ZoneInfo
    return date.today().strftime("%Y-%m-%d")


def _get_available_dates():
    try:
        from utils.tw_market_data import list_available_dates
        dates = list_available_dates("mi_index") or []
        today = _today_str()
        # Prepend today if real-time data is available but cache hasn't synced yet
        if today not in dates:
            try:
                from utils.tw_realtime_data import fetch_realtime_indices
                if fetch_realtime_indices():
                    dates = [today] + dates
            except Exception:
                pass
        return dates
    except Exception:
        return []


def _get_market_snapshot(date_str: str | None = None):
    """Historical market snapshot: indices + trade value + leaders."""
    try:
        from utils.tw_market_data import load_market_overview_by_date
        date = date_str or _get_available_dates()[1] if _get_available_dates() else None
        if not date:
            return {}
        mo = load_market_overview_by_date(date) or {}

        def _idx(key):
            r = mo.get(key, {})
            if not r:
                return None
            pts = r.get("漲跌點數", "0")
            sign = r.get("漲跌", "")
            try:
                pts_f = float(str(pts).replace(",", ""))
                if sign == "-":
                    pts_f = -abs(pts_f)
            except Exception:
                pts_f = 0.0
            try:
                pct_f = float(str(r.get("漲跌百分比", "0")))
                if sign == "-":
                    pct_f = -abs(pct_f)
            except Exception:
                pct_f = 0.0
            return {
                "name": r.get("指數", key),
                "price": r.get("收盤指數", "—"),
                "change": pts_f,
                "change_pct": pct_f,
            }

        tv = mo.get("total_trade_value", 0) or 0
        leaders = mo.get("leaders", [])[:8]

        return {
            "date": date,
            "weighted": _idx("weighted"),
            "tech": _idx("tech"),
            "high_div": _idx("high_div"),
            "midcap": _idx("midcap"),
            "trade_value_b": round(tv / 1e8, 1),
            "up_count": mo.get("up_count", 0),
            "down_count": mo.get("down_count", 0),
            "leaders": [
                {
                    "code": r.get("Code", r.get("代號", "")),
                    "name": r.get("Name", r.get("名稱", "")),
                    "price": r.get("ClosingPrice", r.get("收盤", "—")),
                    "change_pct": round(float(r.get("漲跌幅", 0) or 0), 2),
                    "tv_b": round(float(r.get("成交值", 0) or 0) / 1e8, 1),
                }
                for r in leaders
            ],
        }
    except Exception as e:
        logger.warning("_get_market_breadth failed: %s", e)
        return {}


def _get_market_valuation():
    """Market-wide PE / yield from bwibbu_all cache."""
    try:
        import json as _json
        from pathlib import Path
        d = BWIBBU_DIR
        files = sorted(d.glob("*.json"))
        if not files:
            return {}
        rows = _json.loads(files[-1].read_text())
        def flt(s):
            try: return float(s)
            except (ValueError, TypeError): return None
        pe_vals = sorted(v for r in rows if (v := flt(r.get("PEratio"))) and v > 0)
        dy_vals = sorted(v for r in rows if (v := flt(r.get("DividendYield"))) and v > 0)
        pb_vals = sorted(v for r in rows if (v := flt(r.get("PBratio"))) and v > 0)
        med = lambda lst: lst[len(lst)//2] if lst else None
        return {
            "pe_median": round(med(pe_vals), 1) if med(pe_vals) else None,
            "yield_median": round(med(dy_vals), 2) if med(dy_vals) else None,
            "pb_median": round(med(pb_vals), 2) if med(pb_vals) else None,
            "count": len(pe_vals),
        }
    except Exception as e:
        logger.warning("_get_market_valuation failed: %s", e)
        return {}


def _get_margin_summary():
    """Aggregate 融資/融券 from MI_MARGN or cache."""
    try:
        import urllib.request, ssl, json as _json
        ctx = ssl.create_default_context()
        ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(
            "https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN",
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.twse.com.tw/"})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as r:
            rows = _json.loads(r.read())
        def to_int(s):
            try: return int(str(s).replace(",","").strip())
            except: return 0
        margin_today = sum(to_int(r.get("融資今日餘額","0")) for r in rows)
        margin_prev  = sum(to_int(r.get("融資前日餘額","0")) for r in rows)
        short_today  = sum(to_int(r.get("融券今日餘額","0")) for r in rows)
        short_prev   = sum(to_int(r.get("融券前日餘額","0")) for r in rows)
        return {
            "margin_today": margin_today,
            "margin_chg": margin_today - margin_prev,
            "short_today": short_today,
            "short_chg": short_today - short_prev,
        }
    except Exception as e:
        logger.warning("_get_margin_summary failed: %s", e)
        return {}


def _get_candidates():
    """Parse most recent morning report for candidate stocks."""
    from pathlib import Path
    import re
    hermes = REPORTS_DIR

    text = ""
    # Find most recent morning report across all dates
    if hermes.exists():
        matches = sorted(hermes.glob("2026*_*晨報*.md"), reverse=True)
        if matches:
            try:
                text = matches[0].read_text(encoding="utf-8")
            except Exception:
                pass

    if not text:
        return []

    # Extract candidates section
    candidates = []
    lines = text.splitlines()
    in_section = False
    current = {}
    for line in lines:
        if re.search(r"候選股|^4\.|四、", line):
            in_section = True
            continue
        if in_section and re.search(r"承諾|^5\s*\.|^5\s*、|五、", line):
            break
        if not in_section:
            continue
        # Stock line: "- 股名 (代號)：reason" or "- 代號 股名"
        m = re.match(r"^[-*]\s+(.+?)\s*[（(](\d{4})[）)][）)]*[：:]?\s*(.*)", line)
        if m:
            if current and current.get("code") and current.get("name"):
                candidates.append(current)
            current = {"name": m.group(1).strip(), "code": m.group(2), "reason": m.group(3).strip(), "trigger": "", "stop": ""}
        elif current:
            trig = re.search(r"觸發[：:]\s*(.+)", line)
            # Format: "取消/停損/不可交易：cancel / stop / condition"
            stop_combo = re.search(r"取消[/／]停損[^：:]*[：:]\s*(.+)", line)
            stop_simple = re.search(r"停損[：:]\s*([^/]+)", line)
            if trig:
                current["trigger"] = trig.group(1).strip().rstrip("。")
            if stop_combo:
                # Extract the stop-loss part: "取消/停損：X取消 / 破Y停損"
                parts = stop_combo.group(1).split("/")
                stop_part = next((p for p in parts if "停損" in p), parts[-1] if parts else "")
                current["stop"] = stop_part.strip().rstrip("。")
            elif stop_simple:
                current["stop"] = stop_simple.group(1).strip().rstrip("。")
    if current and current.get("code") and current.get("name"):
        candidates.append(current)
    return candidates[:5]


def _get_stock_snapshot(code: str) -> dict:
    """Quick snapshot for a single stock."""
    try:
        import json as _json
        from pathlib import Path
        base = STOCK_DAY_ALL_DIR.parent
        # Find latest stock_day_all
        files = sorted((base / "stock_day_all").glob("*.json"))
        if not files:
            return {}
        rows = _json.loads(files[-1].read_text())
        stock = next((r for r in rows if r.get("Code","").strip() == code), None)
        if not stock:
            return {"error": f"找不到 {code}"}
        pe_rows = _json.loads(sorted((base/"bwibbu_all").glob("*.json"))[-1].read_text())
        pe = next((r for r in pe_rows if r.get("Code","").strip() == code), {})
        def flt(s):
            try: return float(str(s).replace(",","")) or None
            except (ValueError, TypeError): return None
        price = flt(stock.get("ClosingPrice"))
        chg = flt(stock.get("Change"))
        prev = (price - chg) if price and chg else None
        pct = round(chg / prev * 100, 2) if prev and prev != 0 and chg is not None else None
        return {
            "code": code,
            "name": stock.get("Name",""),
            "price": price,
            "change": chg,
            "change_pct": pct,
            "volume_lot": int(flt(stock.get("TradeVolume","0")) or 0) // 1000,
            "tv_b": round((flt(stock.get("TradeValue","0")) or 0) / 1e8, 2),
            "pe": flt(pe.get("PEratio")),
            "pb": flt(pe.get("PBratio")),
            "yield_pct": flt(pe.get("DividendYield")),
        }
    except Exception:
        return {}


def _get_top_gainers(n: int = 20):
    try:
        from utils.tw_realtime_data import fetch_realtime_top_gainers
        result = fetch_realtime_top_gainers(n=n) or []
        if result:
            return result
    except Exception as e:
        logger.warning("fetch_realtime_top_gainers failed: %s", e)
    # Fallback: last session data from TWSE file cache
    try:
        import json as _json
        base = STOCK_DAY_ALL_DIR
        files = sorted(base.glob("*.json"))
        if not files:
            return []
        rows = _json.loads(files[-1].read_text())
        def _px(s):
            try: return float(str(s).replace(",", ""))
            except (ValueError, TypeError): return 0.0
        gainers = []
        for r in rows:
            p = _px(r.get("ClosingPrice"))
            chg = _px(r.get("Change"))
            prev = p - chg if p and chg else 0
            pct = round(chg / prev * 100, 2) if prev else 0
            if pct <= 0:
                continue
            gainers.append({
                "code": r.get("Code", ""),
                "name": r.get("Name", ""),
                "price": p,
                "change": chg,
                "change_pct": pct,
                "volume": int(_px(r.get("TradeVolume", 0))) // 1000,
            })
        gainers.sort(key=lambda x: -x["change_pct"])
        return gainers[:n]
    except Exception as e:
        logger.warning("_get_top_gainers fallback failed: %s", e)
        return []


def _list_reports():
    """Return sorted list of reports including intraday checks."""
    import re as _re
    openclaw = OPENCLAW_REPORTS_DIR or Path.home() / ".openclaw" / "workspace-trader" / "reports"
    hermes = REPORTS_DIR
    reports = []

    # Main reports from openclaw
    if openclaw.exists():
        for f in openclaw.glob("*_晨報.md"):
            d = f.stem.replace("_晨報", "")
            if len(d) == 10:
                reports.append({"date": d, "type": "晨報", "path": str(f), "time": "07:00"})
        for f in openclaw.glob("*_盤後檢討.md"):
            d = f.stem.replace("_盤後檢討", "")
            if len(d) == 10:
                reports.append({"date": d, "type": "盤後檢討", "path": str(f), "time": "21:00"})

    # Pattern list: (regex, type, default_time, date_group_format)
    # group(1) = date part, group(2) = HHMMSS if captured (for exact dedup sorting)
    # date_group_format: "iso" = YYYY-MM-DD, "ymd8" = YYYYMMDD, "roc8" = ROC YYYYMMDD
    HERMES_PATTERNS = [
        # Weekly — capture HHMMSS as group(2) for precise dedup sort
        (r"^(\d{8})_(\d{6})_.*週六盤點", "週六盤點", "09:00", "ymd8"),
        (r"^(\d{8})_(\d{6})_.*週日預測", "週日預測", "21:00", "ymd8"),
        # Morning (two naming styles)
        (r"^(20\d{2}-\d{2}-\d{2})_.*晨報", "晨報", "07:00", "iso"),
        (r"^(\d{8})_(\d{6})_.*晨報", "晨報", "07:00", "ymd8"),
        # After-close (two naming styles)
        (r"^(20\d{2}-\d{2}-\d{2})_.*(?:盤後|正式盤後)", "盤後檢討", "21:00", "iso"),
        (r"^(\d{8})_(\d{6})_.*(?:盤後|正式盤後)", "盤後檢討", "21:00", "ymd8"),
        # Intraday (ROC year format: 1150516)
        (r"^(\d{8})_10\d{4}_.*盤中一檢", "盤中一檢", "10:00", "roc8"),
        (r"^(\d{8})_11\d{4}_.*盤中二檢", "盤中二檢", "11:30", "roc8"),
        (r"^(\d{8})_13\d{4}_.*收盤快檢", "收盤快檢", "13:50", "roc8"),
    ]

    def _parse_date(raw: str, fmt: str) -> str:
        if fmt == "iso":
            return raw
        if fmt == "ymd8":
            return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
        try:
            return f"{int(raw[:3]) + 1911}-{raw[3:5]}-{raw[5:7]}"
        except (ValueError, IndexError):
            return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"

    if hermes.exists():
        for f in sorted(hermes.glob("20*.md")):
            if "prompt" in f.name or "log" in f.name:
                continue
            for pattern, rtype, rtime, dfmt in HERMES_PATTERNS:
                m = _re.match(pattern, f.name)
                if m:
                    d = _parse_date(m.group(1), dfmt)
                    # Use actual file timestamp (HHMMSS) as sort key if captured
                    hms = m.group(2) if m.lastindex and m.lastindex >= 2 else None
                    actual_time = f"{hms[:2]}:{hms[2:4]}:{hms[4:6]}" if hms else rtime
                    reports.append({"date": d, "type": rtype, "path": str(f), "time": actual_time})
                    break

    seen = set()
    unique = []
    for r in sorted(reports, key=lambda r: (r["date"], r.get("time", "00:00")), reverse=True):
        key = (r["date"], r["type"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return sorted(unique, key=lambda r: (r["date"], r.get("time", "00:00")), reverse=True)


# ── Page routes ────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request, "home.html", context={"request": request})


@app.get("/market", response_class=HTMLResponse)
async def market(request: Request, date: str | None = None):
    trading, status_label = _get_market_status()
    available_dates = _get_available_dates()
    today = _today_str()
    # selected_date: explicit date param, or today if user hasn't navigated to history
    # None means "show today's real-time data"
    selected_date = date  # None = today real-time, a date string = historical
    return templates.TemplateResponse(request, "market.html", context={
        "request": request,
        "trading": trading,
        "status_label": status_label,
        "available_dates": available_dates,
        "selected_date": selected_date,
        "today": today,
    })


def _read_report(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except Exception:
        return ""


@app.get("/reports", response_class=HTMLResponse)
async def reports(request: Request, date: str | None = None, type: str | None = None):
    all_reports = _list_reports()
    morning        = [r for r in all_reports if r["type"] == "晨報"]
    review         = [r for r in all_reports if r["type"] == "盤後檢討"]
    weekly_review  = [r for r in all_reports if r["type"] == "週六盤點"]
    weekly_pick    = [r for r in all_reports if r["type"] == "週日預測"]

    selected_type = type or "晨報"
    pools = {
        "晨報":   morning,
        "盤後檢討": review,
        "週六盤點": weekly_review,
        "週日預測": weekly_pick,
    }
    pool = pools.get(selected_type, morning)
    latest = pool[0] if pool else None

    selected = None
    if date and pool:
        selected = next((r for r in pool if r["date"] == date), None)
    if not selected:
        selected = latest

    report_html = ""
    if selected:
        from modules.report_html import render_report_streamlit
        text = _read_report(selected["path"])
        if text:
            report_html = render_report_streamlit(text, selected["date"], selected["type"])

    return templates.TemplateResponse(request, "reports.html", context={
        "request": request,
        "morning": morning,
        "review": review,
        "weekly_review": weekly_review,
        "weekly_pick": weekly_pick,
        "selected": selected,
        "selected_type": selected_type,
        "report_html": report_html,
    }, headers={"Cache-Control": "no-store"})


@app.get("/aftermarket", response_class=HTMLResponse)
async def aftermarket(request: Request):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    date = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d")
    return templates.TemplateResponse(request, "aftermarket.html", context={
        "request": request,
        "date": date,
    })


def _get_institutional_rank():
    """Return top buyers for foreign + trust from T86 latest file."""
    try:
        import json as _j
        base = T86_DIR
        files = sorted(base.glob("1*.json"))
        if not files:
            return [], [], []
        data = _j.loads(files[-1].read_text())
        rows = data if isinstance(data, list) else data.get("data", [])
        inst = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            code = r.get("證券代號", "").strip()
            name = r.get("證券名稱", "").strip()
            try:
                f = int(r.get("外陸資買賣超股數(不含外資自營商)", "0").replace(",", "") or 0)
                t = int(r.get("投信買賣超股數", "0").replace(",", "") or 0)
            except (ValueError, TypeError):
                continue
            if code and (f != 0 or t != 0):
                inst.append({"code": code, "name": name, "f": f, "t": t,
                             "foreign_k": f // 1000, "trust_k": t // 1000})

        foreign_top = sorted([r for r in inst if r["f"] > 0], key=lambda x: -x["f"])[:10]
        trust_top   = sorted([r for r in inst if r["t"] > 0], key=lambda x: -x["t"])[:10]
        both_codes  = {r["code"] for r in foreign_top} & {r["code"] for r in trust_top}
        both_top    = sorted([r for r in inst if r["code"] in both_codes and r["f"] > 0 and r["t"] > 0],
                             key=lambda x: -(x["f"] + x["t"]))[:5]
        return foreign_top, trust_top, both_top
    except Exception as e:
        logger.warning("_get_institutional_rank failed: %s", e)
        return [], [], []


def _get_revenue_rank(top_n: int = 20):
    """Return top YoY gainers from latest monthly revenue file."""
    try:
        import json as _j
        base = MONTHLY_REVENUE_DIR
        files = sorted(base.glob("*.json"))
        if not files:
            return [], ""
        data = _j.loads(files[-1].read_text())
        period_raw = data[0].get("資料年月", "") if data else ""
        # Convert ROC yyyymm → display string
        try:
            roc_y, mm = int(period_raw[:3]), period_raw[3:]
            period = f"{roc_y + 1911}/{mm} 月營收"
        except (ValueError, IndexError):
            period = period_raw

        def pct(s):
            try: return round(float(s), 1)
            except (ValueError, TypeError): return 0.0

        rows = []
        for r in data:
            code = r.get("公司代號", "").strip()
            name = r.get("公司名稱", "").strip()
            yoy  = pct(r.get("營業收入-去年同月增減(%)", 0))
            mom  = pct(r.get("營業收入-上月比較增減(%)", 0))
            cum  = pct(r.get("累計營業收入-前期比較增減(%)", 0))
            if not code or yoy == 0:
                continue
            rows.append({"code": code, "name": name, "mom": mom, "yoy": yoy, "cum_yoy": cum})

        rows.sort(key=lambda x: -x["yoy"])
        return rows[:top_n], period
    except Exception as e:
        logger.warning("_get_revenue_rank failed: %s", e)
        return [], ""


@app.get("/htmx/institutional-rank", response_class=HTMLResponse)
async def htmx_institutional_rank(request: Request):
    foreign_top, trust_top, both_top = _get_institutional_rank()
    return templates.TemplateResponse(request, "fragments/institutional_rank.html", context={
        "request": request,
        "foreign_top": foreign_top,
        "trust_top": trust_top,
        "both_top": both_top,
    })


@app.get("/htmx/revenue-rank", response_class=HTMLResponse)
async def htmx_revenue_rank(request: Request):
    rows, period = _get_revenue_rank(20)
    return templates.TemplateResponse(request, "fragments/revenue_rank.html", context={
        "request": request,
        "rows": rows,
        "period": period,
    })


@app.get("/stock/{code}", response_class=HTMLResponse)
async def stock_detail(request: Request, code: str):
    snap = _get_stock_snapshot(code.upper().strip())
    return templates.TemplateResponse(request, "stock.html", context={
        "request": request,
        "code": code,
        "snap": snap,
    })


@app.get("/wip", response_class=HTMLResponse)
async def wip(request: Request, feature: str = "此功能"):
    return templates.TemplateResponse(request, "wip.html", context={
        "request": request,
        "feature": feature,
    })


# ── HTMX / JSON API endpoints ─────────────────────────────────────────────────

@app.get("/api/indices")
async def api_indices():
    return JSONResponse(_get_indices())


@app.get("/api/breadth")
async def api_breadth(date: str | None = None):
    return JSONResponse(_get_breadth(date))


@app.get("/api/heatmap")
async def api_heatmap(date: str | None = None):
    return JSONResponse(_get_heatmap(date))


@app.get("/api/institutional")
async def api_institutional(date: str | None = None):
    return JSONResponse(_get_institutional(date))


@app.get("/api/top-gainers")
async def api_top_gainers(n: int = 20):
    return JSONResponse(_get_top_gainers(n))


@app.get("/api/distribution")
async def api_distribution():
    return JSONResponse(_get_distribution())


@app.get("/api/valuation")
async def api_valuation():
    return JSONResponse(_get_market_valuation())


@app.get("/api/margin")
async def api_margin():
    return JSONResponse(_get_margin_summary())


@app.get("/api/candidates")
async def api_candidates():
    return JSONResponse(_get_candidates())


@app.get("/api/stock/{code}")
async def api_stock(code: str):
    return JSONResponse(_get_stock_snapshot(code.upper().strip()))


@app.get("/api/treemap-json")
async def api_treemap_json(date: str | None = None):
    """Return Plotly figure JSON for the heatmap treemap."""
    import math, json as _json
    heatmap = _get_heatmap(date)
    if not heatmap:
        return JSONResponse({"data": [], "layout": {}})

    labels, parents, values, changes, texts = [], [], [], [], []
    custom = []
    for item in heatmap:
        ind = item.get("industry", "")
        chg = item.get("avg_change", 0) or 0
        tv  = (item.get("total_trade_value", 0) or item.get("trade_value", 0) or 0) / 1e8
        up_r = item.get("up_ratio", 0) or 0
        cnt  = item.get("count", 0) or 0
        med  = item.get("median_change", 0) or 0
        sign = "+" if chg > 0 else ""
        labels.append(ind)
        parents.append("")
        values.append(math.sqrt(max(tv, 0.1)))
        changes.append(chg)
        texts.append(f"<b>{ind}</b><br>{sign}{chg:.2f}%")
        custom.append([chg, up_r, cnt, round(tv, 1), med])

    fig = {
        "data": [{
            "type": "treemap",
            "labels": labels,
            "parents": parents,
            "values": values,
            "text": texts,
            "textinfo": "text",
            "textfont": {"color": "white", "size": 13, "family": "IBM Plex Mono, monospace"},
            "customdata": custom,
            "hovertemplate": (
                "<b>%{label}</b><br>"
                "平均漲跌：%{customdata[0]:+.2f}%<br>"
                "中位漲跌：%{customdata[4]:+.2f}%<br>"
                "上漲比率：%{customdata[1]:.1f}%<br>"
                "成分股：%{customdata[2]} 檔<br>"
                "成交值：%{customdata[3]:.1f} 億<extra></extra>"
            ),
            "marker": {
                "colors": changes,
                "colorscale": [
                    [0.0,  "#14532d"],
                    [0.35, "#15803d"],
                    [0.48, "#1e3a2f"],
                    [0.5,  "#334155"],
                    [0.52, "#3b1a1a"],
                    [0.65, "#b91c1c"],
                    [1.0,  "#7f1d1d"],
                ],
                "cmid": 0,
                "cmin": -3,
                "cmax": 3,
                "showscale": True,
                "colorbar": {
                    "thickness": 10,
                    "len": 0.6,
                    "x": 1.01,
                    "tickfont": {"color": "#6b7280", "size": 10},
                    "title": {"text": "漲跌%", "font": {"color": "#6b7280", "size": 10}},
                },
            },
        }],
        "layout": {
            "height": 420,
            "margin": {"t": 4, "b": 4, "l": 4, "r": 4},
            "paper_bgcolor": "rgba(0,0,0,0)",
        },
    }
    return JSONResponse(fig)


# ── HTMX fragment endpoints (return HTML snippets) ────────────────────────────

@app.get("/htmx/valuation", response_class=HTMLResponse)
async def htmx_valuation(request: Request):
    return templates.TemplateResponse(request, "fragments/valuation.html", context={
        "request": request,
        "val": _get_market_valuation(),
        "margin": _get_margin_summary(),
    })


@app.get("/htmx/candidates", response_class=HTMLResponse)
async def htmx_candidates(request: Request):
    return templates.TemplateResponse(request, "fragments/candidates.html", context={
        "request": request,
        "candidates": _get_candidates(),
        "today": _today_str(),
    })


@app.get("/htmx/snapshot", response_class=HTMLResponse)
async def htmx_snapshot(request: Request, date: str | None = None):
    snap = _get_market_snapshot(date)
    return templates.TemplateResponse(request, "fragments/snapshot.html", context={
        "request": request,
        "snap": snap,
    })


@app.get("/htmx/distribution", response_class=HTMLResponse)
async def htmx_distribution(request: Request):
    dist = _get_distribution()
    return templates.TemplateResponse(request, "fragments/distribution.html", context={
        "request": request,
        "dist": dist,
    })


@app.get("/htmx/breadth", response_class=HTMLResponse)
async def htmx_breadth(request: Request, date: str | None = None):
    return templates.TemplateResponse(request, "fragments/breadth.html", context={
        "request": request,
        "breadth": _get_breadth(date),
    })


@app.get("/htmx/indices", response_class=HTMLResponse)
async def htmx_indices(request: Request):
    indices = _get_indices()
    trading, label = _get_market_status()
    return templates.TemplateResponse(request, "fragments/indices.html", context={
        "request": request,
        "indices": indices,
        "trading": trading,
        "status_label": label,
    })


@app.get("/htmx/heatmap", response_class=HTMLResponse)
async def htmx_heatmap(request: Request, date: str | None = None):
    heatmap = _get_heatmap(date)
    return templates.TemplateResponse(request, "fragments/heatmap.html", context={
        "request": request,
        "heatmap": heatmap,
    })


@app.get("/htmx/institutional", response_class=HTMLResponse)
async def htmx_institutional(request: Request, date: str | None = None):
    data = _get_institutional(date)
    return templates.TemplateResponse(request, "fragments/institutional.html", context={
        "request": request,
        "institutional": data,
    })


@app.get("/htmx/top-gainers", response_class=HTMLResponse)
async def htmx_top_gainers(request: Request):
    gainers = _get_top_gainers(20)
    return templates.TemplateResponse(request, "fragments/top_gainers.html", context={
        "request": request,
        "gainers": gainers,
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8503, reload=True)
