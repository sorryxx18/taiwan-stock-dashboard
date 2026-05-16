"""report_html.py — shared styled HTML renderer for trading reports.

Provides:
  render_report_html(text, date, report_type)            → standalone dark HTML page
  render_report_streamlit(text, date, report_type) → str → inline HTML for st.markdown()
"""
from __future__ import annotations

import re

try:
    import markdown as _md_lib
except ImportError:
    import subprocess, sys
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "markdown"], check=True)
    import markdown as _md_lib  # type: ignore

# ── Keyword coloring rules (shared) ───────────────────────────────────────────
_KW_RULES: list[tuple[str, str]] = [
    (r"(觸發[:：][^<\n]*)", "kw-trigger"),
    (r"\b(升級)\b", "kw-upgrade"),
    (r"(★★[^<\n]*)", "kw-star2"),
    (r"(★[^★<\n]*)", "kw-star1"),
    (r"(停損[:：][^<\n]*)", "kw-stop"),
    (r"\b(撤銷|禁追|禁區|不可交易)\b", "kw-stop"),
    (r"(取消[:：][^<\n]*)", "kw-cancel"),
    (r"\b(降級|注意)\b", "kw-cancel"),
    (r"(驗收[:：][^<\n]*)", "kw-review"),
    (r"\b(保留)\b", "kw-review"),
]

# ── CSS: standalone dark page (/report/*.html direct access) ──────────────────
_CSS_STANDALONE = """
:root {
  --bg:#0d1117; --surface:#161b22; --border:#30363d;
  --gold:#e0a832; --green:#3fb950; --red:#f85149;
  --amber:#d29922; --blue:#58a6ff; --body:#e6edf3; --muted:#8b949e;
}
* { box-sizing:border-box; margin:0; padding:0; }
body { background:var(--bg); color:var(--body);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans TC","PingFang TC",sans-serif;
  font-size:15px; line-height:1.75; padding:1.5rem 1rem 3rem; }
.report-wrapper { max-width:900px; margin:0 auto; }
.report-meta { color:var(--muted); font-size:0.8rem; margin-bottom:1.5rem; }
h1 { color:var(--gold); font-size:1.45rem; font-weight:800;
  padding-bottom:0.6rem; border-bottom:2px solid var(--gold); margin-bottom:0.25rem; }
h2 { color:var(--gold); font-size:1.05rem; font-weight:700;
  margin:0 0 0.6rem; padding-bottom:0.3rem; border-bottom:1px solid var(--border); }
h3 { color:var(--blue); font-size:0.95rem; font-weight:600; margin:0.8rem 0 0.3rem; }
.section-card { background:var(--surface); border:1px solid var(--border);
  border-radius:10px; padding:1rem 1.2rem; margin-bottom:1rem; }
ul,ol { padding-left:1.4rem; } li { margin-bottom:0.3rem; color:var(--body); }
li>ul,li>ol { margin-top:0.2rem; } p { margin-bottom:0.6rem; color:var(--body); }
strong { color:var(--body); } em { color:var(--muted); font-style:normal; }
table { border-collapse:collapse; width:100%; font-size:0.88rem; margin-bottom:0.8rem; }
th { background:var(--border); color:var(--gold); padding:0.4rem 0.7rem; text-align:left; }
td { padding:0.35rem 0.7rem; border-bottom:1px solid var(--border); }
tr:nth-child(even) td { background:rgba(255,255,255,0.03); }
.kw-trigger,.kw-upgrade { color:var(--green); font-weight:600; }
.kw-stop { color:var(--red); font-weight:600; }
.kw-cancel,.kw-down { color:var(--amber); font-weight:600; }
.kw-review { color:var(--blue); font-weight:600; }
.kw-star2 { color:var(--gold); font-weight:700; }
.kw-star1 { color:var(--amber); font-weight:600; }
@media(max-width:600px){ body{font-size:14px;} h1{font-size:1.15rem;} }
"""

# ── CSS: Streamlit injection (warm parchment — matches app.py design tokens) ──
_CSS_STREAMLIT = """
<style>
.rpt-wrapper { font-family:'Inter','Noto Sans TC',-apple-system,sans-serif;
  font-size:14.5px; line-height:1.7; color:#0F172A; }
.rpt-meta { color:#64748B; font-size:0.75rem; margin-bottom:0.9rem;
  padding:0.22rem 0.55rem; background:#F1F5F9; border-radius:5px;
  display:inline-block; border:1px solid #E2E8F0; font-weight:500;
  letter-spacing:0.02em; }
.rpt-section { background:#FFFFFF; border:1px solid #E2E8F0;
  border-radius:10px; padding:0.9rem 1.1rem; margin-bottom:0.65rem;
  box-shadow:0 1px 3px rgba(15,23,42,0.05); }
.rpt-section h2 { color:#0F172A; font-size:0.9rem; font-weight:700;
  margin:0 0 0.55rem; padding-bottom:0.28rem; border-bottom:1px solid #E2E8F0;
  letter-spacing:-0.01em; }
.rpt-wrapper ul,.rpt-wrapper ol { padding-left:1.2rem; margin:0.15rem 0 0.35rem; }
.rpt-wrapper li { margin-bottom:0.22rem; color:#0F172A; font-size:0.9rem; }
.rpt-wrapper li>ul,.rpt-wrapper li>ol { margin-top:0.12rem; }
.rpt-wrapper p { margin-bottom:0.4rem; color:#0F172A; font-size:0.9rem; }
.rpt-wrapper strong { color:#0F172A; font-weight:600; }
.rpt-wrapper em { color:#64748B; font-style:normal; }
.rpt-wrapper table { border-collapse:collapse; width:100%;
  font-size:0.85rem; margin-bottom:0.55rem; }
.rpt-wrapper th { background:#F8FAFC; color:#0F172A; font-weight:600;
  padding:0.3rem 0.55rem; text-align:left; border-bottom:2px solid #E2E8F0; }
.rpt-wrapper td { padding:0.28rem 0.55rem; border-bottom:1px solid #F1F5F9; }
.rpt-wrapper tr:nth-child(even) td { background:#FAFBFC; }
.kw-trigger,.kw-upgrade { color:#15803D; font-weight:600; }
.kw-stop { color:#DC2626; font-weight:600; }
.kw-cancel,.kw-down { color:#B45309; font-weight:600; }
.kw-review { color:#1D4ED8; font-weight:600; }
.kw-star2 { color:#B45309; font-weight:700; }
.kw-star1 { color:#92400E; font-weight:600; }
</style>
"""


# ── Helpers ────────────────────────────────────────────────────────────────────

def _preprocess(text: str) -> str:
    """Elevate section headers to ## for card wrapping."""
    lines = []
    for line in text.splitlines():
        # 【Section Name】 or 【★★ Section】 → ## header
        m_bracket = re.match(r"^【(.+?)】\s*$", line)
        if m_bracket:
            lines.append("## " + m_bracket.group(1))
            continue
        # Numbered CJK sections: "1. 市場脈絡" → ## header
        if re.match(r"^\d+\.\s+[一-鿿]", line):
            lines.append("## " + line)
            continue
        # Bold numbered sections: **1. 市場脈絡** → ## header
        m_bold = re.match(r"^\*\*(\d+\.\s+[一-鿿][^*]*)\*\*\s*$", line)
        if m_bold:
            lines.append("## " + m_bold.group(1).strip())
            continue
        lines.append(line)
    return "\n".join(lines)


def _apply_keyword_colors(html: str) -> str:
    def _replace_in_tag(m: re.Match) -> str:
        tag_open, inner, tag_close = m.group(1), m.group(2), m.group(3)
        segments = re.split(r"(<span[^>]*>.*?</span>)", inner, flags=re.DOTALL)
        result = []
        for seg in segments:
            if seg.startswith("<span"):
                result.append(seg)
            else:
                for pattern, css_class in _KW_RULES:
                    seg = re.sub(
                        pattern,
                        lambda mm, c=css_class: f'<span class="{c}">{mm.group(0)}</span>',
                        seg,
                    )
                result.append(seg)
        return f"{tag_open}{''.join(result)}{tag_close}"

    html = re.sub(r"(<li[^>]*>)(.*?)(</li>)", _replace_in_tag, html, flags=re.DOTALL)
    html = re.sub(r"(<p[^>]*>)(.*?)(</p>)", _replace_in_tag, html, flags=re.DOTALL)
    return html


def _wrap_sections(html: str, card_class: str = "section-card") -> str:
    parts = re.split(r"(?=<h2)", html)
    out = []
    for part in parts:
        if part.startswith("<h2"):
            out.append(f'<div class="{card_class}">{part}</div>')
        else:
            out.append(part)
    return "".join(out)


def _build_body(text: str) -> str:
    text = _preprocess(text)
    body = _md_lib.markdown(text, extensions=["tables", "nl2br"])
    body = _apply_keyword_colors(body)
    return body


# ── Public API ─────────────────────────────────────────────────────────────────

_ICONS = {
    "晨報": "☀️",
    "盤後檢討": "🌙",
    "週六盤點": "📊",
    "週日預測": "🔮",
    "盤中一檢": "🔍",
    "盤中二檢": "🔍",
    "收盤快檢": "📋",
}


def render_report_html(text: str, date: str, report_type: str) -> str:
    """Standalone dark HTML page — for /report/*.html direct access."""
    body = _wrap_sections(_build_body(text), card_class="section-card")
    icon = _ICONS.get(report_type, "📄")
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{icon} {report_type} {date}</title>
<style>{_CSS_STANDALONE}</style>
</head>
<body>
<div class="report-wrapper">
<div class="report-meta">{icon} {report_type} &nbsp;|&nbsp; {date}</div>
{body}
</div>
</body>
</html>"""


def render_report_streamlit(text: str, date: str, report_type: str) -> str:
    """Inline HTML fragment for st.markdown(unsafe_allow_html=True).

    Returns <style>...</style> + <div class="rpt-wrapper">...</div>.
    Matches the app's warm parchment design system.
    """
    body = _wrap_sections(_build_body(text), card_class="rpt-section")
    icon = _ICONS.get(report_type, "📄")
    return (
        _CSS_STREAMLIT
        + f'<div class="rpt-wrapper">'
        + f'<div class="rpt-meta">{icon} {report_type} &nbsp;|&nbsp; {date}</div>'
        + body
        + "</div>"
    )
