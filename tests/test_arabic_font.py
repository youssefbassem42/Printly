import unicodedata

import fitz

from shop.adapters.render.arabic import (
    SHOP_DIR,
    _find_arabic_font,
    insert_rtl_html,
)


def test_bundled_noto_sans_arabic_font_is_used_first() -> None:
    bundled = SHOP_DIR / "assets" / "fonts" / "NotoSansArabic-Regular.ttf"
    assert bundled.is_file()
    assert _find_arabic_font() == bundled


def test_rtl_html_renders_with_bundled_font() -> None:
    doc = fitz.open()
    try:
        page = doc.new_page()
        insert_rtl_html(page, fitz.Rect(20, 20, 300, 120), "<p>نسخة تجريبية</p>")
        text = page.get_text()
    finally:
        doc.close()
    assert "نسخة" in unicodedata.normalize("NFKC", text)
