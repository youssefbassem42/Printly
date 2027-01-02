"""Cover-fit drawing: the design fills its box exactly, overflow cropped, never stretched."""

from __future__ import annotations

from pathlib import Path

import fitz

MM_PER_INCH = 25.4
POINTS_PER_INCH = 72


def mm_to_pt(length_mm: float) -> float:
    return length_mm * POINTS_PER_INCH / MM_PER_INCH


def cover_clip_rect(
    source_width: float,
    source_height: float,
    target_width: float,
    target_height: float,
) -> fitz.Rect:
    """Return the centred part of the source whose aspect ratio matches the target.

    Cropping the source to the target ratio first lets the draw that follows fill
    the target box completely without stretching the artwork.
    """
    if source_width <= 0 or source_height <= 0 or target_width <= 0 or target_height <= 0:
        raise ValueError("cover fit needs positive dimensions")
    source_ratio = source_width / source_height
    target_ratio = target_width / target_height
    if source_ratio > target_ratio:
        clip_width = source_height * target_ratio
        left = (source_width - clip_width) / 2
        return fitz.Rect(left, 0.0, left + clip_width, source_height)
    clip_height = source_width / target_ratio
    top = (source_height - clip_height) / 2
    return fitz.Rect(0.0, top, source_width, top + clip_height)


_MAX_PAGE_PT = 14000.0


class CoverSource:
    """A design file opened once and drawn into as many boxes as it needs.

    PDF designs are shown page by page. Raster designs are wrapped in a one-page
    PDF whose page has the image's own aspect ratio, so both kinds go through the
    same clip-and-fill path.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._owns_doc = False
        if Path(self.path).suffix.lower() == ".pdf":
            self._doc = fitz.open(self.path)
        else:
            self._doc = self._wrap_raster(self.path)
            self._owns_doc = True
        try:
            if self._doc.page_count < 1:
                raise ValueError(f"design has no page: {self.path}")
            page = self._doc[0]
            if page.rect.width <= 0 or page.rect.height <= 0:
                raise ValueError(f"design has an empty page: {self.path}")
            self.width = float(page.rect.width)
            self.height = float(page.rect.height)
        except Exception:
            self._doc.close()
            raise

    @staticmethod
    def _wrap_raster(path: str) -> fitz.Document:
        pixmap = fitz.Pixmap(path)
        try:
            pixel_width = float(pixmap.width)
            pixel_height = float(pixmap.height)
        finally:
            del pixmap
        if pixel_width <= 0 or pixel_height <= 0:
            raise ValueError(f"design has no pixels: {path}")
        scale = max(1.0, max(pixel_width, pixel_height) / _MAX_PAGE_PT)
        page_width = pixel_width / scale
        page_height = pixel_height / scale
        document = fitz.open()
        page = document.new_page(width=page_width, height=page_height)
        page.insert_image(page.rect, filename=path)
        return document

    def draw(self, page: fitz.Page, rect: fitz.Rect, rotated: bool = False) -> None:
        """Fill ``rect`` (in points) with the design, cropping whatever overflows."""
        if rotated:
            clip = cover_clip_rect(self.width, self.height, rect.height, rect.width)
        else:
            clip = cover_clip_rect(self.width, self.height, rect.width, rect.height)
        page.show_pdf_page(
            rect,
            self._doc,
            0,
            clip=clip,
            rotate=90 if rotated else 0,
            keep_proportion=False,
        )

    def close(self) -> None:
        self._doc.close()
