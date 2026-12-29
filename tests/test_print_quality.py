import pytest

from shop.application.print_quality import (
    MIN_PRINT_DPI,
    effective_dpi,
    print_resolution_warning,
)


def test_effective_dpi_uses_pixels_per_placed_inch() -> None:
    assert MIN_PRINT_DPI == 300
    assert effective_dpi(1200, 1200, 90, 90) == 338
    assert effective_dpi(100, 100, 90, 50) == 28


def test_warning_below_300_dpi_and_none_for_vector() -> None:
    assert print_resolution_warning(None) == ""
    assert print_resolution_warning(300) == ""
    warning = print_resolution_warning(299)
    assert "299" in warning
    assert "300" in warning
    assert "غير واضحة" in warning


def test_effective_dpi_rejects_non_positive_dimensions() -> None:
    with pytest.raises(ValueError):
        effective_dpi(0, 10, 10, 10)
