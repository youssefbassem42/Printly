"""The date printed on the customer's card is an Arabic date, never the ISO input."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import fitz

from shop.adapters.render.design_pdf import render_design_file


def _rendered_text(path: Path) -> str:
    document = fitz.open(str(path))
    try:
        raw = "".join(page.get_text() for page in document)
    finally:
        document.close()
    return " ".join(unicodedata.normalize("NFKC", raw).split())


def test_design_prints_the_card_date_in_arabic(tmp_path: Path) -> None:
    design_file = tmp_path / "design.pdf"
    render_design_file(
        template_file="",
        card_data={"name": "أحمد محمود", "date": "2027-02-14", "phone": "01001234567"},
        width_mm=100,
        height_mm=70,
        out_path=design_file,
    )
    text = _rendered_text(design_file)
    assert "14 فبراير 2027" in text
    assert "2027-02-14" not in text


def test_design_leaves_non_date_values_alone(tmp_path: Path) -> None:
    design_file = tmp_path / "design.pdf"
    render_design_file(
        template_file="",
        card_data={"name": "أحمد محمود", "date": "14 فبراير", "phone": "01001234567"},
        width_mm=100,
        height_mm=70,
        out_path=design_file,
    )
    text = _rendered_text(design_file)
    assert "14 فبراير" in text
    assert "01001234567" in text
