"""Print-resolution checks kept in integer arithmetic until display time."""

from __future__ import annotations

MIN_PRINT_DPI = 300


def effective_dpi(
    pixel_width: int,
    pixel_height: int,
    width_mm: int,
    height_mm: int,
) -> int:
    if min(pixel_width, pixel_height, width_mm, height_mm) <= 0:
        raise ValueError("pixel and placed dimensions must be positive")
    horizontal_dpi = (pixel_width * 254) // (10 * width_mm)
    vertical_dpi = (pixel_height * 254) // (10 * height_mm)
    return min(horizontal_dpi, vertical_dpi)


def print_resolution_warning(dpi: int | None) -> str:
    if dpi is None or dpi >= MIN_PRINT_DPI:
        return ""
    return (
        f"تحذير: دقة التصميم {dpi} نقطة/بوصة أقل من {MIN_PRINT_DPI}، "
        "قد تكون الطباعة غير واضحة."
    )
