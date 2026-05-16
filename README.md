# 台股決策工作台

FastAPI + HTMX + Tailwind 台股儀表板，支援即時盤況、盤後研究、週報顯示。

## 功能

- **市場** — 大盤指數、漲跌比、族群熱力圖、法人籌碼
- **盤後** — 法人三大排行、月營收年增、市場估值
- **報告** — 晨報、盤後檢討、一週盤點、下週佈局（AI 生成，Telegram 推送）

## 快速開始

### 1. 安裝

```bash
git clone https://github.com/sorryxx18/taiwan-stock-dashboard.git
cd taiwan-stock-dashboard
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows
.venv\Scripts\activate

pip install -r requirements.txt
```

### 2. 設定路徑

```bash
cp .env.example .env
```

編輯 `.env`，設定兩個資料夾路徑：
- `DATA_DIR` — TWSE OpenAPI JSON 檔案存放位置（見下方「數據同步」）
- `REPORTS_DIR` — 每日報告 .md 檔案存放位置

**Windows 範例：**
```
DATA_DIR=C:/Users/YourName/twse_data
REPORTS_DIR=C:/Users/YourName/trading_reports
```

### 3. 準備 TWSE 數據

TWSE 數據需從官方 API 下載。資料夾結構：
```
DATA_DIR/
└── twse_openapi/
    ├── stock_day_all/    # 每日個股 OHLCV（1YYMMDD.json）
    ├── t86/              # 法人三大買賣超
    ├── bwibbu_all/       # 本益比/殖利率
    ├── monthly_revenue/  # 月營收
    └── mi_index/         # 大盤指數
```

### 4. 啟動

```bash
# 開發模式（自動偵測程式碼變動）
uvicorn fastapi_app.main:app --host 0.0.0.0 --port 8503 --reload

# 或直接執行
python -m fastapi_app.main
```

開啟瀏覽器：http://localhost:8503

## 系統需求

- Python 3.10+
- 支援 Windows / macOS / Linux

## 報告功能

報告頁面（晨報、盤後、週報）需要額外設定 AI 自動化腳本（Gemini + Hermes）。
這部分為選配功能，沒有設定時報告頁仍可正常顯示手動放入的 .md 檔案。

報告格式支援：
- `YYYYMMDD_HHMMSS_*晨報*.md`
- `YYYYMMDD_HHMMSS_*盤後*.md`
- `YYYYMMDD_HHMMSS_*週六盤點*.md`
- `YYYYMMDD_HHMMSS_*週日預測*.md`

## License

MIT
