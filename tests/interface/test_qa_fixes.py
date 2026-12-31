"""Regression tests for Printly QA fixes (items 1-5).

Covers:
1. grid-v2 rejects zero or negative item quantity.
2. Screens do not show an empty "رقم الطلب: — العميل: —" header when
   there is no current order.
3. Board dates render in Arabic format (30 ديسمبر 2026، 12:28 م).
4. Service size caps: 5000 copies, 300 images, 500 sheets, each with an
   Arabic message.
"""

from pathlib import Path

import fitz
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse

from shop import composition
from shop.adapters.db.models import PaperType
from shop.domain.imposition import (
    Constraints,
    ImpositionRequest,
    ImpossibleLayout,
    Item,
    Margins,
    impose,
)


def _make_image(tmp_path: Path, name: str, width_px: int = 200, height_px: int = 200) -> Path:
    img_path = tmp_path / name
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, width_px, height_px), False)
    pixmap.save(str(img_path))
    return img_path


def _uploaded_file(path: Path) -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name=path.name,
        content=path.read_bytes(),
        content_type="image/png",
    )


def _walk_to_service_form(operator_client: Client, service_url: str) -> None:
    response = operator_client.post(
        reverse("shop:new_order"), {"card_type": "wedding"}
    )
    assert response.status_code == 302
    response = operator_client.post(
        reverse("shop:customer"), {"name": "Test Customer", "phone": "01000000000"}
    )
    assert response.status_code == 302


# --- Item 1: grid-v2 rejects zero / negative quantity -------------------------


def test_grid_v2_rejects_zero_quantity() -> None:
    request = ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[Item(design_id=1, width_mm=90, height_mm=200, quantity=0)],
        constraints=Constraints(margins_mm=Margins(6, 6, 6, 6), gap_mm=3),
        algorithm_version="grid-v2",
    )
    with pytest.raises(ImpossibleLayout, match="quantity must be positive"):
        impose(request)


def test_grid_v2_rejects_negative_quantity() -> None:
    request = ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[Item(design_id=1, width_mm=90, height_mm=200, quantity=-3)],
        constraints=Constraints(margins_mm=Margins(6, 6, 6, 6), gap_mm=3),
        algorithm_version="grid-v2",
    )
    with pytest.raises(ImpossibleLayout, match="quantity must be positive"):
        impose(request)


def test_grid_v2_accepts_positive_quantity() -> None:
    request = ImpositionRequest(
        sheet_width_mm=480,
        sheet_height_mm=330,
        items=[Item(design_id=1, width_mm=90, height_mm=200, quantity=13)],
        constraints=Constraints(margins_mm=Margins(6, 6, 6, 6), gap_mm=3),
        algorithm_version="grid-v2",
    )
    result = impose(request)
    assert result.sheet_count >= 1


# --- Item 2: no empty order header when there is no order --------------------


def test_new_order_screen_has_no_empty_header(operator_client: Client) -> None:
    response = operator_client.get(reverse("shop:new_order"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "رقم الطلب: —" not in html
    assert "العميل: —" not in html


# --- Item 3: Arabic date format on the board ---------------------------------


def test_board_date_is_arabic(operator_client: Client, shop_data: dict[str, object]) -> None:
    # Create a service run so the board has a date to display.
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    composition.create_service_run(
        user="operator",
        service_type="single_image",
        image_count=1,
        width_cm=10,
        height_cm=7,
        fit_mode="fit",
        sheet_count=1,
        paper_type=paper,
        total_piasters=2000,
        deposit_piasters=1000,
        file_path="/tmp/qa-fixes-test.pdf",
    )
    response = operator_client.get(reverse("shop:board"))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    # Arabic month names and Arabic AM/PM marker.
    assert "ديسمبر" in html or "يناير" in html
    assert " م" in html or " ص" in html


# --- Item 4: service size caps ----------------------------------------------


def _service_post(
    operator_client: Client,
    service_url: str,
    *,
    files: list[SimpleUploadedFile],
    width_cm: str = "10",
    height_cm: str = "7",
    copies: str = "1",
    paper_type_id: str,
    fit_mode: str = "fit",
):
    data = {
        "width_cm": width_cm,
        "height_cm": height_cm,
        "paper_type_id": paper_type_id,
        "fit_mode": fit_mode,
    }
    if service_url == reverse("shop:service_single"):
        data["copies"] = copies
    return operator_client.post(service_url, {**data, "design_file": files})


@override_settings(DATA_UPLOAD_MAX_NUMBER_FILES=1000)
def test_service_rejects_more_than_300_images(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    _walk_to_service_form(operator_client, reverse("shop:service_multi"))
    files = [_uploaded_file(_make_image(tmp_path, f"img{i}.png")) for i in range(301)]
    response = operator_client.post(
        reverse("shop:service_multi"),
        {
            "design_file": files,
            "width_cm": "10",
            "height_cm": "7",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "الحد الأقصى 300 صورة" in html


def test_service_rejects_more_than_5000_copies(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    _walk_to_service_form(operator_client, reverse("shop:service_single"))
    files = [_uploaded_file(_make_image(tmp_path, "single.png"))]
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": files,
            "width_cm": "10",
            "height_cm": "7",
            "copies": "5001",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "الحد الأقصى 5000 نسخة" in html


def test_service_rejects_more_than_500_sheets(
    operator_client: Client,
    shop_data: dict[str, object],
    tmp_path: Path,
) -> None:
    paper = shop_data["thick_paper"]
    assert isinstance(paper, PaperType)
    _walk_to_service_form(operator_client, reverse("shop:service_single"))
    # A 100x150mm image fits 9 per sheet (service margins 4/gap 2).
    # 4509 copies → 501 sheets, but copies stay under the 5000 cap.
    files = [_uploaded_file(_make_image(tmp_path, "single.png"))]
    response = operator_client.post(
        reverse("shop:service_single"),
        {
            "design_file": files,
            "width_cm": "10",
            "height_cm": "15",
            "copies": "4509",
            "paper_type_id": str(paper.pk),
            "fit_mode": "fit",
        },
    )
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "الحد الأقصى 500 ورقة" in html
