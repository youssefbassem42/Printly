"""Arabic-capable PDF text helpers shared by the stage-5 renderers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import fitz

# PyMuPDF page objects are untyped at this adapter boundary; Any is confined here.
SHOP_DIR = Path(__file__).resolve().parents[2]
_BUNDLED_ARABIC_FONT = SHOP_DIR / "assets" / "fonts" / "NotoSansArabic-Regular.ttf"
_FONT_CANDIDATES = (
    _BUNDLED_ARABIC_FONT,
    Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/tahoma.ttf"),
)


def _find_arabic_font() -> Path:
    for candidate in _FONT_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("no Arabic-capable font found for PDF rendering")


def insert_rtl_html(
    page: Any,
    rect: Any,
    html_content: str,
    *,
    font_size_pt: int = 12,
    extra_css: str = "",
) -> None:
    font_path = _find_arabic_font()
    archive = fitz.Archive(str(font_path.parent))
    css = f"""
    @font-face {{
        font-family: shoparabic;
        src: url({font_path.name});
    }}
    * {{
        font-family: shoparabic;
    }}
    body {{
        direction: rtl;
        text-align: right;
        font-size: {font_size_pt}pt;
        color: #111111;
        margin: 0;
        padding: 0;
    }}
    h1 {{
        font-size: {font_size_pt + 8}pt;
        margin: 0 0 10pt 0;
    }}
    h2 {{
        font-size: {font_size_pt + 2}pt;
        margin: 8pt 0 4pt 0;
    }}
    p {{
        margin: 0 0 5pt 0;
    }}
    table {{
        width: 100%;
        border-collapse: collapse;
    }}
    th, td {{
        text-align: right;
        padding: 4pt;
        border-bottom: 1px solid #cccccc;
    }}
    {extra_css}
    """
    page.insert_htmlbox(rect, html_content, css=css, archive=archive)
