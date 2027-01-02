"""Draw a design so it fills its box exactly: same shape, no crop, no white band, no stretch."""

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


def design_dimensions(path: str | Path) -> tuple[float, float]:
    """Width and height of a design file in its own units; only their ratio matters."""
    source = CoverSource(path)
    try:
        return source.width, source.height
    finally:
        source.close()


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
            self.background = self._sample_background()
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

    def _sample_background(self) -> tuple[float, float, float]:
        """The design's own background colour.

        Used to fill the strip left over when the design's shape is not the card's
        shape, so the card never shows blank paper. The most common colour in the
        artwork is its background, which is what the strip should continue.
        """
        page = self._doc[0]
        zoom = 120.0 / max(self.width, self.height)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        try:
            ratio, colour = pixmap.color_topusage()
        except (RuntimeError, ValueError):
            ratio, colour = 0.0, None
        if colour is None or ratio <= 0:
            colour = pixmap.pixel(1, 1)
        channels = list(colour)[:3]
        while len(channels) < 3:
            channels.append(0)
        return (channels[0] / 255, channels[1] / 255, channels[2] / 255)

    def draw(self, page: fitz.Page, rect: fitz.Rect, rotated: bool = False) -> None:
        """Place the whole design in the card at its own shape, and keep the card full.

        The design is scaled to the size it was given without cropping it or changing
        its shape. Where the two shapes differ, the leftover strip is filled with the
        design's own background colour, so the card shows no blank paper.
        """
        shown_width = self.height if rotated else self.width
        shown_height = self.width if rotated else self.height
        scale = min(rect.width / shown_width, rect.height / shown_height)
        draw_width = shown_width * scale
        draw_height = shown_height * scale
        leftover = abs(draw_width - rect.width) > 0.01 or abs(draw_height - rect.height) > 0.01
        if leftover:
            page.draw_rect(rect, color=None, fill=self.background, width=0, overlay=True)
        centre_x = (rect.x0 + rect.x1) / 2
        centre_y = (rect.y0 + rect.y1) / 2
        inner = fitz.Rect(
            centre_x - draw_width / 2,
            centre_y - draw_height / 2,
            centre_x + draw_width / 2,
            centre_y + draw_height / 2,
        )
        page.show_pdf_page(
            inner,
            self._doc,
            0,
            rotate=90 if rotated else 0,
            keep_proportion=False,
        )

    def close(self) -> None:
        self._doc.close()
