"""Regression tests for exact service card sizing without rotation."""

from pathlib import Path

import fitz
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from shop import composition
from shop.adapters.db.models import PaperType, ServiceRun
from shop.domain.imposition import ImpossibleLayout

_MM_PER_INCH = 25.4
_POINTS_PER_INCH = 72


def _make_image(tmp_path: Path, name: str, width_px: int, height_px: int) -> Path:
    img_path = tmp_path / name
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width_px, height_px), False)
    pixmap.save(str(img_path))
    return img_path


def _uploaded_file(path: Path) -> SimpleUploadedFile:
    return SimpleUploadedFile(path.name, path.read_bytes(), content_type="image/png")


def _image_boxes_mm(page: fitz.Page) -> list[tuple[float, float, float, float]]:
    boxes: list[tuple[float, float, float, float]] = []
    for info in page.get_image_info():
        bbox = info["bbox"]
        x0, y0, x1, y1 = (
            value * _MM_PER_INCH / _POINTS_PER_INCH for value in bbox
        )
        boxes.append((x0, y0, x1, y1))
    return boxes


def test_service_150x90_300_copies_uses_upright_grid_and_34_sheets() -> None:
    result = composition.compute_service_imposition(
        width_mm=150,
        height_mm=90,
        quantity=300,
        sheet_width_mm=480,
        sheet_height_mm=330,
    )
    assert result.per_sheet_capacity[1] == 9
    assert result.sheet_count == 34
    first_sheet = result.sheets[0]
    assert len({placement.x_mm for placement in first_sheet.placements}) == 3
    assert len({placement.y_mm for placement in first_sheet.placements}) == 3
    assert all(
        (placement.width_mm, placement.height_mm) == (150, 90)
        and placement.rotated is False
        for sheet in result.sheets
        for placement in sheet.placements
    )
    grid = composition.service_grid_info(150, 90, 300, 480, 330)
    assert grid == {
        "columns": 3,
        "rows": 3,
        "capacity_per_sheet": 9,
        "sheets_needed": 34,
        "last_sheet_count": 3,
    }


def test_service_150x90_270_copies_uses_30_sheets() -> None:
    result = composition.compute_service_imposition(
        width_mm=150,
        height_mm=90,
        quantity=270,
        sheet_width_mm=480,
        sheet_height_mm=330,
    )
    assert result.sheet_count == 30
    assert all(
        not placement.rotated
        for sheet in result.sheets
        for placement in sheet.placements
    )


def test_service_size_that_only_fits_rotated_raises_impossible_layout() -> None:
    with pytest.raises(ImpossibleLayout):
        composition.compute_service_imposition(
            width_mm=200,
            height_mm=400,
            quantity=1,
            sheet_width_mm=480,
            sheet_height_mm=330,
        )


def test_service_multi_rejects_size_that_only_fits_rotated() -> None:
    with pytest.raises(ImpossibleLayout):
        composition.compute_service_multi_imposition(
            image_count=2,
            width_mm=200,
            height_mm=400,
            sheet_width_mm=480,
            sheet_height_mm=330,
        )


def test_service_screen_shows_arabic_message_for_rotated_only_size(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    img_path = _make_image(tmp_path, "tall.png", 400, 800)
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "20",
            "height_cm": "40",
            "copies": "1",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "لا يناسب" in html


def test_single_service_confirm_renders_exact_size_and_copy_instruction(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    img_path = _make_image(tmp_path, "exact.png", 1500, 900)
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "15",
            "height_cm": "9",
            "copies": "300",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    confirm_html = response.content.decode("utf-8")
    assert "3 × 3 = 9" in confirm_html  # noqa: RUF001
    assert "34" in confirm_html

    response = operator_client.post(reverse("shop:service_confirm"), {})
    assert response.status_code == 200
    done_html = response.content.decode("utf-8")
    assert "اطبع الصفحة الأولى 33 مرات، والصفحة الثانية مرة واحدة" in done_html

    run = ServiceRun.objects.order_by("-created_at", "-pk").first()
    assert run is not None
    pdf_path = composition.shop_files_dir() / run.file_path
    doc = fitz.open(str(pdf_path))
    try:
        assert doc.page_count == 2
        first_boxes = _image_boxes_mm(doc[0])
        last_boxes = _image_boxes_mm(doc[1])
        assert len(first_boxes) == 9
        assert len(last_boxes) == 3
        for x0, y0, x1, y1 in first_boxes + last_boxes:
            assert abs((x1 - x0) - 150.0) <= 0.5
            assert abs((y1 - y0) - 90.0) <= 0.5
    finally:
        doc.close()


def test_single_service_partial_sheet_uses_single_page_instruction(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    img_path = _make_image(tmp_path, "partial.png", 1500, 900)
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": _uploaded_file(img_path),
            "width_cm": "15",
            "height_cm": "9",
            "copies": "5",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    response = operator_client.post(reverse("shop:service_confirm"), {})
    assert response.status_code == 200
    assert "اطبع الصفحة الأولى مرة واحدة" in response.content.decode("utf-8")
