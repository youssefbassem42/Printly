"""Card-design and preview rendering for stage 5."""

from __future__ import annotations

from html import escape
from pathlib import Path

import fitz

from shop.adapters.render.arabic import insert_rtl_html
from shop.application.formatting import format_iso_date_to_arabic
from shop.application.print_quality import effective_dpi

_MM_PER_INCH = 25.4
_POINTS_PER_INCH = 72
_FIXED_PDF_DATE = "D:20000101000000Z"
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def _mm_to_pt(length_mm: int) -> float:
    return length_mm * _POINTS_PER_INCH / _MM_PER_INCH


def _draw_template_image(page: object, template_path: Path) -> None:
    if not template_path.is_file():
        return
    suffix = template_path.suffix.lower()
    if suffix == ".pdf":
        source_doc = fitz.open(str(template_path))
        try:
            page.show_pdf_page(page.rect, source_doc, 0)  # type: ignore[attr-defined]
        finally:
            source_doc.close()
    elif suffix in _IMAGE_SUFFIXES:
        page.insert_image(page.rect, filename=str(template_path))  # type: ignore[attr-defined]


def render_design_file(
    template_file: str,
    card_data: dict[str, str],
    width_mm: int,
    height_mm: int,
    out_path: str | Path,
) -> Path:
    if width_mm <= 0 or height_mm <= 0:
        raise ValueError("design dimensions must be positive")
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    try:
        page = doc.new_page(width=_mm_to_pt(width_mm), height=_mm_to_pt(height_mm))
        if template_file:
            _draw_template_image(page, Path(template_file))
        lines = "".join(
            f"<p>{escape(format_iso_date_to_arabic(value))}</p>"
            for value in card_data.values()
            if value
        )
        inner = fitz.Rect(8, 10, page.rect.width - 8, page.rect.height - 10)
        html = f"<html dir='rtl' lang='ar'><body>{lines}</body></html>"
        insert_rtl_html(page, inner, html, font_size_pt=18)
        doc.set_metadata(
            {
                "title": "Printly card design",
                "author": "Printly",
                "creator": "Printly",
                "producer": "Printly",
                "creationDate": _FIXED_PDF_DATE,
                "modDate": _FIXED_PDF_DATE,
            }
        )
        doc.save(str(output), garbage=4, deflate=True, no_new_id=True)
    finally:
        doc.close()
    return output


def render_design_preview(design_file: str | Path) -> bytes:
    path = Path(design_file)
    if not path.is_file():
        raise FileNotFoundError(f"design file not found: {path}")
    if path.suffix.lower() != ".pdf":
        return path.read_bytes()
    doc = fitz.open(str(path))
    try:
        page = doc[0]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        return bytes(pixmap.tobytes("png"))
    finally:
        doc.close()


def design_effective_dpi(
    design_file: str | Path,
    width_mm: int,
    height_mm: int,
) -> int | None:
    """Return effective DPI for raster designs, or None for vector-only PDFs."""
    path = Path(design_file)
    if not path.is_file():
        raise FileNotFoundError(f"design file not found: {path}")
    suffix = path.suffix.lower()
    if suffix in _IMAGE_SUFFIXES:
        pixmap = fitz.Pixmap(str(path))
        return effective_dpi(int(pixmap.width), int(pixmap.height), width_mm, height_mm)
    if suffix != ".pdf":
        return None
    document = fitz.open(str(path))
    try:
        page = document[0]
        images = page.get_images(full=True)
        if not images:
            return None
        page_width_pt: float = page.rect.width
        page_height_pt: float = page.rect.height
        if page_width_pt <= 0 or page_height_pt <= 0:
            return None
        dpis: list[int] = []
        for image in images:
            xref = int(image[0])
            pixel_width = int(image[2])
            pixel_height = int(image[3])
            if pixel_width <= 0 or pixel_height <= 0:
                continue
            rects = page.get_image_rects(xref)
            if not rects:
                continue
            for rect in rects:
                if rect.width <= 0 or rect.height <= 0:
                    continue
                placed_width_mm = rect.width * width_mm / page_width_pt
                placed_height_mm = rect.height * height_mm / page_height_pt
                horizontal = int(pixel_width * _MM_PER_INCH / placed_width_mm)
                vertical = int(pixel_height * _MM_PER_INCH / placed_height_mm)
                dpis.append(min(horizontal, vertical))
        return min(dpis) if dpis else None
    finally:
        document.close()
