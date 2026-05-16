"""
Dashboard configuration — reads from .env or environment variables.
Copy .env.example to .env and adjust paths for your machine.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ── Data directories ──────────────────────────────────────────────────────────
# Root folder where TWSE openapi JSON files are stored (synced daily)
DATA_DIR = Path(os.getenv("DATA_DIR", str(Path.home() / "twse_data")))

TWSE_OPENAPI_DIR   = DATA_DIR / "twse_openapi"
STOCK_DAY_ALL_DIR  = TWSE_OPENAPI_DIR / "stock_day_all"
T86_DIR            = TWSE_OPENAPI_DIR / "t86"
BWIBBU_DIR         = TWSE_OPENAPI_DIR / "bwibbu_all"
MI_INDEX_DIR       = TWSE_OPENAPI_DIR / "mi_index"
MONTHLY_REVENUE_DIR = TWSE_OPENAPI_DIR / "monthly_revenue"

# ── Report directories ────────────────────────────────────────────────────────
# Folder where daily report .md files are saved (晨報, 盤後, 週六盤點, etc.)
REPORTS_DIR = Path(os.getenv("REPORTS_DIR", str(Path.home() / "trading_reports")))

# Optional: openclaw-style reports (legacy path — leave blank if not used)
OPENCLAW_REPORTS_DIR = Path(os.getenv("OPENCLAW_REPORTS_DIR", "")) if os.getenv("OPENCLAW_REPORTS_DIR") else None

# ── Server ────────────────────────────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8503"))
